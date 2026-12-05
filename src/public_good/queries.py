"""Query layer over the published database, shared by REST and MCP (master plan, section 8).

Every function takes a `Database` and returns plain JSON-ready dicts. REST and MCP call
the same functions with the same arguments, so their answers match.

Provenance: every record carries `source_id`, `source_name`, `source_url`, `period` and
`fetched_at`; mentions and links also carry `basis` and `confidence`.

- `source_url` is the record's own public URL where the source publishes one (a news
  page, a project page); for tochno.st data files it is the dataset page (the files
  themselves are large archives); otherwise the URL we fetched.
- `fetched_at` is the newest fetch that still had the record (`source_record.last_snapshot_id`);
  for entities built from a whole source (territories, organizations) it is the newest
  successful fetch of that source.
- `period` is `{"start", "end"}` of what the record describes, or null when it describes
  no period (a territory, an organization).

Absence is "no record found", never "not active": see CAVEATS and NO_RECORD.
"""

from __future__ import annotations

import base64
import json
import queue
import re
import sqlite3
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

CAVEATS = [
    "Отсутствие записи не означает отсутствия деятельности: это значит только, что в "
    "источниках сервиса сведений не найдено.",
    "Заявка на грант не означает реализованный проект: набор «Если быть точным» "
    "публикует заявки и признак победы в конкурсе, но не отчёты о выполнении.",
]
NO_RECORD = "Запись не найдена. Это не означает, что деятельности нет."

DEFAULT_LIMIT = 50
MAX_LIMIT = 500
RELEASES_URL = "https://github.com/vorniches/public-good-api/releases"

KIND_ORDER = {"country": 0, "federal_district": 1, "region": 2, "municipality": 3,
              "settlement": 4}  # fmt: skip
DEFAULT_COMPARE_INDICATORS = (
    "population",
    "poverty_share",
    "income_median",
    "unemployment_rate",
    "share_older_than_working_age",
)
CONFIDENT = ("identifier", "curated", "unique_name")


class NotFound(LookupError):
    """No record with this id or name (absence of a record, not of activity)."""


class BadRequest(ValueError):
    """A parameter the query cannot use (an unknown cursor, too many ids)."""


def fold(text: str | None) -> str | None:
    """Case- and «ё»-insensitive form for name matching."""
    if text is None:
        return None
    return " ".join(text.casefold().replace("ё", "е").split())


# Database ------------------------------------------------------------------------------


class Database:
    """Read-only access to one published SQLite file, with a small connection pool."""

    def __init__(self, path: Path | str, manifest: dict | None = None) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(self.path)
        if manifest is None:
            candidate = self.path.parent / "manifest.json"
            if candidate.exists():
                manifest = json.loads(candidate.read_text(encoding="utf-8"))
        self.manifest = manifest
        self._pool: queue.SimpleQueue[sqlite3.Connection] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._closed = False
        with self.connect() as con:
            self.schema_version = con.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()[0]
            self.sources = _source_info(con)
        stat = self.path.stat()
        self.fingerprint = (manifest or {}).get(
            "content_sha256"
        ) or f"{stat.st_size}-{stat.st_mtime_ns}"
        self.version = (manifest or {}).get("dataset_version")

    def _open(self) -> sqlite3.Connection:
        con = sqlite3.connect(
            f"file:{self.path}?mode=ro&immutable=1", uri=True, check_same_thread=False
        )
        con.row_factory = sqlite3.Row
        con.create_function("pg_fold", 1, fold, deterministic=True)
        return con

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        try:
            con = self._pool.get_nowait()
        except queue.Empty:
            con = self._open()
        try:
            yield con
        finally:
            with self._lock:
                if self._closed:
                    con.close()
                else:
                    self._pool.put(con)

    def close(self) -> None:
        with self._lock:
            self._closed = True
        while True:
            try:
                self._pool.get_nowait().close()
            except queue.Empty:
                break


