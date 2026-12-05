"""`parse` command: snapshots -> staging, then the reference spine and derived tables."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .parsers import BlobNotLocal, ParseContext, ParseResult, fund, tochno, x5_navigator, x5_press
from .staging import Staging, UpsertStats
from .territories import ALIAS_FILE, Resolver, UnresolvedNames, build_spine, load_alias_file

Parser = Callable[[ParseContext], ParseResult]

TARGETS: dict[str, list[Parser]] = {
    "tochno": list(tochno.PARSERS.values()),
    "x5-navigator": [x5_navigator.parse],
    "x5-press": [x5_press.parse],
    "fund": [fund.parse],
}
# tochno first: the other sources resolve their region names against its spine.
ORDER = ("tochno", "x5-navigator", "x5-press", "fund")

# Every region-level name each source uses; all of them must resolve.
NAME_QUERIES = {
    "tochno_regions_collection": "SELECT DISTINCT object_name FROM current_rc_object",
    "tochno_settlements": "SELECT DISTINCT region FROM current_settlement",
    "tochno_mun_demography": "SELECT DISTINCT region FROM current_mun_demography",
    "tochno_pres_grants": "SELECT DISTINCT region FROM current_grant_application",
    "x5_navigator": "SELECT DISTINCT label FROM current_x5_chip WHERE NOT is_legend",
}

# Staging views in the shape of the master plan tables (section 4), for checks and for
# the build in session 3.
VIEWS = """
CREATE OR REPLACE VIEW program AS
SELECT 'x5-' || lower(slug) AS id, name, 'x5_project' AS kind, url,
       description AS description_short, source_record_id
FROM current_x5_project
UNION ALL
SELECT 'x5-shelf-' || natural_key, name, 'x5_shelf_item', url, NULL, source_record_id
FROM current_x5_shelf_item
UNION ALL
SELECT 'fund-' || slug, name, 'fund_direction', url, description, source_record_id
FROM current_fund_direction
UNION ALL
SELECT 'fund-' || direction_slug || '-' || natural_key, name, 'fund_project', NULL,
       description, source_record_id
FROM current_fund_project;

CREATE OR REPLACE VIEW presence_claim AS
SELECT 'x5-' || lower(c.project_slug) AS program_id, a.territory_id,
       CASE c.style WHEN 'green' THEN 'present' ELSE 'absent' END AS status,
       '2025-01-01' AS period_start, '2025-12-31' AS period_end,
       'chip' AS evidence_kind, c.source_record_id, c.label AS territory_name
FROM current_x5_chip c
JOIN territory_alias a ON a.source_id = 'x5_navigator' AND a.alias = c.label
WHERE NOT c.is_legend;

CREATE OR REPLACE VIEW grant_application AS
SELECT g.req_num, g.contest, g.year, 'inn-' || g.inn AS organization_id,
       a.territory_id, g.direction, g.project_title, g.date_req, g.implem_start,
       g.implem_end, g.money_req_grant, g.cofunding, g.total_money, g.winner,
       g.pj_geo AS pj_geo_raw, g.link, g.inn, g.ogrn, g.region, g.oktmo, g.source_record_id
FROM current_grant_application g
JOIN territory_alias a ON a.source_id = 'tochno_pres_grants' AND a.alias = g.region;

CREATE OR REPLACE VIEW observation AS
SELECT i.id AS indicator_id, 'territory' AS subject_type, a.territory_id AS subject_id,
       o.subsection AS breakdown, o.year || '-01-01' AS period_start,
       o.year || '-12-31' AS period_end, o.value, NULL AS value_text, o.source_record_id,
       o.object_name, o.year
FROM current_rc_observation o
JOIN indicator i ON i.source_indicator_code = o.indicator_code
JOIN territory_alias a ON a.source_id = 'tochno_regions_collection' AND a.alias = o.object_name;

CREATE OR REPLACE VIEW document AS
SELECT 'x5-press-' || item_id AS id, source_record_id, url, title, published_at,
       'press_release' AS doc_kind, pdf_url, program_tag AS source_tag, content_text AS text
FROM current_press_item
UNION ALL
SELECT 'fund-news-' || n.slug, n.source_record_id, n.url, n.title, n.published_at,
       c.doc_kind, NULL, NULL, n.text
FROM current_fund_news n JOIN fund_news_class c USING (slug)
UNION ALL
SELECT 'x5-page-' || lower(slug), source_record_id, url, name, NULL, 'project_page', NULL,
       NULL, concat_ws(chr(10) || chr(10), description, value_text, how_text, results_text)
