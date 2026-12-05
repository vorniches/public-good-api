"""Command line entry point: `uv run public-good ...`."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from .http import PoliteClient
from .snapshots import SnapshotStore
from .sources import SOURCES, FetchContext, fund, tochno, x5_navigator, x5_press

app = typer.Typer(no_args_is_help=True, help="Public Good API data pipeline.")

FETCHERS = {
    "x5-navigator": x5_navigator.fetch,
    "x5-press": x5_press.fetch,
    "fund": fund.fetch,
    "tochno": tochno.fetch,
}


DataDir = Annotated[Path, typer.Option(help="Local data directory.")]


class Target(StrEnum):
    x5_navigator = "x5-navigator"
    x5_press = "x5-press"
    fund = "fund"
    tochno = "tochno"
    all = "all"


def _count_blobs(store: SnapshotStore) -> int:
    return sum(1 for p in store.blob_dir.glob("*/*") if p.is_file())


@app.command()
def fetch(
    target: Annotated[Target, typer.Argument(help="Source to fetch, or 'all'.")],
    data_dir: DataDir = Path("data"),
) -> None:
    """Download source pages and files into immutable local snapshots."""
    store = SnapshotStore(data_dir)
    store.seed_sources(SOURCES)
    run_id = store.start_run(target.value)
    blobs_before = _count_blobs(store)
    typer.echo(f"run {run_id}")

    names = list(FETCHERS) if target is Target.all else [target.value]
    results: dict[str, object] = {}
    crashed: list[str] = []
    with PoliteClient(log=lambda msg: typer.echo(f"  {msg}")) as client:
        ctx = FetchContext(client=client, store=store, log=typer.echo)
        for name in names:
            try:
                results[name] = FETCHERS[name](ctx)
            except Exception as exc:  # one source failing must not stop the others
                crashed.append(name)
                results[name] = {"error": f"{type(exc).__name__}: {exc}"}
                typer.echo(f"{name}: crashed: {exc!r}", err=True)

    summary = store.run_summary()
    failures = sum(row["failures"] for row in summary)
    store.finish_run("failed" if crashed else ("partial" if failures else "ok"))
    blobs_after = _count_blobs(store)

    typer.echo("\nresults:")
    typer.echo(json.dumps(results, ensure_ascii=False, indent=2))
    typer.echo("\nsnapshots in this run:")
    typer.echo(f"{'source':28} {'snapshots':>9} {'failures':>8} {'unchanged':>9}")
    for row in summary:
        typer.echo(
            f"{row['source_id']:28} {row['snapshots']:>9} {row['failures']:>8} "
            f"{row['unchanged']:>9}"
        )
    typer.echo(f"new blobs: {blobs_after - blobs_before}")
    if ctx.notes:
        typer.echo("\nnotes:")
        for note in ctx.notes:
            typer.echo(f"- {note}")
    store.close()
    if crashed:
        raise typer.Exit(1)


@app.command()
def parse(
    target: Annotated[Target, typer.Argument(help="Source to parse, or 'all'.")],
    data_dir: DataDir = Path("data"),
) -> None:
    """Parse the newest successful snapshots into data/staging.duckdb."""
    from . import pipeline
    from .parsers import MissingSnapshot

    targets = list(pipeline.ORDER) if target is Target.all else [target.value]
    try:
        reports, content_hash, notes = pipeline.run(targets, data_dir, log=typer.echo)
    except (pipeline.SpineMissing, pipeline.UnresolvedNames, MissingSnapshot, ValueError) as exc:
        typer.echo(f"parse failed: {exc}", err=True)
        raise typer.Exit(1) from exc

    typer.echo(
        f"\n{'source':28} {'kind':20} {'records':>8} {'new':>7} {'same':>7} "
        f"{'missing':>7} {'removed':>7}"
    )
    for report in reports:
        for source_id, per_kind in report.stats.items():
            for kind, s in per_kind.items():
                typer.echo(
                    f"{source_id:28} {kind:20} {s.records:>8} {s.new_versions:>7} "
                    f"{s.unchanged:>7} {s.missing:>7} {s.removed:>7}"
                )
    typer.echo("\ninfo:")
    for report in reports:
        for source_id, info in report.info.items():
            shown = {k: v for k, v in info.items() if k != "classes"}
            typer.echo(f"  {source_id}: {json.dumps(shown, ensure_ascii=False, default=str)}")
    if notes:
        typer.echo("\nnotes:")
        for note in notes:
            typer.echo(f"- {note}")
    typer.echo(f"\nstaging content hash: {content_hash}")


@app.command()
def check(data_dir: DataDir = Path("data")) -> None:
    """Check staging: golden facts, territory resolution and counts."""
    from .golden import check_golden, load_golden
    from .staging import Staging

    staging = Staging(data_dir)
    failed = 0
    try:
        for fact, error in check_golden(staging, load_golden()):
            state = "ok  " if error is None else "FAIL"
            failed += error is not None
            typer.echo(f"{state} {fact.id}: {fact.statement}")
            if error:
                typer.echo(f"     {error}")
        for source_id, names, territories, curated in staging.rows(
            """SELECT source_id, count(*), count(DISTINCT territory_id), sum(curated::INT)
               FROM territory_alias GROUP BY 1 ORDER BY 1"""
        ):
            typer.echo(
                f"names {source_id:28} {names:>4} spellings -> {territories:>4} territories "
                f"({curated} through the alias file)"
            )
        for kind, n in staging.rows("SELECT kind, count(*) FROM territory GROUP BY 1 ORDER BY 1"):
            typer.echo(f"territories {kind:18} {n:>6}")
    finally:
        staging.close()
    if failed:
        raise typer.Exit(1)


def _newest_build(root: Path) -> Path:
    dirs = [d for d in root.iterdir() if d.is_dir() and (d / "manifest.json").exists()
            and d.name != "previous"] if root.exists() else []  # fmt: skip
    if not dirs:
        raise typer.BadParameter(f"no build in {root}; run `public-good build`")
    return max(dirs, key=lambda d: (d / "manifest.json").stat().st_mtime)


@app.command()
def build(
    data_dir: DataDir = Path("data"),
    version: Annotated[str | None, typer.Option(help="Dataset version (default: today).")] = None,
    offline: Annotated[bool, typer.Option(help="Do not ask GitHub for earlier releases.")] = False,
    repo: Annotated[str, typer.Option(help="GitHub repository of the releases.")] = "",
) -> None:
    """Build a candidate release from staging and the curated files (data/build/<version>)."""
    from datetime import UTC, datetime

    from . import release as rel
    from .build import build as run_build
    from .build import dataset_version

    repo = repo or rel.DEFAULT_REPO
    root = data_dir / "build"
    previous_db = None
    taken: set[str] = set()
    if not offline:
        taken = rel.released_versions(repo)
        previous_manifest, previous_db = rel.fetch_previous(repo, root / "previous")
        if previous_manifest:
            typer.echo(f"previous release: {previous_manifest['dataset_version']}")
    version = version or dataset_version(datetime.now(UTC).date(), taken)
    result = run_build(data_dir, root / version, version, previous_db, log=typer.echo)
    m = result.manifest
    typer.echo(f"\nbuild {version} in {result.out_dir}")
    typer.echo(f"content hash: {m['content_sha256']}")
    for table, n in m["row_counts"].items():
        typer.echo(f"  {table:20} {n:>9,}")
    for name in ("public-good.sqlite.gz", "parquet.zip"):
        typer.echo(f"  {name:20} {m['files'][name]['bytes']:>12,} bytes")
    stale = [sid for sid, st in m["sources"].items() if st["stale"]]
    typer.echo(f"stale sources: {stale or 'none'}")
    typer.echo(f"unresolved town names: {len(result.derived.unresolved_towns)}")
    for note in result.derived.notes:
        typer.echo(f"note: {note}")


@app.command()
def validate(
    data_dir: DataDir = Path("data"),
    build_dir: Annotated[Path | None, typer.Option(help="Build to check.")] = None,
    offline: Annotated[
        bool, typer.Option(help="Compare volumes with the baseline file, not the last release.")
    ] = False,
    repo: Annotated[str, typer.Option(help="GitHub repository of the releases.")] = "",
) -> None:
    """Check a build before publication (master plan, section 7)."""
    from . import release as rel
    from .validate import validate as run_validate

    build_dir = build_dir or _newest_build(data_dir / "build")
    previous = None
    if not offline:
        previous, _ = rel.fetch_previous(repo or rel.DEFAULT_REPO, data_dir / "build" / "previous")
    result = run_validate(build_dir, data_dir, previous)
    for check in result.checks:
        typer.echo(f"{'ok  ' if check.ok else 'FAIL'} {check.name}: {check.detail}")
    typer.echo(f"\n{build_dir.name}: {'passed' if result.passed else 'FAILED'}")
    if not result.passed:
        raise typer.Exit(1)


@app.command()
def release(
    data_dir: DataDir = Path("data"),
    build_dir: Annotated[Path | None, typer.Option(help="Build to publish.")] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Confirm publication.")] = False,
    repo: Annotated[str, typer.Option(help="GitHub repository of the releases.")] = "",
) -> None:
    """Publish a validated build as a GitHub Release (tag data-<version>)."""
    from . import release as rel

    build_dir = build_dir or _newest_build(data_dir / "build")
    repo = repo or rel.DEFAULT_REPO
    manifest = rel.check_build(build_dir)
    if not yes:
        typer.echo(f"would publish {build_dir.name} to {repo}; add --yes to confirm")
        raise typer.Exit(1)
    tag = rel.publish(build_dir, data_dir, repo, log=typer.echo)
    url = rel.verify_latest(repo, manifest)
    typer.echo(f"published {tag}; {url} matches manifest.json")


class SampleKind(StrEnum):
    mentions = "mentions"
    figures = "figures"


@app.command()
def sample(
    kind: Annotated[SampleKind, typer.Argument(help="What to sample.")],
    data_dir: DataDir = Path("data"),
    build_dir: Annotated[Path | None, typer.Option(help="Build to sample.")] = None,
    size: Annotated[int | None, typer.Option(help="Sample size.")] = None,
    seed: Annotated[int, typer.Option(help="Random seed.")] = 20261205,
) -> None:
    """Draw a review sample into curated/review/ (session 3, tasks 3 and 4)."""
    from datetime import UTC, datetime

    from .review import sample_figures, sample_mentions

    build_dir = build_dir or _newest_build(data_dir / "build")
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    if kind is SampleKind.mentions:
        path = sample_mentions(build_dir, size or 100, seed, day)
    else:
        path = sample_figures(build_dir, size or 50, seed, day)
    typer.echo(f"wrote {path}")


@app.command()
def status(data_dir: DataDir = Path("data")) -> None:
    """Show fetch runs and snapshot counts per source."""
    store = SnapshotStore(data_dir)
    runs = store.db.execute(
        "SELECT id, target, started_at, finished_at, status FROM fetch_run ORDER BY started_at"
    ).fetchall()
    for run in runs:
        typer.echo(f"run {run['id']} {run['target']} {run['status']}")
        for row in store.run_summary(run["id"]):
            typer.echo(
                f"  {row['source_id']:28} snapshots={row['snapshots']} "
                f"failures={row['failures']} unchanged={row['unchanged']}"
            )
    typer.echo(f"blobs: {_count_blobs(store)}")
    store.close()


if __name__ == "__main__":
    app()