def _source_info(con: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    fetched = dict(
        con.execute(
            """SELECT source_id, max(fetched_at) FROM snapshot
               WHERE error IS NULL AND content_sha256 IS NOT NULL GROUP BY source_id"""
        ).fetchall()
    )
    return {
        r["id"]: {
            "id": r["id"],
            "name": r["name"],
            "base_url": r["base_url"],
            "license": r["license"],
            "fetched_at": fetched.get(r["id"]),
        }
        for r in con.execute("SELECT id, name, base_url, license FROM source ORDER BY id")
    }


# Provenance ----------------------------------------------------------------------------

# Programs named only in source texts (campaigns, fund projects without a page of their
# own) come from the reviewed crosswalk file in the repository.
CURATED_PROGRAMS = {
    "source_id": "curated",
    "source_name": "Справочник программ проекта (проверенный файл в репозитории)",
    "source_url": "https://github.com/vorniches/public-good-api/blob/main/curated/"
    "program_crosswalk.csv",
    "period": None,
    "fetched_at": None,
}

# Columns that every query joining a source record selects, with the aliases used below.
PROV_COLUMNS = """
    sr.source_id AS p_source_id, so.name AS p_source_name, so.base_url AS p_base_url,
    sn.url AS p_snapshot_url, sn.fetched_at AS p_fetched_at"""
PROV_JOINS = """
    LEFT JOIN source_record sr ON sr.id = {record}
    LEFT JOIN snapshot sn ON sn.id = sr.last_snapshot_id
    LEFT JOIN source so ON so.id = sr.source_id"""


def _joins(record: str) -> str:
    return PROV_JOINS.format(record=record)


def _period(start: str | None, end: str | None = None) -> dict[str, str] | None:
    if start is None and end is None:
        return None
    return {"start": start or end, "end": end or start}


def _prov(row: sqlite3.Row, own_url: str | None = None, period: dict | None = None) -> dict:
    source_id = row["p_source_id"]
    if own_url:
        url = own_url
    elif source_id and source_id.startswith("tochno_"):
        url = row["p_base_url"]
    else:
        url = row["p_snapshot_url"]
    return {
        "source_id": source_id,
        "source_name": row["p_source_name"],
        "source_url": url,
        "period": period,
        "fetched_at": row["p_fetched_at"],
    }


def _source_prov(db: Database, source_id: str | None, period: dict | None = None) -> dict:
    """Provenance of an entity built from a whole source (territory, organization)."""
    info = db.sources.get(source_id or "", {})
    return {
        "source_id": source_id,
        "source_name": info.get("name"),
        "source_url": info.get("base_url"),
        "period": period,
        "fetched_at": info.get("fetched_at"),
    }


# Pagination ----------------------------------------------------------------------------


def _limit(limit: int | None) -> int:
    if limit is None:
        return DEFAULT_LIMIT
    return max(1, min(int(limit), MAX_LIMIT))


def encode_cursor(db: Database, offset: int) -> str:
    raw = json.dumps({"d": db.fingerprint[:16], "o": offset}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(db: Database, cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        offset = int(data["o"])
        same = data["d"] == db.fingerprint[:16]
    except (ValueError, KeyError, TypeError) as exc:
        raise BadRequest("cursor не распознан; начните запрос без cursor") from exc
    if not same:
        raise BadRequest("cursor относится к другой версии данных; начните запрос без cursor")
    return max(0, offset)


def _page(
    db: Database,
    con: sqlite3.Connection,
    sql: str,
    params: Sequence[Any],
    limit: int | None,
    cursor: str | None,
    to_item: Callable[[sqlite3.Row], dict],
    **extra: Any,
) -> dict:
    n = _limit(limit)
    offset = decode_cursor(db, cursor)
    rows = con.execute(f"{sql} LIMIT ? OFFSET ?", [*params, n + 1, offset]).fetchall()
    total = con.execute(f"SELECT count(*) FROM ({sql})", list(params)).fetchone()[0]
    items = [to_item(r) for r in rows[:n]]
    out = {
        "total": total,
        "items": items,
        "next_cursor": encode_cursor(db, offset + n) if len(rows) > n else None,
        **extra,
        "caveats": CAVEATS,
    }
    if total == 0:
        out["note"] = NO_RECORD
    return out


# Lookups -------------------------------------------------------------------------------


def fts_query(text: str) -> str | None:
    """FTS5 query from free text: every word as a quoted prefix, all required."""
    words = re.findall(r"\w+", text or "")
    if not words:
        return None
    return " ".join(f'"{w}"*' for w in words)


def _territory_row(con: sqlite3.Connection, ref: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM territory WHERE id = ?", (ref,)).fetchone()
    if row is not None:
        return row
    key = fold(ref)
    rows = con.execute(
        """SELECT DISTINCT t.* FROM territory t
           WHERE pg_fold(t.name) = ? OR t.id IN
             (SELECT territory_id FROM territory_alias WHERE pg_fold(alias) = ?)
           ORDER BY t.id""",
        (key, key),
    ).fetchall()
    if not rows:
        rows = con.execute(
            """SELECT * FROM territory WHERE kind IN ('region', 'federal_district', 'country')
               AND pg_fold(name) LIKE ? ORDER BY id""",
            (f"%{key}%",),
        ).fetchall()
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise NotFound(f"Территория «{ref}» не найдена. {NO_RECORD}")
    rows = sorted(rows, key=lambda r: KIND_ORDER[r["kind"]])
    if KIND_ORDER[rows[0]["kind"]] < KIND_ORDER[rows[1]["kind"]]:
        return rows[0]
    options = ", ".join(f"{r['id']} ({r['name']})" for r in rows[:10])
    raise BadRequest(f"Название «{ref}» подходит к нескольким территориям: {options}")


def resolve_territory(db: Database, ref: str) -> str:
    with db.connect() as con:
        return _territory_row(con, ref)["id"]


def _program_row(con: sqlite3.Connection, ref: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM program WHERE id = ?", (ref,)).fetchone()
    if row is not None:
        return row
    key = fold(ref)
    rows = con.execute(
        """SELECT DISTINCT p.* FROM program p
           WHERE pg_fold(p.name) = ? OR p.id IN
             (SELECT program_id FROM program_alias WHERE pg_fold(alias) = ?)
           ORDER BY p.id""",
        (key, key),
    ).fetchall()
    if not rows and (match := fts_query(ref)):
        rows = con.execute(
            """SELECT p.* FROM program_fts f JOIN program p ON p.id = f.id
               WHERE program_fts MATCH ? ORDER BY rank LIMIT 5""",
            (match,),
        ).fetchall()
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise NotFound(f"Программа «{ref}» не найдена. {NO_RECORD}")
    options = ", ".join(f"{r['id']} ({r['name']})" for r in rows)
    raise BadRequest(f"Название «{ref}» подходит к нескольким программам: {options}")


def resolve_program(db: Database, ref: str) -> str:
    with db.connect() as con:
        return _program_row(con, ref)["id"]


def _descendants_cte(name: str = "sub") -> str:
    return f"""WITH RECURSIVE {name}(id) AS (
        SELECT ?
        UNION SELECT t.id FROM territory t JOIN {name} ON t.parent_id = {name}.id)"""


def _region_of(con: sqlite3.Connection, territory_id: str) -> sqlite3.Row | None:
    """The region a territory belongs to (itself for a region), or None above region level."""
    current = con.execute("SELECT * FROM territory WHERE id = ?", (territory_id,)).fetchone()
    while current is not None and current["kind"] in ("municipality", "settlement"):
        current = con.execute(
            "SELECT * FROM territory WHERE id = ?", (current["parent_id"],)
        ).fetchone()
    return current if current is not None and current["kind"] == "region" else None


# Items ---------------------------------------------------------------------------------


def _territory_item(db: Database, r: sqlite3.Row) -> dict:
    return {
        "id": r["id"],
        "kind": r["kind"],
        "name": r["name"],
        "oktmo": r["oktmo"],
        "okato": r["okato"],
        "iso_3166_2": r["iso_3166_2"],
        "parent_id": r["parent_id"],
        "lat": r["lat"],
        "lon": r["lon"],
        **_source_prov(db, r["origin_source_id"]),
    }


def _program_item(db: Database, con: sqlite3.Connection, r: sqlite3.Row) -> dict:
    """A program; programs from the curated crosswalk without a source record of their own
    take the provenance of their first source name."""
    prov_row = None
    if r["source_record_id"] is not None:
        prov_row = con.execute(
            f"SELECT {PROV_COLUMNS} FROM (SELECT 1) {_joins('?')}", (r["source_record_id"],)
        ).fetchone()
    if prov_row is not None:
        prov = _prov(prov_row, own_url=r["url"])
    else:
        alias = con.execute(
            "SELECT source_id, url FROM program_alias WHERE program_id = ? "
            "ORDER BY source_id, alias LIMIT 1",
            (r["id"],),
        ).fetchone()
        prov = _source_prov(db, alias["source_id"]) if alias else dict(CURATED_PROGRAMS)
        if r["url"]:
            prov["source_url"] = r["url"]
    return {
        "id": r["id"],
        "name": r["name"],
        "kind": r["kind"],
        "url": r["url"],
        "description_short": r["description_short"],
        "owner_organization_id": r["owner_organization_id"],
        **prov,
    }


DOC_COLUMNS = f"""d.id, d.url, d.title, d.published_at, d.doc_kind, d.pdf_url, d.source_tag,
    d.period_start, d.period_end, {PROV_COLUMNS}"""


def _document_item(r: sqlite3.Row) -> dict:
    period = _period(r["period_start"], r["period_end"]) or _period(r["published_at"])
    return {
        "id": r["id"],
        "title": r["title"],
        "url": r["url"],
        "published_at": r["published_at"],
        "doc_kind": r["doc_kind"],
        "pdf_url": r["pdf_url"],
        "source_tag": r["source_tag"],
        **_prov(r, own_url=r["url"], period=period),
    }


def _claim_item(r: sqlite3.Row) -> dict:
    return {
        "program_id": r["program_id"],
        "program_name": r["program_name"],
        "territory_id": r["territory_id"],
        "territory_name": r["territory_name"],
        "status": r["status"],
        "evidence_kind": r["evidence_kind"],
        **_prov(r, period=_period(r["period_start"], r["period_end"])),
    }


CLAIM_SQL = f"""
SELECT c.*, p.name AS program_name, t.name AS territory_name, {PROV_COLUMNS}
FROM presence_claim c
JOIN program p ON p.id = c.program_id
JOIN territory t ON t.id = c.territory_id
{_joins("c.source_record_id")}"""


def _grant_item(r: sqlite3.Row) -> dict:
    return {
        "req_num": r["req_num"],
        "contest": r["contest"],
        "year": r["year"],
        "organization": {
            "id": r["organization_id"],
            "inn": r["inn"],
            "name": r["org_name"],
        },
        "territory": {"id": r["territory_id"], "name": r["territory_name"]},
        "direction": r["direction"],
        "project_title": r["project_title"],
        "date_req": r["date_req"],
        "implem_start": r["implem_start"],
        "implem_end": r["implem_end"],
        "money_req_grant": r["money_req_grant"],
        "cofunding": r["cofunding"],
        "total_money": r["total_money"],
        "winner": bool(r["winner"]),
        "pj_geo_raw": r["pj_geo_raw"],
        "link": r["link"],
        **_prov(r, period=_period(r["implem_start"], r["implem_end"]) or _period(r["date_req"])),
    }


GRANT_SQL = f"""
SELECT g.*, o.inn, o.name_canonical AS org_name, t.name AS territory_name, {PROV_COLUMNS}
FROM grant_application g
LEFT JOIN organization o ON o.id = g.organization_id
LEFT JOIN territory t ON t.id = g.territory_id
{_joins("g.source_record_id")}"""


def _observation_item(r: sqlite3.Row) -> dict:
    own_url = r["doc_url"] if r["subject_type"] == "document" else None
    return {
        "indicator_id": r["indicator_id"],
        "indicator_name": r["indicator_name"],
        "unit": r["unit"],
        "subject_type": r["subject_type"],
        "subject_id": r["subject_id"],
        "breakdown": r["breakdown"],
        "value": r["value"],
        "value_text": r["value_text"],
        "method": r["method"],
        "snippet": r["snippet"],
        **_prov(r, own_url=own_url, period=_period(r["period_start"], r["period_end"])),
    }


OBS_SQL = f"""
SELECT o.*, i.name AS indicator_name, i.unit, d.url AS doc_url, {PROV_COLUMNS}
FROM observation o
JOIN indicator i ON i.id = o.indicator_id
LEFT JOIN document d ON o.subject_type = 'document' AND d.id = o.subject_id
{_joins("o.source_record_id")}"""


def _mention_item(r: sqlite3.Row) -> dict:
    """A mention is a link from a document to an entity: method and confidence as basis."""
    return {
        "document_id": r["document_id"],
        "entity_type": r["entity_type"],
        "entity_id": r["entity_id"],
        "entity_name": r["entity_name"] if "entity_name" in r.keys() else None,  # noqa: SIM118
        "basis": r["method"],
        "confidence": r["confidence"],
        "snippet": r["snippet"],
    }


def _confidence_filter(include_candidates: bool, alias: str = "m") -> str:
    if include_candidates:
        return "1"
    return f"{alias}.confidence IN ({', '.join(repr(c) for c in CONFIDENT)})"


def _link_items(db: Database, con: sqlite3.Connection, where: str, params: Sequence) -> list:
    rows = con.execute(
        f"SELECT * FROM link WHERE {where} ORDER BY link_type, entity_a_id, entity_b_id", params
    ).fetchall()
    items = []
    for r in rows:
        prov = _link_prov(db, con, r["entity_a_type"], r["entity_a_id"])
        items.append(
            {
                "entity_a_type": r["entity_a_type"],
                "entity_a_id": r["entity_a_id"],
                "entity_b_type": r["entity_b_type"],
                "entity_b_id": r["entity_b_id"],
                "link_type": r["link_type"],
                "basis": r["basis"],
                "confidence": r["confidence"],
                "evidence": r["evidence"],
                **prov,
            }
        )
    return items


def _link_prov(db: Database, con: sqlite3.Connection, kind: str, entity_id: str) -> dict:
    if kind == "document":
        row = con.execute(
            f"SELECT d.url, d.published_at, {PROV_COLUMNS} FROM document d "
            f"{_joins('d.source_record_id')} WHERE d.id = ?",
            (entity_id,),
        ).fetchone()
        if row:
            return _prov(row, own_url=row["url"], period=_period(row["published_at"]))
    if kind == "grant_application":
        row = con.execute(
            f"SELECT g.date_req, {PROV_COLUMNS} FROM grant_application g "
            f"{_joins('g.source_record_id')} WHERE g.req_num = ?",
            (entity_id,),
        ).fetchone()
        if row:
            return _prov(row, period=_period(row["date_req"]))
    return _source_prov(db, None)


# Territories ---------------------------------------------------------------------------


def list_territories(
    db: Database,
    kind: str | None = None,
    q: str | None = None,
    parent: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict:
    where, params = ["1"], []
    if kind:
        where.append("t.kind = ?")
        params.append(kind)
    if parent:
        where.append("t.parent_id = ?")
        params.append(parent)
    if q:
        key = f"%{fold(q)}%"
        where.append(
            "(pg_fold(t.name) LIKE ? OR t.id IN "
            "(SELECT territory_id FROM territory_alias WHERE pg_fold(alias) LIKE ?))"
        )
        params += [key, key]
    order = " ".join(f"WHEN '{k}' THEN {v}" for k, v in KIND_ORDER.items())
    sql = f"""SELECT t.* FROM territory t WHERE {" AND ".join(where)}
              ORDER BY CASE t.kind {order} END, t.name, t.id"""
    with db.connect() as con:
        return _page(db, con, sql, params, limit, cursor, lambda r: _territory_item(db, r))


def _latest_indicators(
    con: sqlite3.Connection, territory_id: str, indicators: Sequence[str] | None = None,
    year: int | None = None,
) -> list[dict]:  # fmt: skip
    where = ["o.subject_type = 'territory'", "o.subject_id = ?"]
    params: list[Any] = [territory_id]
    if indicators:
        where.append(f"o.indicator_id IN ({', '.join('?' * len(indicators))})")
        params += list(indicators)
    if year is not None:
        where.append("o.period_start = ?")
        params.append(f"{year}-01-01")
    rows = con.execute(
        f"""{OBS_SQL} WHERE {" AND ".join(where)}
            AND o.period_start = (SELECT max(period_start) FROM observation x
                                  WHERE x.indicator_id = o.indicator_id
                                    AND x.subject_type = o.subject_type
                                    AND x.subject_id = o.subject_id
                                    AND x.breakdown = o.breakdown
                                    {"AND x.period_start = ?" if year is not None else ""})
            ORDER BY o.indicator_id, o.breakdown""",
        params + ([f"{year}-01-01"] if year is not None else []),
    ).fetchall()
    return [_observation_item(r) for r in rows]


def _grant_summary(con: sqlite3.Connection, territory_id: str) -> dict:
    sub = _descendants_cte()
    total = con.execute(
        f"""{sub} SELECT count(*), count(DISTINCT organization_id), sum(money_req_grant),
                   min(year), max(year)
            FROM grant_application WHERE winner = 1 AND territory_id IN (SELECT id FROM sub)""",
        (territory_id,),
    ).fetchone()
    by_year = con.execute(
        f"""{sub} SELECT year, count(*), count(DISTINCT organization_id), sum(money_req_grant)
            FROM grant_application WHERE winner = 1 AND territory_id IN (SELECT id FROM sub)
            GROUP BY year ORDER BY year""",
        (territory_id,),
    ).fetchall()
    return {
        "winning_applications": total[0],
        "organizations": total[1],
        "money_req_grant_sum": total[2],
        "years": _period(str(total[3]) if total[3] else None, str(total[4]) if total[4] else None),
        "by_year": [
            {"year": y, "winning_applications": n, "organizations": o, "money_req_grant_sum": m}
            for y, n, o, m in by_year
        ],
        "basis": "Территория заявки — регион организации-заявителя (ОКТМО в наборе pres_grants).",
    }


def _territory_documents(
    con: sqlite3.Connection, territory_id: str, include_candidates: bool, limit: int
) -> dict:
    sub = _descendants_cte()
    cond = _confidence_filter(include_candidates)
    base = f"""{sub}
        SELECT DISTINCT m.document_id
        FROM mention m
        WHERE m.entity_type = 'territory' AND m.entity_id IN (SELECT id FROM sub) AND {cond}
"""
    total = con.execute(f"SELECT count(*) FROM ({base})", (territory_id,)).fetchone()[0]
    rows = con.execute(
        f"""SELECT {DOC_COLUMNS} FROM ({base}) x JOIN document d ON d.id = x.document_id
            {_joins("d.source_record_id")}
            ORDER BY d.published_at DESC NULLS LAST, d.id LIMIT ?""",
        (territory_id, limit),
    ).fetchall()
    items = []
    for r in rows:
        item = _document_item(r)
        item["mentions"] = [
            _mention_item(m)
            for m in con.execute(
                f"""{sub} SELECT m.*, t.name AS entity_name FROM mention m
                    JOIN territory t ON t.id = m.entity_id
                    WHERE m.document_id = ? AND m.entity_type = 'territory'
                      AND m.entity_id IN (SELECT id FROM sub) AND {cond}
                    ORDER BY m.entity_id""",
                (territory_id, r["id"]),
            )
        ]
        items.append(item)
    return {"total": total, "items": items}


def get_territory(
    db: Database, territory: str, include_candidates: bool = False, documents_limit: int = 20
) -> dict:
    """Territory profile: programs by source, documents, grant summary, indicators."""
    with db.connect() as con:
        t = _territory_row(con, territory)
        tid = t["id"]
        parent = con.execute(
            "SELECT id, kind, name FROM territory WHERE id = ?", (t["parent_id"],)
        ).fetchone()
        children = con.execute(
            "SELECT kind, count(*) FROM territory WHERE parent_id = ? GROUP BY kind", (tid,)
        ).fetchall()
        region = _region_of(con, tid)
        notes = []
        if t["kind"] in ("region",):
            claims = con.execute(
                f"{CLAIM_SQL} WHERE c.territory_id = ? ORDER BY c.status DESC, p.name", (tid,)
            ).fetchall()
        elif region is not None:
            claims = con.execute(
                f"{CLAIM_SQL} WHERE c.territory_id = ? ORDER BY c.status DESC, p.name",
                (region["id"],),
            ).fetchall()
            notes.append(
                f"Навигатор X5 публикует присутствие программ только по регионам; "
                f"показаны записи для региона «{region['name']}»."
            )
        else:
            claims = []
            notes.append(
                "Навигатор X5 публикует присутствие программ по регионам: "
                "запросите профиль региона."
            )
        claim_items = [_claim_item(r) for r in claims]
        indicators = _latest_indicators(con, tid)
        if not indicators:
            notes.append(f"Показатели: {NO_RECORD}")
        out = {
            "territory": _territory_item(db, t),
            "parent": dict(parent) if parent else None,
            "children": {k: n for k, n in children},
            "programs": {
                "present": [c for c in claim_items if c["status"] == "present"],
                "absent": [c for c in claim_items if c["status"] == "absent"],
                "basis": "Плашки регионов на страницах проектов Навигатора X5 (зелёная — "
                "проект есть в регионе, серая — нет), 2025 год.",
            },
            "documents": _territory_documents(con, tid, include_candidates, documents_limit),
            "grants": None
            if t["kind"] in ("municipality", "settlement")
            else _grant_summary(con, tid),
            "indicators": indicators,
            "notes": notes,
            "caveats": CAVEATS,
        }
        if out["grants"] is None:
            notes.append(
                "Гранты привязаны к региону организации-заявителя, а не к городу или району: "
                "смотрите профиль региона."
            )
        return out


# Programs ------------------------------------------------------------------------------


def list_programs(
    db: Database,
    kind: str | None = None,
    q: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict:
    where, params = ["1"], []
    if kind:
        where.append("p.kind = ?")
        params.append(kind)
    if q:
        key = f"%{fold(q)}%"
        where.append(
            "(pg_fold(p.name) LIKE ? OR p.id IN "
            "(SELECT program_id FROM program_alias WHERE pg_fold(alias) LIKE ?))"
        )
        params += [key, key]
    sql = f"SELECT p.* FROM program p WHERE {' AND '.join(where)} ORDER BY p.name, p.id"
    with db.connect() as con:
        return _page(db, con, sql, params, limit, cursor, lambda r: _program_item(db, con, r))


def get_program_coverage(
    db: Database, program: str, include_candidates: bool = False, documents_limit: int = 50
) -> dict:
    """Where a program runs and what was published about it, by source.

    Presence comes only from the Navigator chips. Documents are press releases, fund news
    and project pages that mention the program. A region where the chips say "absent" but
    a document mentions both the program and the region is listed as a disagreement; the
    service does not pick a winner.
    """
    with db.connect() as con:
        p = _program_row(con, program)
        pid = p["id"]
        aliases = [
            {
                "alias": r["alias"],
                "source_id": r["source_id"],
                "source_name": db.sources.get(r["source_id"], {}).get("name"),
                "source_ref": r["source_ref"],
                "url": r["url"],
            }
            for r in con.execute(
                "SELECT * FROM program_alias WHERE program_id = ? ORDER BY source_id, alias",
                (pid,),
            )
        ]
        relations = {
            "parents": [
                dict(r)
                for r in con.execute(
                    """SELECT r.parent_id AS id, p.name, r.relation, r.basis
                       FROM program_relation r JOIN program p ON p.id = r.parent_id
                       WHERE r.child_id = ? ORDER BY r.parent_id""",
                    (pid,),
                )
            ],
            "children": [
                dict(r)
                for r in con.execute(
                    """SELECT r.child_id AS id, p.name, r.relation, r.basis
                       FROM program_relation r JOIN program p ON p.id = r.child_id
                       WHERE r.parent_id = ? ORDER BY r.child_id""",
                    (pid,),
                )
            ],
        }
        claims = [
            _claim_item(r)
            for r in con.execute(
                f"{CLAIM_SQL} WHERE c.program_id = ? ORDER BY c.status DESC, t.name", (pid,)
            )
        ]
        cond = _confidence_filter(include_candidates)
        doc_base = f"""FROM mention m JOIN document d ON d.id = m.document_id
                       {_joins("d.source_record_id")}
                       WHERE m.entity_type = 'program' AND m.entity_id = ? AND {cond}"""
        total = con.execute(f"SELECT count(DISTINCT d.id) {doc_base}", (pid,)).fetchone()[0]
        by_source = {
            s: n
            for s, n in con.execute(
                f"SELECT sr.source_id, count(DISTINCT d.id) {doc_base} GROUP BY 1 ORDER BY 1",
                (pid,),
            )
        }
        doc_rows = con.execute(
            f"""SELECT {DOC_COLUMNS}, m.method, m.confidence, m.snippet {doc_base}
                GROUP BY d.id ORDER BY d.published_at DESC NULLS LAST, d.id LIMIT ?""",
            (pid, documents_limit),
        ).fetchall()
        documents = []
        for r in doc_rows:
            item = _document_item(r)
            item["mention"] = {"basis": r["method"], "confidence": r["confidence"],
                               "snippet": r["snippet"]}  # fmt: skip
            documents.append(item)

        figures = [
            _observation_item(r)
            for r in con.execute(
                f"""{OBS_SQL}
                    WHERE o.subject_type = 'document' AND o.subject_id IN
                      (SELECT document_id FROM mention m WHERE m.entity_type = 'program'
                       AND m.entity_id = ? AND {cond})
                    ORDER BY o.period_start DESC, o.subject_id, o.breakdown LIMIT 100""",
                (pid,),
            )
        ]
        disagreements = []
        for c in claims:
            if c["status"] != "absent":
                continue
            docs = con.execute(
                f"""{_descendants_cte()}
                    SELECT DISTINCT d.id, d.title, d.url, d.published_at
                    FROM mention mp JOIN mention mt ON mt.document_id = mp.document_id
                    JOIN document d ON d.id = mp.document_id
                    WHERE mp.entity_type = 'program' AND mp.entity_id = ?
                      AND {_confidence_filter(include_candidates, "mp")}
                      AND mt.entity_type = 'territory' AND mt.entity_id IN (SELECT id FROM sub)
                      AND {_confidence_filter(include_candidates, "mt")}
                    ORDER BY d.published_at DESC LIMIT 10""",
                (c["territory_id"], pid),
            ).fetchall()
            if docs:
                disagreements.append(
                    {
                        "territory_id": c["territory_id"],
                        "territory_name": c["territory_name"],
                        "claim": c,
                        "documents": [dict(d) for d in docs],
                        "note": "Навигатор X5 показывает программу в регионе как "
                        "отсутствующую, а эти документы упоминают и программу, и регион "
                        "(или его город). Сервис показывает обе версии и не выбирает.",
                    }
                )
        grants = _link_items(db, con, "entity_b_type = 'program' AND entity_b_id = ?", (pid,))
        return {
            "program": {**_program_item(db, con, p), "aliases": aliases, **relations},
            "presence": {
                "present": [c for c in claims if c["status"] == "present"],
                "absent": [c for c in claims if c["status"] == "absent"],
                "basis": "Плашки регионов на странице проекта в Навигаторе X5, 2025 год. Для "
                "программ не из Навигатора сведений о присутствии нет.",
            },
            "documents": {"total": total, "by_source": by_source, "items": documents},
            "reported_figures": figures,
            "disagreements": disagreements,
            "links": grants,
            "caveats": CAVEATS,
            **({"note": f"Присутствие по регионам: {NO_RECORD}"} if not claims else {}),
        }


# Organizations -------------------------------------------------------------------------


def _org_item(db: Database, r: sqlite3.Row) -> dict:
    item = {
        "id": r["id"],
        "inn": r["inn"],
        "ogrn": r["ogrn"],
        "ogrn_variants": r["ogrn_variants"],
        "name": r["name_canonical"],
        **_source_prov(db, "tochno_pres_grants"),
    }
    if "grants" in r.keys():  # noqa: SIM118 (sqlite3.Row: `in` checks values)
        item["winning_applications"] = r["grants"]
    return item


def list_organizations(
    db: Database,
    inn: str | None = None,
    q: str | None = None,
    topic: str | None = None,
    territory: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict:
    """Organizations with winning applications (the only organizations with an INN).

    `q` searches registered names; `topic` searches the titles and directions of their
    winning applications; `territory` keeps organizations with a winning application there.
    """
    with db.connect() as con:
        # Parameters in the order they appear in the SQL text: CTE, grants, WHERE.
        cte, params = "", []
        grant_where = ["g.winner = 1"]
        if territory:
            cte = _descendants_cte()
            params.append(_territory_row(con, territory)["id"])
            grant_where.append("g.territory_id IN (SELECT id FROM sub)")
        if topic:
            for word in re.findall(r"\w+", topic):
                grant_where.append(
                    "(pg_fold(g.project_title) LIKE ? OR pg_fold(g.direction) LIKE ?)"
                )
                params += [f"%{fold(word)}%", f"%{fold(word)}%"]
        where = ["1"]
        if inn:
            where.append("o.inn = ?")
            params.append(inn)
        if q:
            match = fts_query(q)
            if match is None:
                raise BadRequest("q: нужно хотя бы одно слово")
            where.append("o.id IN (SELECT id FROM organization_fts WHERE organization_fts MATCH ?)")
            params.append(match)
        join = "JOIN" if territory or topic else "LEFT JOIN"
        sql = f"""{cte}
            SELECT o.*, coalesce(g.n, 0) AS grants FROM organization o
            {join} (SELECT organization_id, count(*) AS n FROM grant_application g
                    WHERE {" AND ".join(grant_where)} GROUP BY organization_id) g
              ON g.organization_id = o.id
            WHERE {" AND ".join(where)} ORDER BY grants DESC, o.name_canonical, o.id"""
        return _page(db, con, sql, params, limit, cursor, lambda r: _org_item(db, r))


def _org_row(con: sqlite3.Connection, ref: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM organization WHERE id = ? OR inn = ?", (ref, ref)).fetchone()
    if row is None:
        raise NotFound(f"Организация «{ref}» не найдена. {NO_RECORD}")
    return row


def get_organization(
    db: Database, organization: str, include_candidates: bool = False, limit: int = 100
) -> dict:
    with db.connect() as con:
        o = _org_row(con, organization)
        oid = o["id"]
        names = [
            {"name": r["name"], "source_id": r["source_id"]}
            for r in con.execute(
                "SELECT name, source_id FROM organization_name WHERE organization_id = ? "
                "ORDER BY name",
                (oid,),
            )
        ]
        grants = [
            _grant_item(r)
            for r in con.execute(
                f"{GRANT_SQL} WHERE g.organization_id = ? AND g.winner = 1 "
                "ORDER BY g.date_req DESC, g.req_num LIMIT ?",
                (oid, limit),
            )
        ]
        cond = _confidence_filter(include_candidates)
        mentions = []
        for r in con.execute(
            f"""SELECT m.*, {DOC_COLUMNS} FROM mention m JOIN document d ON d.id = m.document_id
                {_joins("d.source_record_id")}
                WHERE m.entity_type = 'organization' AND m.entity_id = ? AND {cond}
                ORDER BY d.published_at DESC NULLS LAST, d.id LIMIT ?""",
            (oid, limit),
        ):
            mention = _mention_item(r)
            mention["document"] = _document_item(r)
            mentions.append(mention)
        candidates_hidden = 0
        if not include_candidates:
            candidates_hidden = con.execute(
                "SELECT count(*) FROM mention WHERE entity_type = 'organization' "
                "AND entity_id = ? AND confidence = 'candidate'",
                (oid,),
            ).fetchone()[0]
        req_nums = [g["req_num"] for g in grants]
        links = _link_items(
            db,
            con,
            f"entity_a_type = 'grant_application' AND entity_a_id IN "
            f"({', '.join('?' * len(req_nums)) or 'NULL'})",
            req_nums,
        )
        total_grants = con.execute(
            "SELECT count(*) FROM grant_application WHERE organization_id = ? AND winner = 1",
            (oid,),
        ).fetchone()[0]
        out = {
            "organization": _org_item(db, o),
            "names": names,
            "grants": {"total": total_grants, "items": grants},
            "mentions": mentions,
            "links": links,
            "caveats": CAVEATS,
        }
        if candidates_hidden:
            out["candidates_hidden"] = candidates_hidden
            out["note"] = (
                f"Скрыто упоминаний с уровнем candidate: {candidates_hidden} (название "
                "подходит к нескольким ИНН или подтверждено слабо). Покажите их параметром "
                "include_candidates."
            )
        return out


# Grants --------------------------------------------------------------------------------


def list_grants(
    db: Database,
    territory: str | None = None,
    inn: str | None = None,
    year: int | None = None,
    contest: str | None = None,
    q: str | None = None,
    direction: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict:
    """Winning applications of the Presidential Grants Fund (no losing applications)."""
    with db.connect() as con:
        cte, where, params = "", ["g.winner = 1"], []
        if territory:
            cte = _descendants_cte()
            params.append(_territory_row(con, territory)["id"])
            where.append("g.territory_id IN (SELECT id FROM sub)")
        if inn:
            where.append("o.inn = ?")
            params.append(inn)
        if year is not None:
            where.append("g.year = ?")
            params.append(int(year))
        if contest:
            where.append("pg_fold(g.contest) LIKE ?")
            params.append(f"%{fold(contest)}%")
        if direction:
            where.append("pg_fold(g.direction) LIKE ?")
            params.append(f"%{fold(direction)}%")
        if q:
            for word in re.findall(r"\w+", q):
                where.append(
                    "(pg_fold(g.project_title) LIKE ? OR pg_fold(o.name_canonical) LIKE ?)"
                )
                params += [f"%{fold(word)}%", f"%{fold(word)}%"]
        sql = f"""{cte} {GRANT_SQL} WHERE {" AND ".join(where)}
                  ORDER BY g.date_req DESC, g.req_num"""
        return _page(db, con, sql, params, limit, cursor, _grant_item)


# Documents -----------------------------------------------------------------------------


def list_documents(
    db: Database,
    program: str | None = None,
    territory: str | None = None,
    kind: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    q: str | None = None,
    include_candidates: bool = False,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict:
    with db.connect() as con:
        cte, where, params = "", ["1"], []
        cond = _confidence_filter(include_candidates)
        if territory:
            cte = _descendants_cte()
            params.append(_territory_row(con, territory)["id"])
        if program:
            where.append(
                f"d.id IN (SELECT document_id FROM mention m WHERE m.entity_type = 'program' "
                f"AND m.entity_id = ? AND {cond})"
            )
            params.append(_program_row(con, program)["id"])
        if territory:
            where.append(
                f"d.id IN (SELECT document_id FROM mention m WHERE m.entity_type = 'territory' "
                f"AND m.entity_id IN (SELECT id FROM sub) AND {cond})"
            )
        if kind:
            where.append("d.doc_kind = ?")
            params.append(kind)
        if date_from:
            where.append("d.published_at >= ?")
            params.append(date_from)
        if date_to:
            where.append("d.published_at <= ?")
            params.append(date_to)
        if q:
            match = fts_query(q)
            if match is None:
                raise BadRequest("q: нужно хотя бы одно слово")
            where.append("d.id IN (SELECT id FROM document_fts WHERE document_fts MATCH ?)")
            params.append(match)
        sql = f"""{cte} SELECT {DOC_COLUMNS} FROM document d {_joins("d.source_record_id")}
                  WHERE {" AND ".join(where)}
                  ORDER BY d.published_at DESC NULLS LAST, d.id"""
        return _page(db, con, sql, params, limit, cursor, _document_item)


def get_document(db: Database, document_id: str, include_candidates: bool = False) -> dict:
    with db.connect() as con:
        r = con.execute(
            f"SELECT {DOC_COLUMNS}, d.text FROM document d {_joins('d.source_record_id')} "
            "WHERE d.id = ?",
            (document_id,),
        ).fetchone()
        if r is None:
            raise NotFound(f"Документ «{document_id}» не найден. {NO_RECORD}")
        cond = _confidence_filter(include_candidates)
        mentions = [
            _mention_item(m)
            for m in con.execute(
                f"""SELECT m.*, coalesce(p.name, t.name, o.name_canonical) AS entity_name
                    FROM mention m
                    LEFT JOIN program p ON m.entity_type = 'program' AND p.id = m.entity_id
                    LEFT JOIN territory t ON m.entity_type = 'territory' AND t.id = m.entity_id
                    LEFT JOIN organization o
                      ON m.entity_type = 'organization' AND o.id = m.entity_id
                    WHERE m.document_id = ? AND {cond}
                    ORDER BY m.entity_type, m.entity_id""",
                (document_id,),
            )
        ]
        links = _link_items(
            db,
            con,
            "(entity_a_type = 'document' AND entity_a_id = ?) OR "
            "(entity_b_type = 'document' AND entity_b_id = ?)",
            (document_id, document_id),
        )
        figures = [
            _observation_item(o)
            for o in con.execute(
                f"{OBS_SQL} WHERE o.subject_type = 'document' AND o.subject_id = ? "
                "ORDER BY o.breakdown",
                (document_id,),
            )
        ]
        return {
            "document": {**_document_item(r), "text": r["text"]},
            "mentions": mentions,
            "links": links,
            "reported_figures": figures,
            "caveats": CAVEATS,
        }


# Indicators and observations -----------------------------------------------------------


def list_indicators(db: Database) -> dict:
    with db.connect() as con:
        rows = con.execute(
            """SELECT i.*, s.name AS source_name, s.base_url,
                      (SELECT count(*) FROM observation o WHERE o.indicator_id = i.id) AS n,
                      (SELECT min(period_start) FROM observation o
                       WHERE o.indicator_id = i.id) AS first,
                      (SELECT max(period_end) FROM observation o
                       WHERE o.indicator_id = i.id) AS last,
                      (SELECT group_concat(DISTINCT subject_type) FROM observation o
                       WHERE o.indicator_id = i.id) AS subjects
               FROM indicator i LEFT JOIN source s ON s.id = i.source_id
               ORDER BY i.source_id, i.id"""
        ).fetchall()
        items = [
            {
                "id": r["id"],
                "name": r["name"],
                "unit": r["unit"],
                "source_indicator_code": r["source_indicator_code"],
                "methodology_url": r["methodology_url"],
                "observations": r["n"],
                "subject_types": sorted((r["subjects"] or "").split(",")) if r["subjects"] else [],
                **_source_prov(db, r["source_id"], _period(r["first"], r["last"])),
            }
            for r in rows
        ]
        return {"total": len(items), "items": items, "next_cursor": None, "caveats": CAVEATS}


def list_observations(
    db: Database,
    indicator: str | None = None,
    territory: str | None = None,
    year: int | None = None,
    subject_type: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict:
    with db.connect() as con:
        where, params = ["1"], []
        if indicator:
            where.append("o.indicator_id = ?")
            params.append(indicator)
        if territory:
            where.append("o.subject_type = 'territory' AND o.subject_id = ?")
            params.append(_territory_row(con, territory)["id"])
        if subject_type:
            where.append("o.subject_type = ?")
            params.append(subject_type)
        if year is not None:
            where.append("o.period_start <= ? AND o.period_end >= ?")
            params += [f"{int(year)}-12-31", f"{int(year)}-01-01"]
        sql = f"""{OBS_SQL} WHERE {" AND ".join(where)}
                  ORDER BY o.indicator_id, o.subject_type, o.subject_id, o.period_start,
                           o.breakdown"""
        return _page(db, con, sql, params, limit, cursor, _observation_item)


# Comparison ----------------------------------------------------------------------------


def compare_territories(
    db: Database,
    territories: Sequence[str],
    indicators: Sequence[str] | None = None,
    year: int | None = None,
) -> dict:
    """Side by side: X5 presence, documents, winning grants and indicators per territory."""
    refs = [t.strip() for t in territories if t and t.strip()]
    if not refs:
        raise BadRequest("ids: нужна хотя бы одна территория")
    if len(refs) > 10:
        raise BadRequest("ids: не больше 10 территорий")
    wanted = [i.strip() for i in (indicators or DEFAULT_COMPARE_INDICATORS) if i.strip()]
    with db.connect() as con:
        known = {r[0] for r in con.execute("SELECT id FROM indicator")}
        unknown = [i for i in wanted if i not in known]
        if unknown:
            raise BadRequest(f"indicators: неизвестные показатели {unknown}; см. /v1/indicators")
        out = []
        for ref in refs:
            t = _territory_row(con, ref)
            tid = t["id"]
            region = _region_of(con, tid)
            claims_tid = region["id"] if region else tid
            claims = [
                _claim_item(r)
                for r in con.execute(
                    f"{CLAIM_SQL} WHERE c.territory_id = ? ORDER BY p.name", (claims_tid,)
                )
            ]
            docs = _territory_documents(con, tid, False, 5)
            out.append(
                {
                    "territory": _territory_item(db, t),
                    "programs": {
                        "present": [
                            {"id": c["program_id"], "name": c["program_name"]}
                            for c in claims
                            if c["status"] == "present"
                        ],
                        "absent": [
                            {"id": c["program_id"], "name": c["program_name"]}
                            for c in claims
                            if c["status"] == "absent"
                        ],
                        "claims": claims,
                    },
                    "documents": docs,
                    "grants": _grant_summary(con, claims_tid)
                    if t["kind"] not in ("municipality", "settlement")
                    else None,
                    "indicators": _latest_indicators(con, tid, wanted, year),
                }
            )
        return {
            "indicators": wanted,
            "year": year,
            "territories": out,
            "caveats": CAVEATS,
        }


# Search --------------------------------------------------------------------------------

ENTITY_TYPES = ("territory", "program", "organization", "document", "grant")


def search(
    db: Database, query: str, entity_types: Sequence[str] | None = None, limit: int = 10
) -> dict:
    """Full-text search (FTS5 for documents, programs and organizations; names for
    territories; titles for winning applications)."""
    types = list(entity_types or ENTITY_TYPES)
    bad = [t for t in types if t not in ENTITY_TYPES]
    if bad:
        raise BadRequest(f"entity_types: неизвестные типы {bad}; допустимы {list(ENTITY_TYPES)}")
    match = fts_query(query)
    if match is None:
        raise BadRequest("query: нужно хотя бы одно слово")
    n = max(1, min(int(limit), 100))
    words = [fold(w) for w in re.findall(r"\w+", query)]
    results: dict[str, list[dict]] = {}
    with db.connect() as con:
        if "territory" in types:
            cond = " AND ".join(
                "(pg_fold(t.name) LIKE ? OR t.id IN (SELECT territory_id FROM territory_alias "
                "WHERE pg_fold(alias) LIKE ?))"
                for _ in words
            )
            params = [p for w in words for p in (f"%{w}%", f"%{w}%")]
            order = " ".join(f"WHEN '{k}' THEN {v}" for k, v in KIND_ORDER.items())
            results["territory"] = [
                _territory_item(db, r)
                for r in con.execute(
                    f"SELECT t.* FROM territory t WHERE {cond} "
                    f"ORDER BY CASE t.kind {order} END, t.name LIMIT ?",
                    [*params, n],
                )
            ]
        if "program" in types:
            results["program"] = [
                _program_item(db, con, r)
                for r in con.execute(
                    """SELECT p.* FROM program_fts f JOIN program p ON p.id = f.id
                       WHERE program_fts MATCH ? ORDER BY rank LIMIT ?""",
                    (match, n),
                )
            ]
        if "organization" in types:
            results["organization"] = [
                _org_item(db, r)
                for r in con.execute(
                    """SELECT o.* FROM organization_fts f JOIN organization o ON o.id = f.id
                       WHERE organization_fts MATCH ? ORDER BY rank LIMIT ?""",
                    (match, n),
                )
            ]
        if "document" in types:
            items = []
            for r in con.execute(
                f"""SELECT {DOC_COLUMNS},
                           snippet(document_fts, 2, '[', ']', '…', 24) AS excerpt
                    FROM document_fts f JOIN document d ON d.id = f.id
                    {_joins("d.source_record_id")}
                    WHERE document_fts MATCH ? ORDER BY rank LIMIT ?""",
                (match, n),
            ):
                item = _document_item(r)
                item["excerpt"] = r["excerpt"]
                items.append(item)
            results["document"] = items
        if "grant" in types:
            cond = " AND ".join("pg_fold(g.project_title) LIKE ?" for _ in words)
            results["grant"] = [
                _grant_item(r)
                for r in con.execute(
                    f"{GRANT_SQL} WHERE g.winner = 1 AND {cond} "
                    "ORDER BY g.date_req DESC, g.req_num LIMIT ?",
                    [*[f"%{w}%" for w in words], n],
                )
            ]
    out: dict[str, Any] = {"query": query, "results": results, "caveats": CAVEATS}
    if not any(results.values()):
        out["note"] = NO_RECORD
    return out


# Sources and freshness -----------------------------------------------------------------


def sources_and_freshness(db: Database) -> dict:
    """Dataset version, per-source fetch state and staleness, links to the dump."""
    m = db.manifest or {}
    status = m.get("sources", {})
    sources = []
    for sid, info in db.sources.items():
        st = status.get(sid, {})
        sources.append(
            {
                "id": sid,
                "name": info["name"],
                "url": info["base_url"],
                "license": info["license"],
                "last_fetch_at": st.get("last_fetch_at", info["fetched_at"]),
                "last_success_at": st.get("last_success_at", info["fetched_at"]),
                "stale": st.get("stale"),
            }
        )
    tag = f"data-{db.version}" if db.version else None
    downloads = {
        "latest": f"{RELEASES_URL}/latest/download/public-good.sqlite.gz",
        "latest_parquet": f"{RELEASES_URL}/latest/download/parquet.zip",
        "latest_manifest": f"{RELEASES_URL}/latest/download/manifest.json",
        "release": f"{RELEASES_URL}/tag/{tag}" if tag else None,
    }
    return {
        "dataset_version": db.version,
        "schema_version": db.schema_version,
        "built_at": m.get("built_at"),
        "content_sha256": m.get("content_sha256"),
        "sources": sources,
        "row_counts": m.get("row_counts"),
        "downloads": downloads,
        "caveats": CAVEATS,
    }
