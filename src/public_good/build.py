"""`build` command (master plan, phase 4): staging + curated files -> a candidate release.

A build directory (data/build/<dataset version>/) holds:

- public-good.sqlite: every table of master plan section 4, FTS5 indexes;
- public-good.sqlite.gz, parquet/<table>.parquet and parquet.zip;
- manifest.json: versions, per-source fetch state and staleness, row and record counts,
  SHA-256 of every file and a content hash over table data;
- CHANGES.md (against the previous release) and ATTRIBUTION.md, in Russian.

Rows are written in key order and carry no build times, so the same staging and curated
files give the same content hash. The content hash leaves out our own observation times
(the `snapshot` and `fetch_run` tables, `source_record.last_seen_at`, `last_snapshot_id`
and `missing_count`): a fetch that finds nothing new changes them but not the data.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from . import figures, pipeline
from .links import Derived, derive
from .snapshots import schema_sql
from .sources import SOURCES
from .staging import SCHEMA_VERSION, Staging

DB_FILE = "public-good.sqlite"
DB_ASSET = "public-good.sqlite.gz"
PARQUET_DIR = "parquet"
PARQUET_ASSET = "parquet.zip"
MANIFEST = "manifest.json"
CHANGES = "CHANGES.md"
ATTRIBUTION = "ATTRIBUTION.md"
OPENAPI = "openapi.json"
ASSETS = (DB_ASSET, PARQUET_ASSET, MANIFEST, CHANGES, ATTRIBUTION, OPENAPI)

# Tables in load order, with the columns that make a row unique (the sort key).
TABLES: dict[str, tuple[str, ...]] = {
    "schema_meta": ("key",),
    "source": ("id",),
    "fetch_run": ("id",),
    "snapshot": ("id",),
    "source_record": ("id",),
    "territory": ("id",),
    "territory_alias": ("territory_id", "alias", "source_id"),
    "organization": ("id",),
    "organization_name": ("organization_id", "name", "source_id"),
    "program": ("id",),
    "program_alias": ("program_id", "alias", "source_id"),
    "program_relation": ("parent_id", "child_id", "relation"),
    "document": ("id",),
    "grant_application": ("req_num",),
    "indicator": ("id",),
    "observation": (
        "indicator_id", "subject_type", "subject_id", "breakdown", "period_start", "period_end",
    ),
    "presence_claim": ("program_id", "territory_id", "period_start", "period_end",
                       "source_record_id"),
    "mention": ("document_id", "entity_type", "entity_id", "method"),
    "link": ("entity_a_type", "entity_a_id", "entity_b_type", "entity_b_id", "link_type"),
}  # fmt: skip
# Left out of the content hash: our own observation times (see the module docstring).
HASH_SKIP_TABLES = {"snapshot", "fetch_run"}
HASH_SKIP_COLUMNS = {"source_record": {"last_seen_at", "last_snapshot_id", "missing_count"}}

# Municipal demography (mun_demography), names as the dataset page gives them.
MUN_INDICATORS = {
    "mun_population": ("population", "Численность населения на 1 января соответствующего года",
                       "человек"),
    "mun_average_population": ("average_population", "Среднегодовая численность населения",
                               "человек"),
    "mun_deaths": ("deaths", "Число умерших", "человек"),
    "mun_births": ("births", "Число родившихся", "человек"),
    "mun_migration": ("migration", "Миграционный прирост", "человек"),
    "mun_mortality_rate": ("mortality_rate", "Общий коэффициент смертности, на 1 человеко-год",
                           "на 1 человеко-год"),
    "mun_birth_rate": ("birth_rate", "Общий коэффициент рождаемости, на 1 человеко-год",
                       "на 1 человеко-год"),
    "mun_migration_rate": ("migration_rate",
                           "Коэффициент миграционного прироста, на 1 человеко-год",
                           "на 1 человеко-год"),
}  # fmt: skip
TOCHNO_PAGES = {
    "tochno_regions_collection": "https://tochno.st/datasets/regions_collection",
    "tochno_mun_demography": "https://tochno.st/datasets/mun_demography",
}


def _dicts(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def schema_columns() -> dict[str, list[str]]:
    con = sqlite3.connect(":memory:")
    con.executescript(schema_sql())
    out = {t: [r[1] for r in con.execute(f"PRAGMA table_info({t})")] for t in TABLES}
    con.close()
    return out


# Collecting the tables -----------------------------------------------------------------


def collect(staging: Staging, state_db: Path, derived: Derived) -> dict[str, list[dict]]:
    con = staging.con
    tables: dict[str, list[dict]] = {}
    tables["schema_meta"] = [{"key": "schema_version", "value": SCHEMA_VERSION}]
    tables["source"] = [dict(s) for s in SOURCES]

    tables["source_record"] = _dicts(con, "SELECT * FROM source_record")
    snapshot_ids = {r["snapshot_id"] for r in tables["source_record"]} | {
        r["last_snapshot_id"] for r in tables["source_record"]
    }
    state = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True)
    state.row_factory = sqlite3.Row
    snaps = [
        dict(r)
        for r in state.execute("SELECT * FROM snapshot ORDER BY id")
        if r["id"] in snapshot_ids
    ]
    run_ids = {s["run_id"] for s in snaps if s["run_id"]}
    tables["fetch_run"] = [
        dict(r) for r in state.execute("SELECT * FROM fetch_run ORDER BY id") if r["id"] in run_ids
    ]
    state.close()
    tables["snapshot"] = snaps

    tables["territory"] = _dicts(con, "SELECT * FROM territory")
    tables["territory_alias"] = _dicts(con, "SELECT * FROM territory_alias")
    tables["organization"] = _dicts(con, "SELECT * FROM organization")
    tables["organization_name"] = _dicts(con, "SELECT * FROM organization_name")
    tables["program"] = derived.programs
    tables["program_alias"] = derived.program_aliases
    tables["program_relation"] = derived.program_relations
    tables["document"] = derived.documents
    tables["grant_application"] = _dicts(
        con, "SELECT * EXCLUDE (inn, ogrn, region, oktmo) FROM grant_application"
    )

    indicators = [
        {"id": r["id"], "name": r["name"], "unit": r["unit"], "source_id": r["source_id"],
         "methodology_url": TOCHNO_PAGES["tochno_regions_collection"],
         "source_indicator_code": r["source_indicator_code"]}
        for r in _dicts(con, "SELECT * FROM indicator")
    ]  # fmt: skip
    indicators += [
        {"id": iid, "name": name, "unit": unit, "source_id": "tochno_mun_demography",
         "methodology_url": TOCHNO_PAGES["tochno_mun_demography"],
         "source_indicator_code": column}
        for iid, (column, name, unit) in MUN_INDICATORS.items()
    ]  # fmt: skip
    indicators += [
        {"id": iid, "name": name, "unit": unit, "source_id": "x5_press", "methodology_url": None,
         "source_indicator_code": None}
        for iid, (name, unit) in figures.INDICATORS.items()
    ]  # fmt: skip
    tables["indicator"] = indicators

    observations = _dicts(con, "SELECT * EXCLUDE (object_name, year) FROM observation")
    for row in observations:
        row.update(method=None, snippet=None)
    mun_selects = " UNION ALL ".join(
        f"""SELECT '{iid}' AS indicator_id, 'territory' AS subject_type,
                   'm-' || oktmo AS subject_id, '' AS breakdown,
                   year || '-01-01' AS period_start, year || '-12-31' AS period_end,
                   {column}::DOUBLE AS value, NULL AS value_text, source_record_id,
                   NULL AS method, NULL AS snippet
            FROM current_mun_demography WHERE {column} IS NOT NULL"""
        for iid, (column, _, _) in MUN_INDICATORS.items()
    )
    observations += _dicts(con, mun_selects)
    observations += derived.figures
    tables["observation"] = observations

    tables["presence_claim"] = derived.presence_claims
    tables["mention"] = [
        {"document_id": m.document_id, "entity_type": m.entity_type, "entity_id": m.entity_id,
         "method": m.method, "confidence": m.confidence, "snippet": m.snippet}
        for m in derived.mentions
    ]  # fmt: skip
    tables["link"] = derived.links
    return tables


def _sort_key(keys: tuple[str, ...]):
    def key(row: dict) -> tuple:
        return tuple((row[k] is None, row[k] if row[k] is not None else "") for k in keys)

    return key


def write_sqlite(path: Path, tables: dict[str, list[dict]]) -> dict[str, int]:
    if path.exists():
        path.unlink()
    columns = schema_columns()
    con = sqlite3.connect(path)
    con.executescript(schema_sql())
    con.execute("PRAGMA foreign_keys = OFF")  # checked afterwards by validation
    con.execute("DELETE FROM schema_meta")
    counts = {}
    for table, keys in TABLES.items():
        cols = columns[table]
        rows = sorted(tables[table], key=_sort_key(keys))
        extra = {k for r in rows for k in r} - set(cols)
        if extra:
            raise ValueError(f"{table}: columns not in schema.sql: {sorted(extra)}")
        con.executemany(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            [tuple(_sql_value(r.get(c)) for c in cols) for r in rows],
        )
        counts[table] = len(rows)
    _write_fts(con)
    _write_indexes(con)
    con.commit()
    con.execute("VACUUM")
    con.close()
    return counts


def _sql_value(value: object) -> object:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _write_fts(con: sqlite3.Connection) -> None:
    """Full-text search over documents, programs and organizations (FTS5)."""
    tokenizer = "tokenize = 'unicode61 remove_diacritics 2'"
    con.executescript(
        f"""
        CREATE VIRTUAL TABLE document_fts USING fts5(id UNINDEXED, title, text, {tokenizer});
        INSERT INTO document_fts SELECT id, title, text FROM document ORDER BY id;
        CREATE VIRTUAL TABLE program_fts USING fts5(id UNINDEXED, name, aliases, {tokenizer});
        INSERT INTO program_fts
          SELECT p.id, p.name, (SELECT group_concat(alias, ' | ') FROM
                                  (SELECT alias FROM program_alias a WHERE a.program_id = p.id
                                   ORDER BY alias))
          FROM program p ORDER BY p.id;
        CREATE VIRTUAL TABLE organization_fts USING fts5(id UNINDEXED, inn UNINDEXED, names,
                                                         {tokenizer});
        INSERT INTO organization_fts
          SELECT o.id, o.inn, (SELECT group_concat(name, ' | ') FROM
                                 (SELECT name FROM organization_name n
                                  WHERE n.organization_id = o.id ORDER BY name))
          FROM organization o ORDER BY o.id;
        """
    )


# Lookup indexes for the API (queries.py). They change the file, not the content hash.
API_INDEXES = {
    "territory_parent": "territory (parent_id)",
    "grant_organization": "grant_application (organization_id, winner)",
    "grant_territory": "grant_application (territory_id, winner)",
    "mention_entity": "mention (entity_type, entity_id)",
    "presence_territory": "presence_claim (territory_id)",
    "observation_subject": "observation (subject_type, subject_id, indicator_id)",
}


def _write_indexes(con: sqlite3.Connection) -> None:
    for name, target in API_INDEXES.items():
        con.execute(f"CREATE INDEX {name} ON {target}")


def content_hash(db_path: Path) -> str:
    """SHA-256 over table data in key order, without our observation times."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    columns = schema_columns()
    digest = hashlib.sha256()
    for table, keys in TABLES.items():
        if table in HASH_SKIP_TABLES:
            continue
        cols = [c for c in columns[table] if c not in HASH_SKIP_COLUMNS.get(table, set())]
        digest.update(f"\n#{table}\n".encode())
        order = ", ".join(keys)
        for row in con.execute(f"SELECT {', '.join(cols)} FROM {table} ORDER BY {order}"):
            digest.update(json.dumps(row, ensure_ascii=False).encode("utf-8") + b"\n")
    con.close()
    return digest.hexdigest()


