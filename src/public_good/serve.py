"""Serving: the API runs on the latest release database and switches to new releases.

At start the server asks GitHub which release is latest (the redirect of
/releases/latest, no API token needed), downloads `manifest.json` and
`public-good.sqlite.gz` of that tag, checks both SHA-256 values against the manifest and
opens the database read-only. A background thread repeats the check; a new release is
downloaded and verified before the switch, and requests in flight finish on the old file.
A failed download keeps the current database.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

import httpx

from .build import DB_ASSET, DB_FILE, MANIFEST
from .queries import Database

VERIFIED = "verified"
GITHUB = "https://github.com"


class ServeError(Exception):
    pass


def latest_tag(repo: str, client: httpx.Client) -> str:
    resp = client.get(f"{GITHUB}/{repo}/releases/latest", follow_redirects=False)
    location = resp.headers.get("location", "")
    if resp.status_code not in (301, 302) or "/releases/tag/" not in location:
        raise ServeError(f"no latest release for {repo} (HTTP {resp.status_code})")
    return location.rsplit("/releases/tag/", 1)[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _download(client: httpx.Client, url: str, dest: Path) -> None:
    part = dest.with_name(dest.name + ".part")
    with client.stream("GET", url, follow_redirects=True) as resp:
        resp.raise_for_status()
        with part.open("wb") as out:
            for chunk in resp.iter_bytes(1 << 20):
                out.write(chunk)
    part.replace(dest)


def fetch_release(repo: str, tag: str, data_dir: Path, client: httpx.Client, log=print) -> Path:
    """Download and verify the database of one release; returns the SQLite path.

    A directory that already holds a verified copy is reused.
    """
    target = data_dir / tag
    db_path = target / DB_FILE
    if (target / VERIFIED).exists() and db_path.exists():
        return db_path
    target.mkdir(parents=True, exist_ok=True)
    base = f"{GITHUB}/{repo}/releases/download/{tag}"
    log(f"downloading {tag}")
    _download(client, f"{base}/{MANIFEST}", target / MANIFEST)
    manifest = json.loads((target / MANIFEST).read_text(encoding="utf-8"))
    _download(client, f"{base}/{DB_ASSET}", target / DB_ASSET)
    got = _sha256(target / DB_ASSET)
    want = manifest["files"][DB_ASSET]["sha256"]
    if got != want:
        raise ServeError(f"{tag}/{DB_ASSET}: sha256 {got} does not match manifest {want}")
    part = db_path.with_name(DB_FILE + ".part")
    with gzip.open(target / DB_ASSET, "rb") as src, part.open("wb") as out:
        shutil.copyfileobj(src, out, 1 << 20)
    want_db = manifest["files"].get(DB_FILE, {}).get("sha256")
    if want_db and _sha256(part) != want_db:
        raise ServeError(f"{tag}/{DB_FILE}: sha256 does not match manifest")
    part.replace(db_path)
    (target / DB_ASSET).unlink()
    (target / VERIFIED).write_text(want + "\n", encoding="utf-8")
    log(f"{tag}: verified, sha256 {want}")
    return db_path


class ReleaseDatabase:
    """The database of the latest release, switched when a new release appears."""

    def __init__(
        self,
        repo: str,
        data_dir: Path,
        interval: float = 3600,
        client_factory: Callable[[], httpx.Client] | None = None,
        log: Callable[[str], None] = print,
    ) -> None:
        self.repo = repo
        self.data_dir = Path(data_dir)
        self.interval = interval
        self.client_factory = client_factory or (lambda: httpx.Client(timeout=120))
        self.log = log
        self.tag: str | None = None
        self._db: Database | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def get(self) -> Database:
        if self._db is None:
            raise ServeError("no database loaded")
        return self._db

    def check(self) -> bool:
        """Switch to the latest release if it is new; True when switched."""
        with self.client_factory() as client:
            tag = latest_tag(self.repo, client)
            if tag == self.tag:
                return False
            path = fetch_release(self.repo, tag, self.data_dir, client, self.log)
        self._swap(tag, Database(path))
        return True

    def _swap(self, tag: str, db: Database) -> None:
        old = self._db
        self._db, self.tag = db, tag
        self.log(f"serving {tag}")
        if old is not None:
            old.close()
        self._cleanup()

    def _cleanup(self) -> None:
        """Keep the current release and one before it."""
        dirs = sorted(
            (d for d in self.data_dir.iterdir() if d.is_dir() and (d / VERIFIED).exists()),
            key=lambda d: (d / VERIFIED).stat().st_mtime,
        )
        for d in dirs[:-2]:
            if d.name != self.tag:
                shutil.rmtree(d, ignore_errors=True)

    def _local_fallback(self) -> bool:
        dirs = sorted(
            (d for d in self.data_dir.glob("*") if (d / VERIFIED).exists()
             and (d / DB_FILE).exists()),
            key=lambda d: (d / VERIFIED).stat().st_mtime,
        )  # fmt: skip
        if not dirs:
            return False
        self._swap(dirs[-1].name, Database(dirs[-1] / DB_FILE))
        return True

    def start(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.check()
        except (httpx.HTTPError, ServeError) as exc:
            self.log(f"latest release not loaded: {exc}")
            if not self._local_fallback():
                raise
            self.log(f"serving the local copy of {self.tag}")
        self._thread = threading.Thread(target=self._loop, name="release-watch", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.check()
            except Exception as exc:  # keep serving the current release
                self.log(f"release check failed: {exc!r}")

    def stop(self) -> None:
        self._stop.set()
        if self._db is not None:
            self._db.close()
