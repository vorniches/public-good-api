"""Content-addressed snapshot store.

Bodies live in data/blobs/sha256/<ab>/<hash>; identical content is stored once.
Every fetch attempt, successful or not, gets a row in the `snapshot` table of data/state.db.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

import httpx

from .http import ForbiddenURL, PoliteClient

MAX_RESUMES = 10

# Opens a Range request for the rest of a body, starting at the given byte offset.
Resume = Callable[[int], AbstractContextManager[httpx.Response]]


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def schema_sql() -> str:
    return resources.files("public_good").joinpath("schema.sql").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Snapshot:
    id: int
    source_id: str
    url: str
    method: str
    fetched_at: str
    http_status: int | None
    error: str | None
    etag: str | None
    last_modified: str | None
    content_sha256: str | None
    storage_path: str | None
    reuse_basis: str | None  # see the snapshot table in schema.sql
    new_blob: bool = False

    @property
    def reused(self) -> bool:
        return self.reuse_basis is not None

    @property
    def ok(self) -> bool:
        return self.error is None and self.content_sha256 is not None


class SnapshotStore:
    def __init__(self, data_dir: Path | str = "data") -> None:
        self.data_dir = Path(data_dir)
        self.blob_dir = self.data_dir / "blobs" / "sha256"
        self.blob_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.data_dir / "state.db")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(schema_sql())
        self.run_id: str | None = None

    def close(self) -> None:
        self.db.close()

    # sources and runs

    def seed_sources(self, sources: list[dict[str, str]]) -> None:
        self.db.executemany(
            """INSERT INTO source (id, name, base_url, license, terms_note, robots_note)
               VALUES (:id, :name, :base_url, :license, :terms_note, :robots_note)
               ON CONFLICT (id) DO UPDATE SET
                 name = excluded.name, base_url = excluded.base_url,
                 license = excluded.license, terms_note = excluded.terms_note,
                 robots_note = excluded.robots_note""",
            sources,
        )
        self.db.commit()

    def start_run(self, target: str) -> str:
        self.run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
        self.db.execute(
            "INSERT INTO fetch_run (id, target, started_at) VALUES (?, ?, ?)",
            (self.run_id, target, utc_now()),
        )
        self.db.commit()
        return self.run_id

    def finish_run(self, status: str) -> None:
        self.db.execute(
            "UPDATE fetch_run SET finished_at = ?, status = ? WHERE id = ?",
            (utc_now(), status, self.run_id),
        )
        self.db.commit()

    # blobs

    def blob_path(self, sha256: str) -> Path:
        return self.blob_dir / sha256[:2] / sha256

    def relative(self, path: Path) -> str:
        return path.relative_to(self.data_dir).as_posix()

    def read(self, snapshot: Snapshot) -> bytes:
        if snapshot.storage_path is None:
            raise ValueError(f"snapshot {snapshot.id} has no body")
        return (self.data_dir / snapshot.storage_path).read_bytes()

    def _store_stream(
        self, resp: httpx.Response, resume: Resume | None = None
    ) -> tuple[str, int, bool]:
        """Write the response body to a temporary file, then move it into place by hash.

        If the connection breaks mid-body and `resume` is given, the download continues
        with a Range request from the current offset (at most MAX_RESUMES times).
        """
        digest = hashlib.sha256()
        size = 0
        tmp_dir = self.data_dir / "blobs" / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=tmp_dir)
        try:
            with os.fdopen(fd, "wb") as out, ExitStack() as stack:
                current, resumes = resp, 0
                while True:
                    try:
                        # Unbuffered: every received byte is written before a break can happen.
                        for chunk in current.iter_bytes():
                            digest.update(chunk)
                            out.write(chunk)
                            size += len(chunk)
                        break
                    except httpx.TransportError:
                        if resume is None or resumes >= MAX_RESUMES:
                            raise
                        resumes += 1
                        current = stack.enter_context(resume(size))
                        content_range = current.headers.get("content-range", "")
                        if current.status_code == 206 and content_range.startswith(
                            f"bytes {size}-"
                        ):
                            continue
                        if current.status_code == 200:  # the server ignored Range: start over
                            out.seek(0)
                            out.truncate()
                            digest, size = hashlib.sha256(), 0
                            continue
                        raise httpx.ReadError(
                            f"resume at byte {size} failed: HTTP {current.status_code}"
                        ) from None
            sha = digest.hexdigest()
            final = self.blob_path(sha)
            if final.exists():
                os.unlink(tmp_name)
                return sha, size, False
            final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp_name, final)
            os.chmod(final, 0o444)
            return sha, size, True
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def _discard_blob(self, sha256: str) -> None:
        """Remove a blob written moments ago that no snapshot row references."""
        path = self.blob_path(sha256)
        os.chmod(path, 0o644)
        path.unlink()

    # snapshot rows

    def last_good(self, url: str, require_body: bool = True) -> Snapshot | None:
        """Newest successful GET of a URL; with `require_body`, only if its body is on disk."""
        row = self.db.execute(
            """SELECT * FROM snapshot
               WHERE url = ? AND method = 'GET' AND error IS NULL
                 AND content_sha256 IS NOT NULL
               ORDER BY id DESC LIMIT 1""",
            (url,),
        ).fetchone()
        if row is None or (require_body and not (self.data_dir / row["storage_path"]).exists()):
            return None
        return self._from_row(row)

    def _from_row(self, row: sqlite3.Row, new_blob: bool = False) -> Snapshot:
        return Snapshot(
            id=row["id"],
            source_id=row["source_id"],
            url=row["url"],
            method=row["method"],
            fetched_at=row["fetched_at"],
            http_status=row["http_status"],
            error=row["error"],
            etag=row["etag"],
            last_modified=row["last_modified"],
            content_sha256=row["content_sha256"],
            storage_path=row["storage_path"],
            reuse_basis=row["reuse_basis"],
            new_blob=new_blob,
        )

    def _record(self, new_blob: bool = False, **fields: object) -> Snapshot:
        fields.setdefault("run_id", self.run_id)
        fields.setdefault("fetched_at", utc_now())
        columns = ", ".join(fields)
        marks = ", ".join(f":{k}" for k in fields)
        cur = self.db.execute(f"INSERT INTO snapshot ({columns}) VALUES ({marks})", fields)
        self.db.commit()
        row = self.db.execute("SELECT * FROM snapshot WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._from_row(row, new_blob=new_blob)

    def _reuse(
        self,
        source_id: str,
        url: str,
        method: str,
        status: int,
        resp: httpx.Response,
        previous: Snapshot,
        basis: str,
    ) -> Snapshot:
        return self._record(
            source_id=source_id,
            url=url,
            method=method,
            http_status=status,
            etag=resp.headers.get("etag") or previous.etag,
            last_modified=resp.headers.get("last-modified") or previous.last_modified,
            content_type=resp.headers.get("content-type"),
            content_sha256=previous.content_sha256,
            storage_path=previous.storage_path,
            reuse_basis=basis,
        )

    # fetching

    def fetch(
        self,
        client: PoliteClient,
        source_id: str,
        url: str,
        *,
        conditional: bool = True,
        head_first: bool = False,
        content_key: Callable[[bytes], object] | None = None,
    ) -> Snapshot:
        """Fetch a URL into the store and record one snapshot row per request made.

        conditional: send If-None-Match / If-Modified-Since from the last good snapshot.
        head_first: send a HEAD first and skip the download when ETag or Last-Modified
        match the last good snapshot (for URLs overwritten in place, such as /latest/).
        content_key: for pages whose bytes vary between identical renderings (streamed
        Next.js HTML), a function of the body that captures its content. When the key
        equals the key of the last good snapshot, the earlier blob is kept and the row is
        marked reuse_basis='same_content'.
        """
        previous = self.last_good(url)
        # A HEAD compares with the recorded headers even when the body is not on disk (a
        # restored state archive leaves out files over 50 MB): an unchanged file is not
        # downloaded again, and the parse keeps the records staged from it.
        recorded = previous or (self.last_good(url, require_body=False) if head_first else None)

        if head_first and recorded is not None:
            try:
                with client.open("HEAD", url) as resp:
                    etag = resp.headers.get("etag")
                    modified = resp.headers.get("last-modified")
                    unchanged = resp.status_code == 200 and (
                        (etag is not None and etag == recorded.etag)
                        or (
                            etag is None
                            and modified is not None
                            and modified == recorded.last_modified
                        )
                    )
                    if unchanged:
                        return self._reuse(
                            source_id, url, "HEAD", 200, resp, recorded, "head_unchanged"
                        )
            except (httpx.HTTPError, ForbiddenURL) as exc:
                return self._record(
                    source_id=source_id,
                    url=url,
                    method="HEAD",
                    error=f"{type(exc).__name__}: {exc}",
                )

        headers: dict[str, str] = {}
        if conditional and previous is not None:
            if previous.etag:
                headers["If-None-Match"] = previous.etag
            if previous.last_modified:
                headers["If-Modified-Since"] = previous.last_modified

        try:
            with client.open("GET", url, headers) as resp:
                status = resp.status_code
                if status == 304 and previous is not None:
                    return self._reuse(source_id, url, "GET", 304, resp, previous, "not_modified")
                if status != 200:
                    return self._record(
                        source_id=source_id,
                        url=url,
                        method="GET",
                        http_status=status,
                        error=f"HTTP {status}",
                        content_type=resp.headers.get("content-type"),
                    )
                validator = resp.headers.get("etag") or resp.headers.get("last-modified")
                resume: Resume | None = None
                ranges_ok = resp.headers.get("accept-ranges") == "bytes"
                encoded = resp.headers.get("content-encoding", "identity") != "identity"
                if validator and ranges_ok and not encoded:

                    def resume(offset: int) -> AbstractContextManager[httpx.Response]:
                        return client.open(
                            "GET", url, {"Range": f"bytes={offset}-", "If-Range": validator}
                        )

                sha, size, new_blob = self._store_stream(resp, resume)
                if (
                    content_key is not None
                    and previous is not None
                    and sha != previous.content_sha256
                    and new_blob
                    and content_key(self.blob_path(sha).read_bytes())
                    == content_key(self.read(previous))
                ):
                    self._discard_blob(sha)
                    return self._reuse(source_id, url, "GET", 200, resp, previous, "same_content")
                return self._record(
                    new_blob=new_blob,
                    source_id=source_id,
                    url=url,
                    method="GET",
                    http_status=status,
                    etag=resp.headers.get("etag"),
                    last_modified=resp.headers.get("last-modified"),
                    content_type=resp.headers.get("content-type"),
                    content_length=size,
                    content_sha256=sha,
                    storage_path=self.relative(self.blob_path(sha)),
                )
        except (httpx.HTTPError, ForbiddenURL) as exc:
            return self._record(
                source_id=source_id, url=url, method="GET", error=f"{type(exc).__name__}: {exc}"
            )

    # reporting

    def run_summary(self, run_id: str | None = None) -> list[sqlite3.Row]:
        return self.db.execute(
            """SELECT source_id,
                      COUNT(*) AS snapshots,
                      SUM(error IS NOT NULL) AS failures,
                      SUM(reuse_basis IS NOT NULL) AS unchanged,
                      COUNT(DISTINCT content_sha256) AS distinct_bodies
               FROM snapshot WHERE run_id = ? GROUP BY source_id ORDER BY source_id""",
            (run_id or self.run_id,),
        ).fetchall()
