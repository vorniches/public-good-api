"""`validate` command (master plan, section 7): checks a build before it can be published.

1. Schema and integrity: SQLite integrity, foreign keys, references in the polymorphic
   columns (mention, link, observation subjects), one organization per INN.
2. Volume guards: no (source, record kind) may drop by more than 20% against the previous
   release, or against curated/volume_baseline.csv before the first release.
3. Reference resolution: every structured record that names a territory got one
   (presence claims, grants, statistics), and every territory alias resolves.
4. Golden facts: curated/golden_release.yaml.
5. Diff report: CHANGES.md exists (written by the build).

The result goes to validation.json in the build directory; `release` refuses a build whose
validation did not pass or whose files changed since.
"""

from __future__ import annotations

import csv
import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from .build import CHANGES, DB_FILE, MANIFEST, content_hash
from .staging import Staging

GOLDEN_RELEASE_FILE = Path("curated") / "golden_release.yaml"
BASELINE_FILE = Path("curated") / "volume_baseline.csv"
VALIDATION_FILE = "validation.json"
MAX_DROP = 0.20


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


def _rows(con: sqlite3.Connection, sql: str) -> list[tuple]:
    return con.execute(sql).fetchall()


def integrity_checks(con: sqlite3.Connection) -> list[Check]:
    checks = []
    result = _rows(con, "PRAGMA integrity_check")
    checks.append(Check("sqlite_integrity", result == [("ok",)], str(result[:5])))
    fk = _rows(con, "PRAGMA foreign_key_check")
    checks.append(Check("foreign_keys", not fk, f"{len(fk)} violations: {fk[:5]}"))
    key = {"grant_application": "req_num"}
    unknown = []
    for entity in ("program", "territory", "organization", "document", "grant_application"):
        col = key.get(entity, "id")
        for what, sql in (
            ("mention", f"""SELECT DISTINCT entity_id FROM mention WHERE entity_type = '{entity}'
                            AND entity_id NOT IN (SELECT {col} FROM {entity})"""),
            ("link", f"""SELECT entity_a_id FROM link WHERE entity_a_type = '{entity}'
                         AND entity_a_id NOT IN (SELECT {col} FROM {entity})
                         UNION SELECT entity_b_id FROM link WHERE entity_b_type = '{entity}'
                         AND entity_b_id NOT IN (SELECT {col} FROM {entity})"""),
            ("observation", f"""SELECT DISTINCT subject_id FROM observation
                                WHERE subject_type = '{entity}'
                                AND subject_id NOT IN (SELECT {col} FROM {entity})"""),
        ):  # fmt: skip
            missing = _rows(con, sql)
            if missing:
                unknown.append(f"{what} -> {entity}: {missing[:5]}")
    types = _rows(
        con,
        """SELECT DISTINCT subject_type FROM observation
           WHERE subject_type NOT IN ('territory', 'document', 'program', 'organization')""",
    )
    if types:
        unknown.append(f"observation subject types: {types}")
    checks.append(Check("polymorphic_refs", not unknown, "; ".join(unknown)))
    dup_inn = _rows(con, "SELECT inn FROM organization GROUP BY inn HAVING count(*) > 1")
    checks.append(Check("one_organization_per_inn", not dup_inn, str(dup_inn[:5])))
    empty = [
        t
        for t in ("territory", "program", "document", "grant_application", "observation",
                  "presence_claim", "mention")
        if _rows(con, f"SELECT count(*) FROM {t}")[0][0] == 0
    ]  # fmt: skip
    checks.append(Check("tables_not_empty", not empty, f"empty: {empty}"))
    return checks


