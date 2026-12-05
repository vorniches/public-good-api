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
