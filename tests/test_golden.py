"""Golden facts against the local staging database (skipped when it has not been built)."""

from pathlib import Path

import pytest

from public_good.golden import Fact, check_fact, check_golden, load_golden
from public_good.staging import STAGING_FILE, Staging

LOCAL_STAGING = Path("data") / STAGING_FILE


def test_golden_file_loads():
    facts = load_golden()
    assert len(facts) >= 5
    assert all(f.sql.strip() and f.expect is not None for f in facts)


def test_check_fact_compares_rows(tmp_path):
    st = Staging(tmp_path)
    try:
        assert check_fact(st, Fact("a", "one", "SELECT 1, 'x'", [[1, "x"]])) is None
        assert check_fact(st, Fact("b", "float", "SELECT 20.0::DOUBLE", [[20]])) is None
        assert "expected" in check_fact(st, Fact("c", "wrong", "SELECT 2", [[1]]))
        assert "query failed" in check_fact(st, Fact("d", "bad", "SELECT * FROM nowhere", []))
    finally:
        st.close()


@pytest.mark.skipif(not LOCAL_STAGING.exists(), reason="data/staging.duckdb not built")
def test_golden_facts_hold_on_local_staging():
    st = Staging(LOCAL_STAGING.parent)
    try:
        failures = [(f.id, err) for f, err in check_golden(st, load_golden()) if err]
    finally:
        st.close()
    assert failures == []