def resolution_checks(con: sqlite3.Connection, staging: Staging) -> list[Check]:
    pairs = [
        ("presence_claims",
         "SELECT count(*) FROM current_x5_chip WHERE NOT is_legend",
         "SELECT count(*) FROM presence_claim"),
        ("grant_territories",
         "SELECT count(*) FROM current_grant_application",
         "SELECT count(*) FROM grant_application WHERE territory_id IS NOT NULL"),
        ("statistics_territories",
         """SELECT count(*) FROM current_rc_observation o JOIN indicator i
              ON i.source_indicator_code = o.indicator_code""",
         """SELECT count(*) FROM observation o JOIN indicator i ON i.id = o.indicator_id
            WHERE i.source_id = 'tochno_regions_collection'"""),
    ]  # fmt: skip
    checks = []
    for name, staged_sql, built_sql in pairs:
        staged = staging.value(staged_sql)
        built = _rows(con, built_sql)[0][0]
        detail = f"staged {staged}, built {built}"
        checks.append(Check(f"resolution_{name}", staged == built, detail))
    unresolved = _rows(
        con,
        "SELECT count(*) FROM territory_alias WHERE territory_id NOT IN (SELECT id FROM territory)",
    )[0][0]
    checks.append(Check("resolution_aliases", unresolved == 0, f"{unresolved} unresolved"))
    return checks


def load_baseline(path: Path = BASELINE_FILE) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            out.setdefault(row["source_id"], {})[row["record_kind"]] = int(row["records"])
    return out


def volume_checks(
    current: dict[str, dict[str, int]], previous: dict[str, dict[str, int]], basis: str
) -> list[Check]:
    drops = []
    for source_id, kinds in sorted(previous.items()):
        for kind, before in sorted(kinds.items()):
            now = current.get(source_id, {}).get(kind, 0)
            if before and now < before * (1 - MAX_DROP):
                drops.append(f"{source_id}/{kind}: {before} -> {now}")
    return [Check("volume_guard", not drops, f"against {basis}: " + ("; ".join(drops) or "ok"))]


def _same(a: object, b: object) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
        except TypeError, ValueError:
            return False
    return a == b


def golden_checks(con: sqlite3.Connection, path: Path = GOLDEN_RELEASE_FILE) -> list[Check]:
    facts = yaml.safe_load(path.read_text(encoding="utf-8"))["facts"]
    checks = []
    for fact in facts:
        try:
            rows = [list(r) for r in con.execute(fact["sql"]).fetchall()]
        except sqlite3.Error as exc:
            checks.append(Check(f"golden_{fact['id']}", False, f"query failed: {exc}"))
            continue
        expected = [list(r) for r in fact["expect"]]
        ok = len(rows) == len(expected) and all(
            len(r) == len(e) and all(_same(x, y) for x, y in zip(r, e, strict=True))
            for r, e in zip(rows, expected, strict=True)
        )
        detail = fact["statement"] if ok else f"expected {expected}, got {rows}"
        checks.append(Check(f"golden_{fact['id']}", ok, detail))
    return checks


@dataclass
class Validation:
    passed: bool
    content_sha256: str
    checks: list[Check]

    def to_json(self) -> str:
        data = {"passed": self.passed, "content_sha256": self.content_sha256,
                "checks": [asdict(c) for c in self.checks]}  # fmt: skip
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def validate(
    build_dir: Path,
    data_dir: Path,
    previous_manifest: dict | None,
    golden_file: Path = GOLDEN_RELEASE_FILE,
) -> Validation:
    manifest = json.loads((build_dir / MANIFEST).read_text(encoding="utf-8"))
    db_path = build_dir / DB_FILE
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    staging = Staging(data_dir)
    try:
        checks = integrity_checks(con)
        checks += resolution_checks(con, staging)
        if previous_manifest is not None:
            previous = previous_manifest["record_counts"]
            basis = f"release {previous_manifest['dataset_version']}"
        else:
            previous, basis = load_baseline(), str(BASELINE_FILE)
        checks += volume_checks(manifest["record_counts"], previous, basis)
        checks += golden_checks(con, golden_file)
    finally:
        staging.close()
        con.close()
    chash = content_hash(db_path)
    checks.append(Check("content_hash_matches_manifest", chash == manifest["content_sha256"]))
    checks.append(Check("changes_report", (build_dir / CHANGES).exists()))
    result = Validation(all(c.ok for c in checks), chash, checks)
    (build_dir / VALIDATION_FILE).write_text(result.to_json(), encoding="utf-8")
    return result
