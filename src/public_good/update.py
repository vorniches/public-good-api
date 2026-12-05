"""Scheduled operation (master plan, phase 7): `uv run public-good update`.

One run:

1. Restore the pipeline state (staging, state.db, newest snapshot bodies) from the
   `pipeline-state` release, or from the latest data release before the first run. A local
   data directory that already has state.db is used as it is.
2. Fetch the sources due today.
3. Parse the fetched sources. A source whose fetch crashed is not parsed; the build keeps
   its last good records and the manifest marks it stale.
4. Build, validate against the latest release.
5. Publish a new data release only if the content hash differs from the latest release
   and validation passed. Otherwise publish nothing.
6. Save the state to the `pipeline-state` release (a pre-release that GitHub never serves
   as latest), so that the next run continues from this one: ETags, missing counters.
   A failed run saves nothing and replaces nothing.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from . import pipeline
from . import release as rel
from .build import build, dataset_version
from .http import PoliteClient
from .snapshots import SnapshotStore
from .sources import SOURCES, FetchContext, fund, tochno, x5_navigator, x5_press
from .validate import validate

FETCHERS = {
    "x5-navigator": x5_navigator.fetch,
    "x5-press": x5_press.fetch,
    "fund": fund.fetch,
    "tochno": tochno.fetch,
}
# Master plan, section 6: the press center and fund news daily; the Navigator and the
# tochno.st catalog weekly (Mondays, with the daily sources).
DAILY = ("x5-press", "fund")
WEEKLY = ("x5-navigator", "x5-press", "fund", "tochno")
WEEKLY_DAY = 0  # Monday
STATE_TAG = "pipeline-state"
STATE_NOTES = (
    "Служебный выпуск: состояние конвейера для следующего планового запуска (staging, "
    "state.db, последние снимки). Данные — в выпусках data-*."
)


def due_sources(day: date) -> list[str]:
    return list(WEEKLY if day.weekday() == WEEKLY_DAY else DAILY)


# Fetch ---------------------------------------------------------------------------------


@dataclass
class FetchOutcome:
    run_id: str
    results: dict[str, object] = field(default_factory=dict)
    crashed: list[str] = field(default_factory=list)
    summary: list[dict] = field(default_factory=list)
    new_blobs: int = 0
    notes: list[str] = field(default_factory=list)


def _count_blobs(store: SnapshotStore) -> int:
    return sum(1 for p in store.blob_dir.glob("*/*") if p.is_file())


def fetch_targets(
    data_dir: Path, names: list[str], log: Callable[[str], None] = print, client_factory=None
) -> FetchOutcome:
    """Fetch the given sources; one source failing does not stop the others."""
    store = SnapshotStore(data_dir)
    try:
        store.seed_sources(SOURCES)
        run_id = store.start_run(",".join(names) if len(names) < len(FETCHERS) else "all")
        out = FetchOutcome(run_id)
        blobs_before = _count_blobs(store)
        factory = client_factory or (lambda: PoliteClient(log=lambda msg: log(f"  {msg}")))
        with factory() as client:
            ctx = FetchContext(client=client, store=store, log=log)
            for name in names:
                try:
                    out.results[name] = FETCHERS[name](ctx)
                except Exception as exc:
                    out.crashed.append(name)
                    out.results[name] = {"error": f"{type(exc).__name__}: {exc}"}
                    log(f"{name}: crashed: {exc!r}")
        out.summary = [dict(r) for r in store.run_summary()]
        failures = sum(row["failures"] for row in out.summary)
        store.finish_run("failed" if out.crashed else ("partial" if failures else "ok"))
        out.new_blobs = _count_blobs(store) - blobs_before
        out.notes = list(ctx.notes)
        return out
    finally:
        store.close()


# State ---------------------------------------------------------------------------------


def restore(data_dir: Path, repo: str, log: Callable[[str], None] = print) -> str | None:
    """Unpack the newest pipeline state; returns the tag it came from."""
    dest = data_dir / "restore"
    dest.mkdir(parents=True, exist_ok=True)
    for tag in (STATE_TAG, rel.latest_release(repo)):
        if tag is None:
            continue
        try:
            rel.gh("release", "download", tag, "--repo", repo, "--dir", str(dest),
                   "--pattern", rel.STATE_ASSET, "--clobber")  # fmt: skip
        except rel.ReleaseError as exc:
            log(f"no state in {tag}: {exc}")
            continue
        rel.restore_state(dest / rel.STATE_ASSET, data_dir)
        log(f"restored state from {tag}")
        return tag
    return None


def save_state(data_dir: Path, out_dir: Path, repo: str, log: Callable[[str], None] = print):
    archive = out_dir / rel.STATE_ASSET
    n = rel.write_state(data_dir, archive)
    try:
        rel.gh("release", "view", STATE_TAG, "--repo", repo)
    except rel.ReleaseError:
        rel.gh("release", "create", STATE_TAG, "--repo", repo, "--prerelease",
               "--latest=false", "--title", "Состояние конвейера",
               "--notes", STATE_NOTES)  # fmt: skip
    rel.gh("release", "upload", STATE_TAG, str(archive), "--repo", repo, "--clobber")
    log(f"saved state ({n} files, {archive.stat().st_size:,} bytes) to {STATE_TAG}")


# The run -------------------------------------------------------------------------------


@dataclass
class UpdateResult:
    decision: str  # 'published', 'unchanged', 'validation_failed', 'dry_run'
    sources: list[str]
    fetch: FetchOutcome
    version: str
    content_sha256: str
    previous_version: str | None
    previous_sha256: str | None
    failed_checks: list[str]
    stale: list[str]
    tag: str | None = None
    notes: list[str] = field(default_factory=list)

    def markdown(self) -> str:
        lines = [
            f"## Update {datetime.now(UTC):%Y-%m-%d %H:%M} UTC: {self.decision}",
            "",
            f"- Sources fetched: {', '.join(self.sources)}",
            f"- Crashed: {', '.join(self.fetch.crashed) or 'none'}",
            f"- New snapshot bodies: {self.fetch.new_blobs}",
            f"- Stale sources: {', '.join(self.stale) or 'none'}",
            f"- Build {self.version}: content hash `{self.content_sha256}`",
            f"- Latest release {self.previous_version}: `{self.previous_sha256}`",
            f"- Failed checks: {', '.join(self.failed_checks) or 'none'}",
        ]
        if self.tag:
            lines.append(f"- Published: {self.tag}")
        lines += ["", "| Source | Snapshots | Failures | Unchanged |", "|---|---|---|---|"]
        for row in self.fetch.summary:
            lines.append(
                f"| {row['source_id']} | {row['snapshots']} | {row['failures']} | "
                f"{row['unchanged']} |"
            )
        if self.notes:
            lines += ["", *[f"- {n}" for n in self.notes]]
        return "\n".join(lines) + "\n"


def run_update(
    data_dir: Path,
    sources: list[str],
    repo: str,
    publish: bool,
    log: Callable[[str], None] = print,
    client_factory=None,
    today: date | None = None,
) -> UpdateResult:
    data_dir.mkdir(parents=True, exist_ok=True)
    if not (data_dir / "state.db").exists() and restore(data_dir, repo, log) is None:
        raise RuntimeError("no local state and no state archive in the releases")

    fetched = fetch_targets(data_dir, sources, log, client_factory)
    targets = [t for t in pipeline.ORDER if t in sources and t not in fetched.crashed]
    _, _, notes = pipeline.run(targets, data_dir, log=log, keep_unchanged_missing=True)

    root = data_dir / "build"
    previous_manifest, previous_db = rel.fetch_previous(repo, root / "previous")
    version = dataset_version(today or datetime.now(UTC).date(), rel.released_versions(repo))
    result = build(data_dir, root / version, version, previous_db, log=log)
    manifest = result.manifest
    validation = validate(result.out_dir, data_dir, previous_manifest)

    previous_hash = previous_manifest["content_sha256"] if previous_manifest else None
    failed = [c.name for c in validation.checks if not c.ok]
    if manifest["content_sha256"] == previous_hash:
        decision = "unchanged"
    elif not validation.passed:
        decision = "validation_failed"
    elif not publish:
        decision = "dry_run"
    else:
        decision = "published"

    out = UpdateResult(
        decision=decision,
        sources=sources,
        fetch=fetched,
        version=version,
        content_sha256=manifest["content_sha256"],
        previous_version=previous_manifest["dataset_version"] if previous_manifest else None,
        previous_sha256=previous_hash,
        failed_checks=failed,
        stale=[sid for sid, st in manifest["sources"].items() if st["stale"]],
        notes=fetched.notes + notes + result.derived.notes,
    )
    if decision == "published":
        out.tag = rel.publish(result.out_dir, data_dir, repo, log=log)
        rel.verify_latest(repo, manifest)
    if publish and decision in ("published", "unchanged"):
        save_state(data_dir, result.out_dir, repo, log)
    (result.out_dir / "update.json").write_text(
        json.dumps(
            {k: v for k, v in out.__dict__.items() if k != "fetch"} | {"fetch": fetched.__dict__},
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(out.markdown())
    return out
