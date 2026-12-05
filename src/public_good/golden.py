"""Golden facts (master plan, section 7): known facts that staging must reproduce.

Each fact in curated/golden_facts.yaml is a SQL query over the staging views and the rows
it must return, in order.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

from .staging import Staging

GOLDEN_FILE = Path("curated") / "golden_facts.yaml"


@dataclass(frozen=True)
class Fact:
    id: str
    statement: str
    sql: str
    expect: list[list[object]]


def load_golden(path: Path = GOLDEN_FILE) -> list[Fact]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    facts = [Fact(**item) for item in data["facts"]]
    ids = [f.id for f in facts]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate fact ids")
    return facts


def _same(a: object, b: object) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
        except TypeError, ValueError:
            return False
    return a == b


def check_fact(staging: Staging, fact: Fact) -> str | None:
    """None when the fact holds, else a description of the difference."""
    try:
        rows = [list(r) for r in staging.rows(fact.sql)]
    except Exception as exc:  # a broken query is a failed fact, not a crash
        return f"query failed: {exc}"
    expected = [list(r) for r in fact.expect]
    same = len(rows) == len(expected) and all(
        len(r) == len(e) and all(_same(x, y) for x, y in zip(r, e, strict=True))
        for r, e in zip(rows, expected, strict=True)
    )
    return None if same else f"expected {expected}, got {rows}"


def check_golden(staging: Staging, facts: list[Fact]) -> list[tuple[Fact, str | None]]:
    return [(fact, check_fact(staging, fact)) for fact in facts]