# Files ---------------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def write_parquet(db_path: Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    columns = schema_columns()
    duck = duckdb.connect()
    written = []
    for table, keys in TABLES.items():
        cur = src.execute(f"SELECT * FROM {table} ORDER BY {', '.join(keys)}")
        names = [d[0] for d in cur.description]
        rows = cur.fetchall()
        arrow = pa.Table.from_pylist(
            [dict(zip(names, r, strict=True)) for r in rows],
            schema=_arrow_schema(src, table, columns[table]),
        )
        duck.register("_t", arrow)
        target = out_dir / f"{table}.parquet"
        duck.execute(f"COPY (SELECT * FROM _t) TO '{target}' (FORMAT parquet, COMPRESSION zstd)")
        duck.unregister("_t")
        written.append(target)
    duck.close()
    src.close()
    return written


def _arrow_schema(con: sqlite3.Connection, table: str, cols: list[str]) -> pa.Schema:
    types = {r[1]: (r[2] or "").upper() for r in con.execute(f"PRAGMA table_info({table})")}
    mapping = {"INTEGER": pa.int64(), "REAL": pa.float64(), "TEXT": pa.string()}
    return pa.schema([(c, mapping.get(types[c], pa.string())) for c in cols])


def gzip_file(src: Path, dst: Path) -> None:
    with (
        src.open("rb") as fin,
        dst.open("wb") as raw,
        gzip.GzipFile(filename=src.name, mode="wb", fileobj=raw, mtime=0) as gz,
    ):
        shutil.copyfileobj(fin, gz, 1 << 20)


