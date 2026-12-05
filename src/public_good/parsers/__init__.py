"""Parsers: stored snapshots -> staging records. They never touch the network."""

from __future__ import annotations

import sqlite3
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..staging import Record

EXTRACT_DIR = "extracted"


@dataclass(frozen=True)
class StoredSnapshot:
    id: int
    url: str
    fetched_at: str
    content_sha256: str
    storage_path: str


@dataclass
class ParseResult:
    source_id: str
    kinds: tuple[str, ...]
    records: list[Record] = field(default_factory=list)
    snapshots: list[StoredSnapshot] = field(default_factory=list)
    info: dict[str, object] = field(default_factory=dict)

    @property
    def fetch_time(self) -> str:
        return max(s.fetched_at for s in self.snapshots)

    def add(self, kind: str, key: str, data: dict[str, object], snap: StoredSnapshot) -> None:
        self.records.append(Record(kind, key, data, snap.id, snap.fetched_at))

    def used(self, snap: StoredSnapshot) -> StoredSnapshot:
        if snap not in self.snapshots:
            self.snapshots.append(snap)
        return snap


class MissingSnapshot(Exception):
    pass


class BlobNotLocal(MissingSnapshot):
    """The newest successful snapshot of a URL is recorded, but its body is not on disk.

    A restored state archive leaves out data files over 50 MB (the `pres_grants` archive);
    a later HEAD that finds the file unchanged points to that missing body.
    """

    def __init__(self, url: str, source_id: str, content_sha256: str) -> None:
        super().__init__(f"the body of {url} ({content_sha256[:12]}) is not in the data directory")
        self.url = url
        self.source_id = source_id
        self.content_sha256 = content_sha256


class ParseContext:
    """Read access to the snapshot store (data/state.db and data/blobs)."""

    def __init__(self, data_dir: Path | str = "data", log: Callable[[str], None] = print) -> None:
        self.data_dir = Path(data_dir)
        state = self.data_dir / "state.db"
        if not state.exists():
            raise MissingSnapshot(f"{state} not found; run `uv run public-good fetch all` first")
        self.db = sqlite3.connect(f"file:{state}?mode=ro", uri=True)
        self.log = log
        self.notes: list[str] = []

    def close(self) -> None:
        self.db.close()

    def note(self, text: str) -> None:
        self.notes.append(text)
        self.log(f"  note: {text}")

    def newest(self, url: str) -> StoredSnapshot | None:
        """Newest successful snapshot of a URL (a GET, a 304 or an unchanged HEAD)."""
        row = self.db.execute(
            """SELECT id, url, fetched_at, content_sha256, storage_path FROM snapshot
               WHERE url = ? AND error IS NULL AND content_sha256 IS NOT NULL
               ORDER BY fetched_at DESC, id DESC LIMIT 1""",
            (url,),
        ).fetchone()
        if row is None or not (self.data_dir / row[4]).exists():
            return None
        return StoredSnapshot(*row)

    def require(self, url: str) -> StoredSnapshot:
        snap = self.newest(url)
        if snap is None:
            row = self.db.execute(
                """SELECT source_id, content_sha256 FROM snapshot
                   WHERE url = ? AND error IS NULL AND content_sha256 IS NOT NULL
                   ORDER BY fetched_at DESC, id DESC LIMIT 1""",
                (url,),
            ).fetchone()
            if row is not None:
                raise BlobNotLocal(url, row[0], row[1])
            raise MissingSnapshot(f"no successful snapshot of {url}; run the fetch first")
        return snap

    def staged_content(self, snapshot_ids: list[int], url: str) -> set[str]:
        """Content hashes of the given snapshots of a URL."""
        if not snapshot_ids:
            return set()
        marks = ", ".join("?" * len(snapshot_ids))
        return {
            row[0]
            for row in self.db.execute(
                f"SELECT content_sha256 FROM snapshot WHERE url = ? AND id IN ({marks})",
                (url, *snapshot_ids),
            )
        }

    def path(self, snap: StoredSnapshot) -> Path:
        return self.data_dir / snap.storage_path

    def read(self, snap: StoredSnapshot) -> bytes:
        return self.path(snap).read_bytes()

    def text(self, snap: StoredSnapshot) -> str:
        return self.read(snap).decode("utf-8")

    def extract(self, snap: StoredSnapshot, suffix: str) -> Path:
        """Extract the zip member ending with `suffix` into data/extracted/<sha256>/.

        Extracted files are a cache: they are reused when their size matches the archive.
        """
        with zipfile.ZipFile(self.path(snap)) as archive:
            members = [m for m in archive.infolist() if m.filename.endswith(suffix)]
            if len(members) != 1:
                names = [m.filename for m in archive.infolist()]
                raise ValueError(f"{snap.url}: expected one *{suffix} member, found {names}")
            member = members[0]
            target_dir = self.data_dir / EXTRACT_DIR / snap.content_sha256
            target = target_dir / Path(member.filename).name
            if target.exists() and target.stat().st_size == member.file_size:
                return target
            target_dir.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".part")
            with archive.open(member) as src, tmp.open("wb") as out:
                while chunk := src.read(1 << 20):
                    out.write(chunk)
            tmp.replace(target)
            return target
