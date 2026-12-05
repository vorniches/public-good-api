"""Program crosswalk (master plan, section 5, "Programs"): curated files, checked against staging.

curated/program_crosswalk.csv has one canonical program per row:

- `source_refs`: the source records that are this program, as `<kind>:<natural key>` joined
  by ';'. Kinds: x5_project, x5_shelf_item, fund_direction, fund_project (staging record
  kinds) and x5_press_tag (the press center's program tag slug).
- `aliases`: names for text matching in the `*` notation of patterns.py, joined by ';'.

Every source program in staging must be referenced by exactly one row, so a new X5 project
or fund card fails the build until someone adds it. Programs that exist in one source only
stay single; nothing is matched by similarity.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

CROSSWALK_FILE = Path("curated") / "program_crosswalk.csv"
RELATIONS_FILE = Path("curated") / "program_relations.csv"
CROSSWALK_COLUMNS = ["program_id", "name", "kind", "owner_inn", "source_refs", "aliases", "note"]
RELATION_COLUMNS = ["parent_id", "child_id", "relation", "basis", "note"]
KINDS = {"program", "campaign", "contest", "fund", "fund_direction", "x5_esg_program"}
REF_KINDS = {"x5_project", "x5_shelf_item", "fund_direction", "fund_project", "x5_press_tag"}
RELATION_BASES = {"source_page", "judgement"}


@dataclass(frozen=True)
class SourceRef:
    kind: str
    key: str

    @property
    def text(self) -> str:
        return f"{self.kind}:{self.key}"


# Press center tags that are not programs: «Общая новость» marks general news.
NOT_PROGRAMS = {SourceRef("x5_press_tag", "common-news")}


@dataclass(frozen=True)
class CrosswalkRow:
    program_id: str
    name: str
    kind: str
    owner_inn: str
    refs: tuple[SourceRef, ...]
    aliases: tuple[str, ...]
    note: str


@dataclass(frozen=True)
class RelationRow:
    parent_id: str
    child_id: str
    relation: str
    basis: str
    note: str


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(";") if part.strip()]


def load_crosswalk(path: Path = CROSSWALK_FILE) -> list[CrosswalkRow]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != CROSSWALK_COLUMNS:
            raise ValueError(f"{path}: columns must be {CROSSWALK_COLUMNS}")
        rows = []
        for line, raw in enumerate(reader, start=2):
            row = {k: (raw[k] or "").strip() for k in CROSSWALK_COLUMNS}
            where = f"{path}:{line}"
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", row["program_id"]):
                raise ValueError(f"{where}: program_id must be a lowercase latin slug")
            if not row["name"] or not row["note"]:
                raise ValueError(f"{where}: name and note are required")
            if row["kind"] not in KINDS:
                raise ValueError(f"{where}: kind must be one of {sorted(KINDS)}")
            if row["owner_inn"] and not re.fullmatch(r"\d{10}|\d{12}", row["owner_inn"]):
                raise ValueError(f"{where}: owner_inn must be 10 or 12 digits")
            refs = []
            for ref in _split(row["source_refs"]):
                kind, sep, key = ref.partition(":")
                if not sep or kind not in REF_KINDS or not key:
                    raise ValueError(f"{where}: bad source ref {ref!r}")
                refs.append(SourceRef(kind, key))
            rows.append(
                CrosswalkRow(
                    program_id=row["program_id"],
                    name=row["name"],
                    kind=row["kind"],
                    owner_inn=row["owner_inn"],
                    refs=tuple(refs),
                    aliases=tuple(_split(row["aliases"])),
                    note=row["note"],
                )
            )
    _check_unique(path, [r.program_id for r in rows], "program_id")
    _check_unique(path, [ref.text for r in rows for ref in r.refs], "source ref")
    _check_unique(path, [a.replace("ё", "е") for r in rows for a in r.aliases], "alias")
    return rows


def load_relations(programs: list[CrosswalkRow], path: Path = RELATIONS_FILE) -> list[RelationRow]:
    ids = {p.program_id for p in programs}
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != RELATION_COLUMNS:
            raise ValueError(f"{path}: columns must be {RELATION_COLUMNS}")
        rows = []
        for line, raw in enumerate(reader, start=2):
            row = RelationRow(**{k: (raw[k] or "").strip() for k in RELATION_COLUMNS})
            where = f"{path}:{line}"
            if row.parent_id not in ids or row.child_id not in ids:
                raise ValueError(f"{where}: unknown program id")
            if row.parent_id == row.child_id or row.relation != "includes":
                raise ValueError(f"{where}: relation must be 'includes' between two programs")
            if row.basis not in RELATION_BASES or not row.note:
                raise ValueError(f"{where}: basis in {sorted(RELATION_BASES)} and a note needed")
            rows.append(row)
    _check_unique(path, [(r.parent_id, r.child_id) for r in rows], "relation")
    return rows


def _check_unique(path: Path, values: list[object], what: str) -> None:
    seen, dupes = set(), set()
    for v in values:
        (dupes if v in seen else seen).add(v)
    if dupes:
        raise ValueError(f"{path}: duplicate {what}: {sorted(map(str, dupes))}")


def check_coverage(rows: list[CrosswalkRow], source_refs: set[SourceRef]) -> list[str]:
    """Every source program must be in the crosswalk (else ValueError). Crosswalk refs that
    staging does not have (a page the source removed) are returned as notes: the program
    stays, without that source."""
    referenced = {ref for r in rows for ref in r.refs}
    unmapped = sorted(ref.text for ref in source_refs - referenced - NOT_PROGRAMS)
    if unmapped:
        raise ValueError(f"source programs missing from {CROSSWALK_FILE}: {unmapped}")
    return [f"not in staging: {ref.text}" for ref in sorted(referenced - source_refs, key=str)]