def zip_dir(files: list[Path], dst: Path, prefix: str) -> None:
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in sorted(files):
            info = zipfile.ZipInfo(f"{prefix}/{path.name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())


# Source state --------------------------------------------------------------------------


def source_status(state_db: Path) -> dict[str, dict[str, object]]:
    """Per source: last fetch, last successful fetch and staleness.

    A run of a source failed when a URL that has worked before (a successful snapshot at
    any time) failed in it. URLs that have never worked (the fund's /directions index, 404
    since the first run) do not make a source stale. A source never fetched is stale.
    """
    con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True)
    good_urls = {
        (s, u)
        for s, u in con.execute(
            "SELECT DISTINCT source_id, url FROM snapshot WHERE error IS NULL "
            "AND content_sha256 IS NOT NULL"
        )
    }
    runs: dict[str, dict[str, dict]] = defaultdict(dict)
    for source_id, run_id, url, fetched_at, error, sha in con.execute(
        "SELECT source_id, coalesce(run_id, ''), url, fetched_at, error, content_sha256 "
        "FROM snapshot ORDER BY fetched_at, id"
    ):
        run = runs[source_id].setdefault(run_id, {"last": fetched_at, "failed": []})
        run["last"] = max(run["last"], fetched_at)
        if (error is not None or sha is None) and (source_id, url) in good_urls:
            run["failed"].append(url)
    con.close()
    status = {}
    for source in SOURCES:
        sid = source["id"]
        ordered = sorted(runs.get(sid, {}).values(), key=lambda r: r["last"])
        last = ordered[-1] if ordered else None
        good = [r for r in ordered if not r["failed"]]
        status[sid] = {
            "last_fetch_at": last["last"] if last else None,
            "last_success_at": good[-1]["last"] if good else None,
            "stale": last is None or bool(last["failed"]),
            "failed_urls": sorted(set(last["failed"]))[:20] if last else [],
        }
    return status


