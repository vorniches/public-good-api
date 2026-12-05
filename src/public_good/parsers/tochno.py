"""Если быть точным: regions_collection, settlements, mun_demography and pres_grants.

Data files are read with DuckDB straight from the snapshot store; zip archives are
extracted once into data/extracted/<sha256>/.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import duckdb

from ..sources.tochno import DATASET_URL, DATASETS, choose_file, file_links
from . import ParseContext, ParseResult, StoredSnapshot

INDICATOR_FILE = Path("curated") / "indicators.csv"
INDICATOR_COLUMNS = ["id", "source_code", "source_name", "unit", "breakdown"]

# Structured columns of pres_grants kept in v1 (master plan, section 3). The application
# texts (description, goal, tasks, soc_signif), target groups, address and web site are not.
GRANT_COLUMNS = (
    "req_num", "name AS project_title", "contest", "year", "direction", "date_req",
    "implem_start", "implem_end", "region", "org", "inn", "ogrn", "money_req_grant",
    "cofunding", "total_money", "winner", "pj_geo", "link", "okato", "oktmo", "level",
)  # fmt: skip


@dataclass(frozen=True)
class Indicator:
    id: str
    source_code: str
    source_name: str
    unit: str
    breakdown: str


def load_indicators(path: Path = INDICATOR_FILE) -> list[Indicator]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != INDICATOR_COLUMNS:
            raise ValueError(f"{path}: columns must be {INDICATOR_COLUMNS}")
        rows = [Indicator(**row) for row in reader]
    for field in ("id", "source_code"):
        dup = [v for v, n in Counter(getattr(r, field) for r in rows).items() if n > 1]
        if dup:
            raise ValueError(f"{path}: duplicate {field} {dup}")
    return rows


def data_snapshot(ctx: ParseContext, result: ParseResult, dataset: str) -> StoredSnapshot:
    """Newest snapshot of the data file linked from the dataset's .md page."""
    page = result.used(ctx.require(DATASET_URL.format(name=dataset)))
    url = choose_file(file_links(ctx.text(page)))
    if url is None:
        raise ValueError(f"tochno: no data file link on the {dataset} page")
    return result.used(ctx.require(url))