FROM current_x5_project;
"""


@dataclass
class TargetReport:
    target: str
    stats: dict[str, dict[str, UpsertStats]] = field(default_factory=dict)
    info: dict[str, dict[str, object]] = field(default_factory=dict)


class SpineMissing(Exception):
    pass


def _dicts(staging: Staging, sql: str) -> list[dict[str, object]]:
    cur = staging.con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def rebuild_spine(staging: Staging) -> None:
    """Territories from the current tochno.st records (master plan, phase 1)."""
    rc_objects = _dicts(staging, "SELECT * FROM current_rc_object")
    if not rc_objects:
        raise SpineMissing("no regions_collection records; run `parse tochno` first")
    grant_regions = [
        tuple(row)
        for row in staging.rows(
            "SELECT DISTINCT region, oktmo, okato FROM current_grant_application"
        )
    ]
    settlements = _dicts(staging, "SELECT * FROM current_settlement")
    municipalities = _dicts(
        staging,
        """SELECT oktmo, arg_max(municipality, year) AS municipality,
                  arg_max(region, year) AS region
           FROM current_mun_demography GROUP BY oktmo""",
    )
    territories, _ = build_spine(
        rc_objects, grant_regions, settlements, municipalities, load_alias_file()
    )
    staging.replace_rows("territory", territories)


def rebuild_aliases(staging: Staging) -> None:
    """territory_alias: every spelling of every source, resolved; unresolved names fail."""
    territories = _dicts(staging, "SELECT id, kind, name FROM territory")
    if not territories:
        raise SpineMissing("the territory table is empty; run `parse tochno` first")
    resolver = Resolver(territories, load_alias_file())
    names = {
        source_id: {row[0] for row in staging.rows(sql) if row[0] is not None}
        for source_id, sql in NAME_QUERIES.items()
    }
    rows = resolver.resolve_all({k: v for k, v in names.items() if v})
    staging.replace_rows("territory_alias", rows)

    # Grants carry an OKTMO next to the region name: they must agree.
    mismatched = staging.rows(
        """SELECT DISTINCT g.region, g.oktmo, t.id, t.oktmo
           FROM current_grant_application g
           JOIN territory_alias a ON a.source_id = 'tochno_pres_grants' AND a.alias = g.region
           JOIN territory t ON t.id = a.territory_id
           WHERE t.oktmo IS DISTINCT FROM g.oktmo"""
    )
    if mismatched:
        raise ValueError(f"grant regions resolve to territories with another OKTMO: {mismatched}")


def rebuild_indicators(staging: Staging) -> None:
    rows = [
        {
            "id": ind.id,
            "source_indicator_code": ind.source_code,
            "name": ind.source_name,
            "unit": ind.unit,
            "breakdown": ind.breakdown,
            "source_id": "tochno_regions_collection",
        }
        for ind in tochno.load_indicators()
    ]
    staging.replace_rows("indicator", rows)


def rebuild_organizations(staging: Staging) -> None:
    """One organization per INN from winning applications; every name spelling kept."""
    staging.execute("DELETE FROM organization_name")
    staging.execute("DELETE FROM organization")
    staging.execute(
        """INSERT INTO organization
           SELECT 'inn-' || inn, inn,
                  arg_max(ogrn, (date_req, req_num)),
                  count(DISTINCT ogrn),
                  arg_max(org, (date_req, req_num))
           FROM current_grant_application GROUP BY inn"""
    )
    staging.execute(
        """INSERT INTO organization_name
           SELECT DISTINCT 'inn-' || inn, org, 'tochno_pres_grants'
           FROM current_grant_application"""
    )


def rebuild_fund_classes(staging: Staging) -> None:
    rows = []
    for slug, title, page_type, text in staging.rows(
        "SELECT slug, title, page_type, text FROM current_fund_news ORDER BY slug"
    ):
        doc_kind, rule = fund.classify(fund.NewsFacts(slug, title, page_type, text))
        rows.append({"slug": slug, "doc_kind": doc_kind, "rule": rule})
    staging.replace_rows("fund_news_class", rows)


POST_STEPS: dict[str, list[Callable[[Staging], None]]] = {
    "tochno": [rebuild_spine, rebuild_indicators, rebuild_organizations],
    "x5-navigator": [],
    "x5-press": [],
    "fund": [rebuild_fund_classes],
}


def _unchanged_since_staged(staging: Staging, ctx: ParseContext, exc: BlobNotLocal) -> bool:
    """True when staging already holds records read from a body with the same hash."""
    ids = [
        row[0]
        for row in staging.rows(
            "SELECT DISTINCT last_snapshot_id FROM source_record "
            "WHERE source_id = ? AND removed_at IS NULL",
            [exc.source_id],
        )
    ]
    return exc.content_sha256 in ctx.staged_content(ids, exc.url)


def run(
    targets: list[str],
    data_dir: Path | str = "data",
    log: Callable[[str], None] = print,
    keep_unchanged_missing: bool = False,
) -> tuple[list[TargetReport], str, list[str]]:
    """Parse the given targets in dependency order; returns reports, content hash, notes.

    With `keep_unchanged_missing`, a parser whose input file is not on disk (left out of
    the state archive) but has the same content hash as the file its staged records came
    from is skipped: its records stay as staged. A changed file is fetched in full by the
    fetcher, so it is on disk.
    """
    ctx = ParseContext(data_dir, log)
    staging = Staging(data_dir)
    staging.execute(VIEWS)
    reports = []
    try:
        for target in [t for t in ORDER if t in targets]:
            log(f"parse {target}")
            report = TargetReport(target)
            staging.execute("BEGIN TRANSACTION")
            try:
                for parser in TARGETS[target]:
                    try:
                        result = parser(ctx)
                    except BlobNotLocal as exc:
                        if keep_unchanged_missing and _unchanged_since_staged(staging, ctx, exc):
                            ctx.note(
                                f"{exc.source_id}: {exc.url} unchanged since the staged parse "
                                "and not on disk; staged records kept"
                            )
                            continue
                        raise
                    log(f"  {result.source_id}: {len(result.records)} records")
                    report.stats[result.source_id] = staging.upsert(
                        result.source_id,
                        result.kinds,
                        result.records,
                        [s.id for s in result.snapshots],
                        result.fetch_time,
                    )
                    report.info[result.source_id] = result.info
                for step in POST_STEPS[target]:
                    step(staging)
                rebuild_aliases(staging)
                staging.execute("COMMIT")
            except BaseException:
                staging.execute("ROLLBACK")
                raise
            reports.append(report)
        return reports, staging.content_hash(), ctx.notes
    finally:
        staging.close()
        ctx.close()


__all__ = ["ALIAS_FILE", "ORDER", "TARGETS", "SpineMissing", "UnresolvedNames", "run"]
