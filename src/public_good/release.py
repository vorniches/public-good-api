"""`release` command: publish a validated build as a GitHub Release.

Tag `data-<dataset version>`, fixed asset names, so that
https://github.com/<owner>/public-good-api/releases/latest/download/<asset> always serves
the newest file. One more asset, `state.tar.gz`, carries the pipeline state: the staging
database, data/state.db and the newest successful snapshot blob of every URL, except data
files over 50 MB (the `pres_grants` archive: its winners are in staging and its ETag in
state.db). A scheduled run restores it first, so a fresh machine continues from the last
good state.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tarfile
from pathlib import Path

import httpx

from .build import ASSETS, DB_ASSET, DB_FILE, MANIFEST, sha256_file
from .staging import STAGING_FILE
from .validate import VALIDATION_FILE

STATE_ASSET = "state.tar.gz"
MAX_STATE_BLOB = 50 * 1024 * 1024
DEFAULT_REPO = "vorniches/public-good-api"
TAG_PREFIX = "data-"


class ReleaseError(Exception):
    pass


def gh(*args: str, capture: bool = True) -> str:
    proc = subprocess.run(["gh", *args], capture_output=capture, text=True, check=False)
    if proc.returncode != 0:
        raise ReleaseError(f"gh {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def released_versions(repo: str) -> set[str]:
    out = gh("api", f"repos/{repo}/releases?per_page=100")
    return {
        r["tag_name"].removeprefix(TAG_PREFIX)
        for r in json.loads(out)
        if r["tag_name"].startswith(TAG_PREFIX)
    }


def latest_release(repo: str) -> str | None:
    """Tag of the release GitHub serves as latest, or None when there is none."""
    try:
        out = gh("api", f"repos/{repo}/releases/latest")
    except ReleaseError as exc:
        if "404" in str(exc):
            return None
        raise
    tag = json.loads(out)["tag_name"]
    return tag if tag.startswith(TAG_PREFIX) else None


def fetch_previous(repo: str, dest: Path) -> tuple[dict | None, Path | None]:
    """Manifest and database of the latest published release, or (None, None)."""
    tag = latest_release(repo)
    if tag is None:
        return None, None
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    gh("release", "download", tag, "--repo", repo, "--dir", str(dest),
       "--pattern", MANIFEST, "--pattern", DB_ASSET)  # fmt: skip
    db = dest / DB_FILE
    with gzip.open(dest / DB_ASSET, "rb") as src, db.open("wb") as out:
        shutil.copyfileobj(src, out, 1 << 20)
    return json.loads((dest / MANIFEST).read_text(encoding="utf-8")), db


def state_members(data_dir: Path) -> list[tuple[Path, str]]:
    """(file, name in the archive) for the state archive."""
    members = [(data_dir / STAGING_FILE, STAGING_FILE), (data_dir / "state.db", "state.db")]
    con = sqlite3.connect(f"file:{data_dir / 'state.db'}?mode=ro", uri=True)
    rows = con.execute(
        """SELECT DISTINCT storage_path FROM snapshot s
           WHERE error IS NULL AND content_sha256 IS NOT NULL AND fetched_at = (
             SELECT max(fetched_at) FROM snapshot t
             WHERE t.url = s.url AND t.error IS NULL AND t.content_sha256 IS NOT NULL)
           ORDER BY storage_path"""
    ).fetchall()
    con.close()
    for (path,) in rows:
        blob = data_dir / path
        if blob.exists() and blob.stat().st_size <= MAX_STATE_BLOB:
            members.append((blob, path))
    return members


def write_state(data_dir: Path, dst: Path) -> int:
    members = state_members(data_dir)
    with tarfile.open(dst, "w:gz") as tar:
        for path, name in members:
            info = tar.gettarinfo(str(path), arcname=name)
            info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
            with path.open("rb") as fh:
                tar.addfile(info, fh)
    return len(members)


def restore_state(archive: Path, data_dir: Path) -> None:
    """Unpack a state archive into the data directory (session 4 uses it before a run)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(data_dir, filter="data")


def release_notes(manifest: dict) -> str:
    stale = [sid for sid, s in manifest["sources"].items() if s["stale"]]
    lines = [
        f"Выпуск данных {manifest['dataset_version']} (схема {manifest['schema_version']}).",
        "",
        f"Хеш содержимого: `{manifest['content_sha256']}`.",
        "",
        "Файлы: `public-good.sqlite.gz` (база SQLite с полнотекстовым поиском), "
        "`parquet.zip` (по файлу на таблицу), `manifest.json`, `CHANGES.md`, "
        "`ATTRIBUTION.md`, `openapi.json` (описание REST API этой версии), "
        "`state.tar.gz` (состояние конвейера для следующего запуска).",
        "",
        "Устаревшие источники: " + (", ".join(stale) if stale else "нет") + ".",
    ]
    return "\n".join(lines) + "\n"


def check_build(build_dir: Path) -> dict:
    validation_path = build_dir / VALIDATION_FILE
    if not validation_path.exists():
        raise ReleaseError("the build has not been validated; run `public-good validate`")
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    manifest = json.loads((build_dir / MANIFEST).read_text(encoding="utf-8"))
    if not validation["passed"]:
        failed = [c["name"] for c in validation["checks"] if not c["ok"]]
        raise ReleaseError(f"validation failed: {failed}")
    if validation["content_sha256"] != manifest["content_sha256"]:
        raise ReleaseError("the build changed after validation; validate again")
    for name in ASSETS:
        if name == MANIFEST:
            continue
        if sha256_file(build_dir / name) != manifest["files"][name]["sha256"]:
            raise ReleaseError(f"{name} does not match manifest.json")
    return manifest


def publish(build_dir: Path, data_dir: Path, repo: str, log=print) -> str:
    manifest = check_build(build_dir)
    tag = TAG_PREFIX + manifest["dataset_version"]
    state = build_dir / STATE_ASSET
    n = write_state(data_dir, state)
    log(f"{STATE_ASSET}: {n} files, {state.stat().st_size:,} bytes")
    notes = build_dir / "release-notes.md"
    notes.write_text(release_notes(manifest), encoding="utf-8")
    assets = [str(build_dir / name) for name in (*ASSETS, STATE_ASSET)]
    gh("release", "create", tag, *assets, "--repo", repo, "--latest",
       "--title", f"Данные {manifest['dataset_version']}", "--notes-file", str(notes))  # fmt: skip
    return tag


def verify_latest(repo: str, manifest: dict) -> str:
    """Download releases/latest/download/public-good.sqlite.gz and compare with the manifest."""
    url = f"https://github.com/{repo}/releases/latest/download/{DB_ASSET}"
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as resp:
        resp.raise_for_status()
        for chunk in resp.iter_bytes(1 << 20):
            digest.update(chunk)
    got = digest.hexdigest()
    want = manifest["files"][DB_ASSET]["sha256"]
    if got != want:
        raise ReleaseError(f"{url}: sha256 {got} does not match manifest {want}")
    return url