def record_counts(staging: Staging) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for source_id, kind, n in staging.rows(
        "SELECT source_id, record_kind, count(*) FROM current_record GROUP BY 1, 2 ORDER BY 1, 2"
    ):
        out[source_id][kind] = n
    return dict(out)


# Version and the whole build ------------------------------------------------------------


def dataset_version(day: date, taken: set[str]) -> str:
    """'YYYY.MM.DD', or 'YYYY.MM.DD-N' for the N-th build of a day already released."""
    base = day.strftime("%Y.%m.%d")
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


@dataclass
class BuildResult:
    out_dir: Path
    version: str
    manifest: dict
    derived: Derived


def build(
    data_dir: Path,
    out_dir: Path,
    version: str,
    previous_db: Path | None = None,
    log=print,
) -> BuildResult:
    from .reports import attribution_md, changes_md

    out_dir.mkdir(parents=True, exist_ok=True)
    staging = Staging(data_dir)
    try:
        staging.execute(pipeline.VIEWS)
        log("deriving links, mentions and figures")
        derived = derive(staging)
        log("collecting tables")
        tables = collect(staging, data_dir / "state.db", derived)
        counts = record_counts(staging)
        current_keys = staging.rows(
            """SELECT source_id, record_kind, natural_key, record_sha256 FROM current_record
               ORDER BY ALL"""
        )
    finally:
        staging.close()

    db_path = out_dir / DB_FILE
    log(f"writing {db_path}")
    row_counts = write_sqlite(db_path, tables)
    chash = content_hash(db_path)
    log("writing parquet")
    parquet_files = write_parquet(db_path, out_dir / PARQUET_DIR)
    zip_dir(parquet_files, out_dir / PARQUET_ASSET, PARQUET_DIR)
    gzip_file(db_path, out_dir / DB_ASSET)

    status = source_status(data_dir / "state.db")
    (out_dir / CHANGES).write_text(changes_md(version, current_keys, previous_db), encoding="utf-8")
    (out_dir / ATTRIBUTION).write_text(attribution_md(SOURCES), encoding="utf-8")
    from .api import write_openapi

    write_openapi(out_dir / OPENAPI)

    files = {}
    for name in (DB_ASSET, PARQUET_ASSET, CHANGES, ATTRIBUTION, OPENAPI):
        path = out_dir / name
        files[name] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
    files[DB_FILE] = {"sha256": sha256_file(db_path), "bytes": db_path.stat().st_size}
    for path in parquet_files:
        files[f"{PARQUET_DIR}/{path.name}"] = {
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
        }
    manifest = {
        "dataset_version": version,
        "schema_version": SCHEMA_VERSION,
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "content_sha256": chash,
        "content_hash_excludes": {
            "tables": sorted(HASH_SKIP_TABLES),
            "columns": {t: sorted(c) for t, c in HASH_SKIP_COLUMNS.items()},
        },
        "sources": status,
        "record_counts": counts,
        "row_counts": row_counts,
        "files": dict(sorted(files.items())),
    }
    (out_dir / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return BuildResult(out_dir, version, manifest, derived)
