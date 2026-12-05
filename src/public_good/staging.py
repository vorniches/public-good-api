"""Staging database (data/staging.duckdb): parsed records with their observation history.

Every parsed record has a natural key (master plan, section 6). `source_record` keeps one
row per (source, kind, natural key, record hash):

- an unchanged hash only moves `last_seen_at` (and `last_snapshot_id`);
- a changed hash adds a new version and keeps the old one;
- a record missing from the parsed input gets `removed_at` only after it is missing in two
  consecutive parses of different input snapshots (two successful fetches).

Observation times are snapshot fetch times, never the time of parsing, so parsing the same
snapshots twice leaves every table unchanged.

Each record kind has one typed table that stores the payload of every version, keyed by
`source_record_id`. Views named `current_*` show the latest version of every record that is
not removed.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb
import pyarrow as pa

from .snapshots import schema_sql

STAGING_FILE = "staging.duckdb"


@dataclass(frozen=True)
class Kind:
    name: str
    table: str
    columns: tuple[tuple[str, str], ...]  # (column, DuckDB type), payload only

    @property
    def column_names(self) -> list[str]:
        return [name for name, _ in self.columns]


def _kind(name: str, table: str, *columns: str) -> Kind:
    parsed = []
    for spec in columns:
        col, _, typ = spec.partition(" ")
        parsed.append((col, typ or "VARCHAR"))
    return Kind(name, table, tuple(parsed))


KINDS: dict[str, Kind] = {
    k.name: k
    for k in (
        _kind(
            "x5_project",
            "stg_x5_project",
            "slug", "url", "name", "page_title", "description", "value_text", "how_text",
            "results_text",
        ),
        _kind(
            "x5_chip",
            "stg_x5_chip",
            "project_slug", "label", "is_legend BOOLEAN", "style", "style_basis", "css_color",
        ),
        _kind("x5_shelf_item", "stg_x5_shelf_item", "name", "group_name", "url"),
        _kind(
            "press_item",
            "stg_press_item",
            "item_id BIGINT", "slug", "url", "pub_date", "published_at", "title",
            "content_text", "pdf_url", "program_tag", "program_tag_slug", "program_ids",
            "formats", "meta_keywords",
        ),
        _kind(
            "fund_news",
            "stg_fund_news",
            "slug", "url", "title", "og_title", "description", "date_text", "published_at",
            "page_type", "event_location", "event_period_text", "text",
        ),
        _kind(
            "fund_direction",
            "stg_fund_direction",
            "slug", "url", "name", "description", "about_text", "og_title",
        ),
        _kind("fund_project", "stg_fund_project", "direction_slug", "name", "description", "links"),
        _kind(
            "rc_object",
            "stg_rc_object",
            "object_name", "object_level", "oktmo", "okato", "code_pairs",
        ),
        _kind(
            "rc_observation",
            "stg_rc_observation",
            "indicator_code", "indicator_name", "subsection", "object_name", "object_level",
            "object_oktmo", "object_okato", "year INTEGER", "value DOUBLE", "unit", "comment",
            "section", "version_date",
        ),
        _kind(
            "mun_year",
            "stg_mun_demography",
            "oktmo", "year INTEGER", "region", "mun_type", "municipality", "not_zato INTEGER",
            "population BIGINT", "average_population DOUBLE", "deaths BIGINT", "births BIGINT",
            "migration BIGINT", "mortality_rate DOUBLE", "birth_rate DOUBLE",
            "migration_rate DOUBLE",
        ),
        _kind(
            "settlement_row",
            "stg_settlement",
            "indicator_name", "indicator_unit", "urban_type", "federal_district", "region",
            "region_iso_code", "municipality_up_name", "municipality_down_name",
            "settlement_name", "district", "terson", "pop_total", "pop_men", "pop_women",
            "capital_marker", "okato", "oktmo", "geo_lat", "geo_lon", "postal_code",
            "fias_code", "fias_level", "city_type", "city_type_full", "settlement_type",
            "settlement_type_full", "qc", "occurrence INTEGER",
        ),
        _kind(
            "grant_application",
            "stg_grant_application",
            "req_num", "project_title", "contest", "year INTEGER", "direction", "date_req",
            "implem_start", "implem_end", "region", "org", "inn", "ogrn",
            "money_req_grant DOUBLE", "cofunding DOUBLE", "total_money DOUBLE",
            "winner BOOLEAN", "pj_geo", "link", "okato", "oktmo", "level",
        ),
    )
}  # fmt: skip

# Tables rebuilt from current records and curated files on every parse.
DERIVED_DDL = """
CREATE TABLE IF NOT EXISTS parse_input (
    source_id   VARCHAR PRIMARY KEY,
    input_hash  VARCHAR NOT NULL,      -- hash of the snapshot ids the last parse read
    fetch_time  VARCHAR NOT NULL       -- newest fetched_at among them
);
CREATE TABLE IF NOT EXISTS territory (
    id               VARCHAR PRIMARY KEY,
    kind             VARCHAR NOT NULL,
    name             VARCHAR NOT NULL,
    oktmo            VARCHAR,
    okato            VARCHAR,
    iso_3166_2       VARCHAR,
    parent_id        VARCHAR,
    lat              DOUBLE,
    lon              DOUBLE,
    valid_from       VARCHAR,
    valid_to         VARCHAR,
    origin_source_id VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS territory_alias (
    territory_id VARCHAR NOT NULL,
    alias        VARCHAR NOT NULL,     -- the spelling exactly as the source publishes it
    source_id    VARCHAR NOT NULL,
    curated      BOOLEAN NOT NULL,     -- resolved through curated/territory_aliases.csv
    basis        VARCHAR NOT NULL,     -- 'name' (exact normalized name) or 'alias_file'
    PRIMARY KEY (territory_id, alias, source_id)
);
CREATE TABLE IF NOT EXISTS indicator (
    id                    VARCHAR PRIMARY KEY,
    source_indicator_code VARCHAR NOT NULL,
    name                  VARCHAR NOT NULL,
    unit                  VARCHAR,
    breakdown             VARCHAR NOT NULL,
    source_id             VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS organization (
    id             VARCHAR PRIMARY KEY,
    inn            VARCHAR NOT NULL UNIQUE,
    ogrn           VARCHAR,
    ogrn_variants  INTEGER NOT NULL,
    name_canonical VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS organization_name (
    organization_id VARCHAR NOT NULL,
    name            VARCHAR NOT NULL,
    source_id       VARCHAR NOT NULL,
    PRIMARY KEY (organization_id, name, source_id)
);
CREATE TABLE IF NOT EXISTS fund_news_class (
    slug     VARCHAR PRIMARY KEY,
    doc_kind VARCHAR NOT NULL,
    rule     VARCHAR NOT NULL
);
"""

CORE_DDL = """
CREATE TABLE IF NOT EXISTS meta (key VARCHAR PRIMARY KEY, value VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS source_record (
    id               BIGINT PRIMARY KEY,
    snapshot_id      BIGINT NOT NULL,   -- snapshot where this version was first seen
    last_snapshot_id BIGINT NOT NULL,   -- newest snapshot that still had it
    source_id        VARCHAR NOT NULL,
    record_kind      VARCHAR NOT NULL,
    natural_key      VARCHAR NOT NULL,
    record_sha256    VARCHAR NOT NULL,
    first_seen_at    VARCHAR NOT NULL,
    last_seen_at     VARCHAR NOT NULL,
    removed_at       VARCHAR,
    missing_count    INTEGER NOT NULL DEFAULT 0,
    UNIQUE (source_id, record_kind, natural_key, record_sha256)
);
CREATE OR REPLACE VIEW current_record AS
SELECT * FROM (
    SELECT *, row_number() OVER (
        PARTITION BY source_id, record_kind, natural_key
        ORDER BY last_seen_at DESC, id DESC) AS version_rank
    FROM source_record)
WHERE version_rank = 1 AND removed_at IS NULL;
"""


def _schema_version() -> str:
    text = schema_sql()
    match = re.search(r"'schema_version', '([^']+)'", text)
    if match is None:
        raise ValueError("schema.sql has no schema_version")
    return match.group(1)


SCHEMA_VERSION = _schema_version()


def _typed_ddl(kind: Kind) -> str:
    cols = ",\n    ".join(f"{name} {typ}" for name, typ in kind.columns)
    return (
        f"CREATE TABLE IF NOT EXISTS {kind.table} (\n"
        f"    source_record_id BIGINT PRIMARY KEY,\n    {cols}\n);\n"
        f"CREATE OR REPLACE VIEW current_{kind.table.removeprefix('stg_')} AS\n"
        f"SELECT t.*, r.natural_key, r.first_seen_at, r.last_seen_at, r.last_snapshot_id\n"
        f"FROM {kind.table} t JOIN current_record r ON r.id = t.source_record_id;\n"
    )


def _plain(value: object) -> object:
    """Payload value in a stable, JSON-friendly form."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def record_hash(data: dict[str, object]) -> str:
    blob = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass
class Record:
    kind: str
    key: str
    data: dict[str, object]
    snapshot_id: int
    fetched_at: str
    sha256: str = field(init=False)

    def __post_init__(self) -> None:
        spec = KINDS[self.kind]
        missing = set(spec.column_names) ^ set(self.data)
        if missing:
            raise ValueError(f"{self.kind} {self.key}: payload columns differ: {sorted(missing)}")
        self.data = {name: _plain(self.data[name]) for name in spec.column_names}
        self.sha256 = record_hash(self.data)


@dataclass
class UpsertStats:
    kind: str
    records: int = 0
    new_versions: int = 0
    unchanged: int = 0
    missing: int = 0
    removed: int = 0


class Staging:
    def __init__(self, data_dir: Path | str = "data") -> None:
        self.path = Path(data_dir) / STAGING_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(self.path))
        self.con.execute(CORE_DDL)
        for kind in KINDS.values():
            self.con.execute(_typed_ddl(kind))
        self.con.execute(DERIVED_DDL)
        self.con.execute(
            "INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", [SCHEMA_VERSION]
        )

    def close(self) -> None:
        self.con.close()

    # queries

    def rows(self, sql: str, params: Sequence[object] | None = None) -> list[tuple]:
        return self.con.execute(sql, params or []).fetchall()

    def value(self, sql: str, params: Sequence[object] | None = None) -> object:
        rows = self.rows(sql, params)
        return rows[0][0] if rows else None

    def execute(self, sql: str, params: Sequence[object] | None = None) -> None:
        self.con.execute(sql, params or [])

    def insert_rows(self, table: str, rows: list[dict[str, object]]) -> None:
        if not rows:
            return
        arrow = pa.Table.from_pylist(rows)
        cols = ", ".join(arrow.column_names)
        self.con.register("_rows", arrow)
        try:
            self.con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM _rows")
        finally:
            self.con.unregister("_rows")

    def replace_rows(self, table: str, rows: list[dict[str, object]], where: str = "") -> None:
        self.con.execute(f"DELETE FROM {table} {where}")
        self.insert_rows(table, rows)

    # upsert

    def upsert(
        self,
        source_id: str,
        kinds: Iterable[str],
        records: list[Record],
        snapshot_ids: Iterable[int],
        fetch_time: str,
    ) -> dict[str, UpsertStats]:
        """Merge one parse of a source into staging.

        `kinds` is every record kind this parser produces for the source; records of those
        kinds that are absent from `records` count as missing. `snapshot_ids` are the
        snapshots the parse read; a parse of the same snapshots as last time is not a new
        fetch and does not advance the missing counters.
        """
        kinds = sorted(set(kinds))
        stats = {kind: UpsertStats(kind) for kind in kinds}
        seen: dict[tuple[str, str], Record] = {}
        for rec in records:
            if rec.kind not in stats:
                raise ValueError(f"record kind {rec.kind} not declared for {source_id}")
            previous = seen.get((rec.kind, rec.key))
            if previous is not None and previous.sha256 != rec.sha256:
                raise ValueError(f"{source_id}: two different records for {rec.kind} {rec.key}")
            seen[(rec.kind, rec.key)] = rec
            stats[rec.kind].records += 1 if previous is None else 0
        records = sorted(seen.values(), key=lambda r: (r.kind, r.key))

        input_hash = hashlib.sha256(
            ",".join(str(i) for i in sorted(set(snapshot_ids))).encode()
        ).hexdigest()
        last_input = self.value(
            "SELECT input_hash FROM parse_input WHERE source_id = ?", [source_id]
        )
        new_fetch = last_input != input_hash

        incoming = pa.Table.from_pylist(
            [
                {
                    "record_kind": r.kind,
                    "natural_key": r.key,
                    "record_sha256": r.sha256,
                    "snapshot_id": r.snapshot_id,
                    "fetched_at": r.fetched_at,
                }
                for r in records
            ],
            schema=pa.schema(
                [
                    ("record_kind", pa.string()),
                    ("natural_key", pa.string()),
                    ("record_sha256", pa.string()),
                    ("snapshot_id", pa.int64()),
                    ("fetched_at", pa.string()),
                ]
            ),
        )
        con = self.con
        con.register("_incoming", incoming)
        try:
            # Count per kind before touching anything.
            for kind, known in self.rows(
                """SELECT i.record_kind, count(*) FROM _incoming i JOIN source_record r
                     ON r.source_id = ? AND r.record_kind = i.record_kind
                    AND r.natural_key = i.natural_key AND r.record_sha256 = i.record_sha256
                   GROUP BY 1""",
                [source_id],
            ):
                stats[kind].unchanged = known
            for kind in kinds:
                stats[kind].new_versions = stats[kind].records - stats[kind].unchanged

            # Known versions: move last_seen_at forward, clear missing state.
            con.execute(
                """UPDATE source_record r SET
                     last_seen_at = greatest(r.last_seen_at, i.fetched_at),
                     last_snapshot_id = CASE WHEN i.fetched_at >= r.last_seen_at
                                             THEN i.snapshot_id ELSE r.last_snapshot_id END,
                     missing_count = 0,
                     removed_at = NULL
                   FROM _incoming i
                   WHERE r.source_id = ? AND r.record_kind = i.record_kind
                     AND r.natural_key = i.natural_key AND r.record_sha256 = i.record_sha256""",
                [source_id],
            )
            # New versions.
            next_id = int(self.value("SELECT coalesce(max(id), 0) FROM source_record"))
            con.execute(
                """INSERT INTO source_record
                     (id, snapshot_id, last_snapshot_id, source_id, record_kind, natural_key,
                      record_sha256, first_seen_at, last_seen_at, removed_at, missing_count)
                   SELECT ? + row_number() OVER (ORDER BY i.record_kind, i.natural_key),
                          i.snapshot_id, i.snapshot_id, ?, i.record_kind, i.natural_key,
                          i.record_sha256, i.fetched_at, i.fetched_at, NULL, 0
                   FROM _incoming i
                   WHERE NOT EXISTS (
                     SELECT 1 FROM source_record r
                     WHERE r.source_id = ? AND r.record_kind = i.record_kind
                       AND r.natural_key = i.natural_key AND r.record_sha256 = i.record_sha256)""",
                [next_id, source_id, source_id],
            )
            # Typed payloads for the versions just created.
            for kind in kinds:
                spec = KINDS[kind]
                rows = [
                    {"natural_key": r.key, "record_sha256": r.sha256, **r.data}
                    for r in records
                    if r.kind == kind
                ]
                if not rows:
                    continue
                payload = pa.Table.from_pylist(rows)
                cols = spec.column_names
                con.register("_payload", payload)
                try:
                    con.execute(
                        f"""INSERT INTO {spec.table} (source_record_id, {", ".join(cols)})
                            SELECT r.id, {", ".join("p." + c for c in cols)}
                            FROM _payload p JOIN source_record r
                              ON r.source_id = ? AND r.record_kind = ?
                             AND r.natural_key = p.natural_key
                             AND r.record_sha256 = p.record_sha256
                            WHERE r.id > ?""",
                        [source_id, kind, next_id],
                    )
                finally:
                    con.unregister("_payload")

            # Missing records: the latest version of every key of these kinds that this
            # parse did not produce.
            kind_list = ", ".join(f"'{k}'" for k in kinds)
            missing_rows = self.rows(
                f"""SELECT r.id, r.record_kind, r.missing_count FROM (
                      SELECT *, row_number() OVER (
                        PARTITION BY record_kind, natural_key
                        ORDER BY last_seen_at DESC, id DESC) AS version_rank
                      FROM source_record
                      WHERE source_id = ? AND record_kind IN ({kind_list})) r
                    WHERE r.version_rank = 1 AND r.removed_at IS NULL
                      AND NOT EXISTS (SELECT 1 FROM _incoming i
                                      WHERE i.record_kind = r.record_kind
                                        AND i.natural_key = r.natural_key)""",
                [source_id],
            )
        finally:
            con.unregister("_incoming")

        for _, kind, _ in missing_rows:
            stats[kind].missing += 1
        if new_fetch and missing_rows:
            for record_id, kind, count in missing_rows:
                if count + 1 >= 2:
                    stats[kind].removed += 1
                    con.execute(
                        "UPDATE source_record SET missing_count = ?, removed_at = ? WHERE id = ?",
                        [count + 1, fetch_time, record_id],
                    )
                else:
                    con.execute(
                        "UPDATE source_record SET missing_count = ? WHERE id = ?",
                        [count + 1, record_id],
                    )
        con.execute(
            "INSERT OR REPLACE INTO parse_input VALUES (?, ?, ?)",
            [source_id, input_hash, fetch_time],
        )
        return stats

    # verification

    def tables(self) -> list[str]:
        return [
            row[0]
            for row in self.rows(
                "SELECT table_name FROM duckdb_tables() WHERE database_name = current_database() "
                "ORDER BY table_name"
            )
        ]

    def content_hash(self) -> str:
        """SHA-256 over the contents of every staging table, in a stable order."""
        digest = hashlib.sha256()
        for table in self.tables():
            digest.update(f"\n#{table}\n".encode())
            for row in self.rows(f"SELECT * FROM {table} ORDER BY ALL"):
                digest.update(
                    json.dumps(row, ensure_ascii=False, default=str).encode("utf-8") + b"\n"
                )
        return digest.hexdigest()
