"""Phase 3: programs, mentions, links and reported figures, derived from staging.

Everything here is computed from the current staging records and the curated files, in a
stable order, so the same inputs give the same rows.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field

from . import figures as fig
from .mentions import (
    FUND_INN,
    TERRITORY_PATTERNS_FILE,
    Doc,
    Mention,
    OrganizationMatcher,
    ProgramMatcher,
    TerritoryMatcher,
    Town,
    _norm,
    find_mentions,
    load_stoplist,
)
from .patterns import city_name
from .programs import CrosswalkRow, SourceRef, check_coverage, load_crosswalk, load_relations
from .staging import Staging
from .territories import VARIANTS

DOC_SOURCE = {"x5-press": "x5_press", "fund-news": "fund", "x5-page": "x5_navigator"}


def doc_source(doc_id: str) -> str:
    for prefix, source_id in DOC_SOURCE.items():
        if doc_id.startswith(prefix + "-"):
            return source_id
    raise ValueError(f"unknown document id prefix: {doc_id}")


def _dicts(staging: Staging, sql: str, params: list[object] | None = None) -> list[dict]:
    cur = staging.con.execute(sql, params or [])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


@dataclass
class SourceProgram:
    ref: SourceRef
    source_id: str
    name: str
    url: str | None
    description: str | None
    source_record_id: int | None


def source_programs(staging: Staging) -> dict[SourceRef, SourceProgram]:
    out: dict[SourceRef, SourceProgram] = {}

    def add(kind: str, source_id: str, sql: str) -> None:
        for row in _dicts(staging, sql):
            ref = SourceRef(kind, row["key"])
            out[ref] = SourceProgram(
                ref, source_id, row["name"], row.get("url"), row.get("description"),
                row.get("source_record_id"),
            )  # fmt: skip

    add(
        "x5_project",
        "x5_navigator",
        """SELECT natural_key AS key, name, url, description, source_record_id
           FROM current_x5_project""",
    )
    add(
        "x5_shelf_item",
        "x5_navigator",
        """SELECT natural_key AS key, name, url, NULL AS description, source_record_id
           FROM current_x5_shelf_item""",
    )
    add(
        "fund_direction",
        "fund",
        """SELECT natural_key AS key, name, url, description, source_record_id
           FROM current_fund_direction""",
    )
    add(
        "fund_project",
        "fund",
        """SELECT natural_key AS key, name, NULL AS url, description, source_record_id
           FROM current_fund_project""",
    )
    add("x5_press_tag", "x5_press",
        """SELECT program_tag_slug AS key, arg_max(program_tag, published_at) AS name,
                  NULL AS url, NULL AS description, NULL AS source_record_id
           FROM current_press_item WHERE program_tag_slug IS NOT NULL GROUP BY 1""")  # fmt: skip
    return out


@dataclass
class Derived:
    programs: list[dict] = field(default_factory=list)
    program_aliases: list[dict] = field(default_factory=list)
    program_relations: list[dict] = field(default_factory=list)
    presence_claims: list[dict] = field(default_factory=list)
    documents: list[dict] = field(default_factory=list)
    mentions: list[Mention] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    figures: list[dict] = field(default_factory=list)
    unresolved_towns: list[tuple[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def build_programs(
    crosswalk: list[CrosswalkRow], found: dict[SourceRef, SourceProgram]
) -> tuple[list[dict], list[dict]]:
    programs, aliases = [], []
    for row in crosswalk:
        sources = [found[ref] for ref in row.refs if ref in found]
        url = next((s.url for s in sources if s.url), None)
        description = next((s.description for s in sources if s.description), None)
        record = next((s.source_record_id for s in sources if s.source_record_id), None)
        programs.append(
            {
                "id": row.program_id,
                "owner_organization_id": f"inn-{row.owner_inn}" if row.owner_inn else None,
                "name": row.name,
                "kind": row.kind,
                "url": url,
                "description_short": description,
                "source_record_id": record,
            }
        )
        seen = set()
        for s in sources:
            key = (s.name, s.source_id)
            if key in seen:
                continue
            seen.add(key)
            aliases.append(
                {
                    "program_id": row.program_id,
                    "alias": s.name,
                    "source_id": s.source_id,
                    "source_ref": s.ref.text,
                    "url": s.url,
                    "source_record_id": s.source_record_id,
                }
            )
    return programs, aliases


def load_territory_patterns(known: set[str]) -> list[tuple[str, str]]:
    with TERRITORY_PATTERNS_FILE.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != ["pattern", "oktmo", "variant", "note"]:
            raise ValueError(f"{TERRITORY_PATTERNS_FILE}: columns: pattern,oktmo,variant,note")
        rows = []
        for line, row in enumerate(reader, start=2):
            tid = f"r-{row['oktmo']}{VARIANTS[row['variant'] or '']}"
            if tid not in known or not row["pattern"].strip() or not row["note"].strip():
                raise ValueError(f"{TERRITORY_PATTERNS_FILE}:{line}: unknown territory or empty")
            rows.append((tid, row["pattern"].strip()))
    return rows


def territory_matcher(staging: Staging) -> TerritoryMatcher:
    territories = _dicts(staging, "SELECT id, kind, name, parent_id FROM territory")
    by_id = {t["id"]: t for t in territories}
    regional = [
        (t["id"], t["name"])
        for t in territories
        if t["kind"] in ("region", "federal_district") and not t["id"].endswith("-with-okrugs")
    ]
    for row in _dicts(
        staging,
        """SELECT DISTINCT a.territory_id, a.alias FROM territory_alias a
           JOIN territory t ON t.id = a.territory_id
           WHERE t.kind IN ('region', 'federal_district')""",
    ):
        if not row["territory_id"].endswith("-with-okrugs") and not row["alias"].startswith("г. "):
            regional.append((row["territory_id"], row["alias"]))

    def region_of(tid: str) -> str:
        while by_id[tid]["kind"] not in ("region", "country"):
            tid = by_id[tid]["parent_id"]
        return tid

    towns = []
    for t in territories:
        if t["kind"] == "settlement":
            name = city_name(t["name"])
            if name:
                towns.append(Town(t["id"], name, region_of(t["id"])))
    short = load_territory_patterns(set(by_id))
    towns.sort(key=lambda t: t.territory_id)
    return TerritoryMatcher(sorted(set(regional)), short, towns, load_stoplist())


def documents(staging: Staging) -> list[dict]:
    return _dicts(
        staging,
        """SELECT d.*, p.program_tag_slug AS tag_slug FROM document d
           LEFT JOIN current_press_item p ON d.id = 'x5-press-' || p.item_id
           ORDER BY d.id""",
    )


def derive(staging: Staging) -> Derived:
    out = Derived()
    crosswalk = load_crosswalk()
    relations = load_relations(crosswalk)
    found = source_programs(staging)
    out.notes = check_coverage(crosswalk, set(found))
    out.programs, out.program_aliases = build_programs(crosswalk, found)
    out.program_relations = [
        {"parent_id": r.parent_id, "child_id": r.child_id, "relation": r.relation}
        for r in relations
    ]

    # Presence claims with the canonical program id.
    canonical = {
        ref.key.lower(): row.program_id
        for row in crosswalk
        for ref in row.refs
        if ref.kind == "x5_project"
    }
    for claim in _dicts(
        staging,
        """SELECT * EXCLUDE (territory_name) FROM presence_claim
           ORDER BY program_id, territory_id""",
    ):
        claim["program_id"] = canonical[claim["program_id"].removeprefix("x5-")]
        out.presence_claims.append(claim)

    # Documents and mentions.
    docs_rows = documents(staging)
    docs = []
    for d in docs_rows:
        page_program = None
        if d["id"].startswith("x5-page-"):
            page_program = canonical[d["id"].removeprefix("x5-page-")]
        docs.append(
            Doc(
                id=d["id"],
                source_id=doc_source(d["id"]),
                text=(d["title"] or "") + "\n\n" + (d["text"] or ""),
                tag_slug=d["tag_slug"],
                page_program=page_program,
            )
        )
    out.documents = [{k: v for k, v in d.items() if k != "tag_slug"} for d in docs_rows]

    stoplist = load_stoplist()
    skip = {_norm(p.name) for p in crosswalk}
    org_names = [
        (r["organization_id"], r["name"])
        for r in _dicts(staging, "SELECT organization_id, name FROM organization_name ORDER BY ALL")
    ]
    result = find_mentions(
        docs,
        ProgramMatcher(crosswalk),
        territory_matcher(staging),
        OrganizationMatcher(org_names, stoplist, skip),
    )
    known_orgs = {r[0] for r in staging.rows("SELECT id FROM organization")}
    out.mentions = [
        m for m in result.mentions if m.entity_type != "organization" or m.entity_id in known_orgs
    ]
    out.unresolved_towns = result.unresolved_towns

    # Links: announcement -> results, grant -> program.
    slugs = {r[0] for r in staging.rows("SELECT slug FROM current_fund_news")}
    for slug in sorted(slugs):
        for results in (f"{slug}-itogi", f"itogi-{slug}"):
            if results in slugs:
                out.links.append(
                    {
                        "entity_a_type": "document",
                        "entity_a_id": f"fund-news-{results}",
                        "entity_b_type": "document",
                        "entity_b_id": f"fund-news-{slug}",
                        "link_type": "results_of",
                        "basis": "slug",
                        "confidence": "unique_name",
                        "evidence": f"/news/{results} is /news/{slug} with the results suffix",
                        "reviewed_by": None,
                    }
                )
    owned = [p for p in crosswalk if p.owner_inn]
    for g in _dicts(
        staging,
        "SELECT req_num, inn, project_title FROM current_grant_application ORDER BY req_num",
    ):
        for p in owned:
            if g["inn"] == p.owner_inn and _norm(g["project_title"] or "") == _norm(p.name):
                out.links.append(
                    {
                        "entity_a_type": "grant_application",
                        "entity_a_id": g["req_num"],
                        "entity_b_type": "program",
                        "entity_b_id": p.program_id,
                        "link_type": "grant_for",
                        "basis": "inn_and_title",
                        "confidence": "unique_name",
                        "evidence": f"INN {p.owner_inn} owns the program; project title "
                        f"«{g['project_title']}» equals the program name",
                        "reviewed_by": None,
                    }
                )

    # Reported figures from press releases.
    for d in docs_rows:
        if not d["id"].startswith("x5-press-"):
            continue
        text = (d["title"] or "") + "\n\n" + (d["text"] or "")
        for n, f in enumerate(fig.extract(text), start=1):
            out.figures.append(
                {
                    "indicator_id": f.indicator_id,
                    "subject_type": "document",
                    "subject_id": d["id"],
                    "breakdown": f"figure-{n:03d}",
                    "period_start": d["published_at"],
                    "period_end": d["published_at"],
                    "value": f.value,
                    "value_text": f.value_text,
                    "source_record_id": d["source_record_id"],
                    "method": "regex",
                    "snippet": f.snippet,
                }
            )
    return out


def mention_summary(mentions: list[Mention]) -> Counter:
    return Counter((m.entity_type, m.method, m.confidence) for m in mentions)


def is_fund(org_id: str) -> bool:
    return org_id == f"inn-{FUND_INN}"


__all__ = ["Derived", "derive", "mention_summary", "re"]
