"""Command line entry point: `uv run public-good ...`."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from .snapshots import SnapshotStore
from .update import FETCHERS

app = typer.Typer(no_args_is_help=True, help="Public Good API data pipeline.")


DataDir = Annotated[Path, typer.Option(help="Local data directory.")]


class Target(StrEnum):
    x5_navigator = "x5-navigator"
    x5_press = "x5-press"
    fund = "fund"
    tochno = "tochno"
    all = "all"


@app.command()
def fetch(
    target: Annotated[Target, typer.Argument(help="Source to fetch, or 'all'.")],
    data_dir: DataDir = Path("data"),
) -> None:
    """Download source pages and files into immutable local snapshots."""
    from .update import fetch_targets

    names = list(FETCHERS) if target is Target.all else [target.value]
    out = fetch_targets(data_dir, names, log=typer.echo)
    typer.echo(f"run {out.run_id}")
    typer.echo("\nresults:")
    typer.echo(json.dumps(out.results, ensure_ascii=False, indent=2))
    typer.echo("\nsnapshots in this run:")
    typer.echo(f"{'source':28} {'snapshots':>9} {'failures':>8} {'unchanged':>9}")
    for row in out.summary:
        typer.echo(
            f"{row['source_id']:28} {row['snapshots']:>9} {row['failures']:>8} "
            f"{row['unchanged']:>9}"
        )
    typer.echo(f"new blobs: {out.new_blobs}")
    if out.notes:
        typer.echo("\nnotes:")
        for note in out.notes:
            typer.echo(f"- {note}")
    if out.crashed:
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
def update(
    sources: Annotated[
        str,
        typer.Option(help="Comma-separated sources, 'auto' (the scheduled set) or 'all'."),
    ] = "auto",
    data_dir: DataDir = Path("data"),
    publish: Annotated[
        bool, typer.Option("--publish", help="Publish a changed build and save the state.")
    ] = False,
    repo: Annotated[str, typer.Option(help="GitHub repository of the releases.")] = "",
) -> None:
    """Scheduled run: fetch due sources, parse, build, validate, publish only on change."""
    from datetime import UTC, datetime

    from . import release as rel
    from .update import due_sources, run_update

    if sources == "auto":
        names = due_sources(datetime.now(UTC).date())
    elif sources == "all":
        names = list(FETCHERS)
    else:
        names = [s.strip() for s in sources.split(",") if s.strip()]
        unknown = [n for n in names if n not in FETCHERS]
        if unknown:
            raise typer.BadParameter(f"unknown sources {unknown}; known: {list(FETCHERS)}")
    result = run_update(data_dir, names, repo or rel.DEFAULT_REPO, publish, log=typer.echo)
    typer.echo("")
    typer.echo(result.markdown())
    if result.decision == "validation_failed":
        raise typer.Exit(1)


@app.command()
def openapi(
    out: Annotated[Path, typer.Option(help="Where to write the document.")] = Path("openapi.json"),
) -> None:
    """Write the OpenAPI 3.1 document of the REST API."""
    from .api import write_openapi

    write_openapi(out)
    typer.echo(f"wrote {out}")


@app.command()
def serve(
    db: Annotated[
        Path | None, typer.Option(help="Serve this local file instead of the latest release.")
    ] = None,
    host: Annotated[str, typer.Option(envvar="PG_HOST")] = "127.0.0.1",
    port: Annotated[int, typer.Option(envvar="PG_PORT")] = 8000,
    repo: Annotated[str, typer.Option(envvar="PG_REPO", help="Repository of the releases.")] = "",
    release_dir: Annotated[
        Path, typer.Option(envvar="PG_RELEASE_DIR", help="Where downloaded releases are kept.")
    ] = Path("data/serve"),
    interval: Annotated[
        int, typer.Option(envvar="PG_CHECK_INTERVAL", help="Seconds between release checks.")
    ] = 3600,
) -> None:
    """Run the REST API and the MCP server (streamable HTTP at /mcp)."""
    import uvicorn

    from . import release as rel
    from .api import StaticDatabase, create_app
    from .serve import ReleaseDatabase

    source = (
        StaticDatabase(db)
        if db
        else ReleaseDatabase(repo or rel.DEFAULT_REPO, release_dir, interval, log=typer.echo)
    )
    uvicorn.run(create_app(source), host=host, port=port, proxy_headers=True)


@app.command()
def mcp(
    db: Annotated[Path, typer.Option(help="Local public-good.sqlite (unpacked).")],
) -> None:
    """Run the MCP server over stdio against a local database file."""
    from .mcp_server import build_server
    from .queries import Database

    database = Database(db)
    build_server(lambda: database).run("stdio")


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
    typer.echo(f"blobs: {sum(1 for p in store.blob_dir.glob('*/*') if p.is_file())}")
    store.close()


if __name__ == "__main__":
    app()
