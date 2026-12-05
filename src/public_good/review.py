"""Review samples (session 3, tasks 3 and 4): random draws from a build, written to
curated/review/ with an empty label column for the reviewer."""

from __future__ import annotations

import csv
import random
import sqlite3
from pathlib import Path

from .build import DB_FILE

REVIEW_DIR = Path("curated") / "review"
HIGH_CONFIDENCE = ("identifier", "curated", "unique_name")


def _write(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def sample_mentions(build_dir: Path, size: int, seed: int, day: str) -> Path:
    con = sqlite3.connect(f"file:{build_dir / DB_FILE}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        f"""SELECT m.document_id, d.url, m.entity_type, m.entity_id,
                   coalesce(p.name, t.name, o.name_canonical) AS entity_name,
                   m.method, m.confidence, m.snippet
            FROM mention m JOIN document d ON d.id = m.document_id
            LEFT JOIN program p ON m.entity_type = 'program' AND p.id = m.entity_id
            LEFT JOIN territory t ON m.entity_type = 'territory' AND t.id = m.entity_id
            LEFT JOIN organization o ON m.entity_type = 'organization' AND o.id = m.entity_id
            WHERE m.confidence IN ({", ".join("?" * len(HIGH_CONFIDENCE))})
            ORDER BY m.document_id, m.entity_type, m.entity_id, m.method""",
        HIGH_CONFIDENCE,
    ).fetchall()
    con.close()
    picked = random.Random(seed).sample(rows, min(size, len(rows)))
    out = [{**dict(r), "label": "", "label_note": ""} for r in picked]
    return _write(REVIEW_DIR / f"mentions_sample_{day}.csv", out)


def sample_figures(build_dir: Path, size: int, seed: int, day: str) -> Path:
    con = sqlite3.connect(f"file:{build_dir / DB_FILE}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """SELECT o.subject_id AS document_id, d.url, o.breakdown, o.indicator_id, o.value,
                  o.value_text, o.snippet
           FROM observation o JOIN document d ON d.id = o.subject_id
           WHERE o.method = 'regex'
           ORDER BY o.subject_id, o.breakdown"""
    ).fetchall()
    con.close()
    picked = random.Random(seed).sample(rows, min(size, len(rows)))
    out = [{**dict(r), "label": "", "label_note": ""} for r in picked]
    return _write(REVIEW_DIR / f"figures_sample_{day}.csv", out)