def _dicts(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def parse_regions_collection(ctx: ParseContext) -> ParseResult:
    source_id = DATASETS["regions_collection"]
    result = ParseResult(source_id, ("rc_object", "rc_observation"))
    snap = data_snapshot(ctx, result, "regions_collection")
    indicators = load_indicators()
    con = duckdb.connect()
    con.execute(f"CREATE VIEW rc AS SELECT * FROM read_parquet('{ctx.path(snap)}')")

    # Objects with their code pairs; the composite regions appear under two pairs.
    pairs: dict[str, Counter] = defaultdict(Counter)
    levels: dict[str, set[str]] = defaultdict(set)
    for row in _dicts(
        con,
        """SELECT object_name, object_level, object_oktmo, object_okato, count(*) AS n
           FROM rc GROUP BY ALL""",
    ):
        pairs[row["object_name"]][(row["object_oktmo"], row["object_okato"])] += row["n"]
        levels[row["object_name"]].add(row["object_level"])
    for name in sorted(pairs):
        if len(levels[name]) != 1:
            raise ValueError(f"regions_collection: {name} has several levels {levels[name]}")
        ranked = sorted(pairs[name].items(), key=lambda kv: (-kv[1], kv[0]))
        oktmo, okato = ranked[0][0]
        result.add(
            "rc_object",
            name,
            {
                "object_name": name,
                "object_level": next(iter(levels[name])),
                "oktmo": oktmo,
                "okato": okato,
                "code_pairs": ";".join(f"{o}/{k}" for (o, k), _ in ranked),
            },
            snap,
        )

    codes = [i.source_code for i in indicators]
    found = {
        row["indicator_code"]: row
        for row in _dicts(
            con,
            """SELECT indicator_code, any_value(indicator_name) AS name,
                      count(DISTINCT indicator_name) AS names
               FROM rc WHERE list_contains(?, indicator_code) GROUP BY 1""",
            [codes],
        )
    }
    for ind in indicators:
        row = found.get(ind.source_code)
        if row is None:
            raise ValueError(f"indicator {ind.id}: code {ind.source_code} not in the file")
        if row["names"] != 1 or row["name"] != ind.source_name:
            raise ValueError(
                f"indicator {ind.id}: source name differs from {INDICATOR_FILE}: {row['name']!r}"
            )

    rows = _dicts(
        con,
        """SELECT indicator_code, indicator_name, subsection, object_name, object_level,
                  object_oktmo, object_okato, year, indicator_value AS value,
                  indicator_unit AS unit, comment, section, version_date
           FROM rc WHERE list_contains(?, indicator_code)
           ORDER BY indicator_code, object_name, year, subsection""",
        [codes],
    )
    for row in rows:
        key = "|".join(str(row[k]) for k in ("indicator_code", "object_name", "year", "subsection"))
        result.add("rc_observation", key, row, snap)
    result.info = {
        "objects": len(pairs),
        "indicators": len(indicators),
        "observations": len(rows),
        "file_rows": con.execute("SELECT count(*) FROM rc").fetchall()[0][0],
    }
    return result


def parse_settlements(ctx: ParseContext) -> ParseResult:
    source_id = DATASETS["settlements"]
    result = ParseResult(source_id, ("settlement_row",))
    snap = data_snapshot(ctx, result, "settlements")
    path = ctx.extract(snap, ".csv")
    con = duckdb.connect()
    rows = _dicts(con, f"SELECT * FROM read_csv('{path}', all_varchar = true, header = true)")
    # No column identifies a row: the key is the row's place description plus a counter
    # for the few rows that repeat it.
    seen: Counter = Counter()
    for row in rows:
        base = "|".join(
            str(row[k] or "")
            for k in (
                "terson",
                "municipality_up_name",
                "municipality_down_name",
                "settlement_name",
                "district",
                "urban_type",
            )
        )
        seen[base] += 1
        result.add(
            "settlement_row", f"{base}|{seen[base]}", {**row, "occurrence": seen[base]}, snap
        )
    result.info = {"rows": len(rows)}
    return result


def parse_mun_demography(ctx: ParseContext) -> ParseResult:
    source_id = DATASETS["mun_demography"]
    result = ParseResult(source_id, ("mun_year",))
    snap = data_snapshot(ctx, result, "mun_demography")
    path = ctx.extract(snap, ".parquet")
    con = duckdb.connect()
    rows = _dicts(
        con,
        f"""SELECT oktmo, year, region, mun_type, municipality, not_zato, population,
                   average_population, deaths, births, migration, mortality_rate,
                   birth_rate, migration_rate
            FROM read_parquet('{path}') ORDER BY oktmo, year""",
    )
    for row in rows:
        result.add("mun_year", f"{row['oktmo']}|{row['year']}", row, snap)
    result.info = {
        "rows": len(rows),
        "municipalities": len({r["oktmo"] for r in rows}),
        "years": f"{min(r['year'] for r in rows)}-{max(r['year'] for r in rows)}",
    }
    return result


def parse_pres_grants(ctx: ParseContext) -> ParseResult:
    source_id = DATASETS["pres_grants"]
    result = ParseResult(source_id, ("grant_application",))
    snap = data_snapshot(ctx, result, "pres_grants")
    path = ctx.extract(snap, ".parquet")
    con = duckdb.connect()
    con.execute(f"CREATE VIEW g AS SELECT * FROM read_parquet('{path}')")
    counts = dict(
        con.execute(
            "SELECT coalesce(CAST(winner AS VARCHAR), 'null'), count(*) FROM g GROUP BY 1"
        ).fetchall()
    )
    rows = _dicts(con, f"SELECT {', '.join(GRANT_COLUMNS)} FROM g WHERE winner ORDER BY req_num")
    for row in rows:
        result.add("grant_application", row["req_num"], row, snap)
    result.info = {"file_rows": sum(counts.values()), "winner_flag": counts, "winners": len(rows)}
    return result


PARSERS = {
    "tochno_regions_collection": parse_regions_collection,
    "tochno_settlements": parse_settlements,
    "tochno_mun_demography": parse_mun_demography,
    "tochno_pres_grants": parse_pres_grants,
}
