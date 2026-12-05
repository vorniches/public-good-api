"""Build, validation and release checks on the stored fixtures (no network)."""

import json
import sqlite3

import pytest
from conftest import put_tochno, put_web

from public_good import pipeline
from public_good.build import DB_FILE, MANIFEST, build, dataset_version, source_status
from public_good.release import ReleaseError, check_build, restore_state, write_state
from public_good.staging import Staging
from public_good.validate import VALIDATION_FILE, validate, volume_checks

X5_PAGE = "https://x5region.ru/foodsharing"
FUND_PAGE = "https://xn--80adk2ars2a3a.xn--p1ai/news/vyruchaem-vmeste-28-30-maya"


@pytest.fixture
def staged(fake_store):
    put_tochno(fake_store)
    put_web(fake_store)
    pipeline.run(list(pipeline.ORDER), fake_store.data_dir, log=lambda _: None)
    return fake_store


def _build(store, name):
    return build(store.data_dir, store.data_dir / "build" / name, name, log=lambda _: None)


def _fail(store, url, status, fetched_at="2026-12-06T12:00:00Z"):
    """A failed fetch of a URL in a new run: X5 403, a fund page gone (404)."""
    db = store.store.db
    db.execute(
        "INSERT OR IGNORE INTO fetch_run (id, target, started_at, status) "
        "VALUES ('run-2', 'all', ?, 'partial')",
        (fetched_at,),
    )
    source = "x5_navigator" if "x5region" in url else "fund"
    db.execute(
        """INSERT INTO snapshot (source_id, run_id, url, method, fetched_at, http_status, error)
           VALUES (?, 'run-2', ?, 'GET', ?, ?, ?)""",
        (source, url, fetched_at, status, f"HTTP {status}"),
    )
    db.commit()


def test_same_staging_gives_same_content_hash(staged):
    first = _build(staged, "a").manifest
    second = _build(staged, "b").manifest
    assert first["content_sha256"] == second["content_sha256"]
    assert first["files"]["public-good.sqlite.gz"] == second["files"]["public-good.sqlite.gz"]
    assert first["row_counts"]["presence_claim"] == 3 * 75  # present and absent chips
    db = sqlite3.connect(staged.data_dir / "build" / "a" / DB_FILE)
    assert (
        db.execute(
            "SELECT count(*) FROM document_fts WHERE document_fts MATCH 'Выручаем'"
        ).fetchone()[0]
        > 0
    )
    assert db.execute(
        "SELECT entity_b_id FROM link WHERE entity_a_id = ?",
        ("fund-news-vyruchaem-vmeste-28-30-maya-itogi",),
    ).fetchall() == [("fund-news-vyruchaem-vmeste-28-30-maya",)]


def test_source_failure_keeps_last_good_data_and_marks_stale(staged):
    before = _build(staged, "before").manifest
    assert not any(s["stale"] for sid, s in before["sources"].items() if sid != "tochno_catalog")
    _fail(staged, X5_PAGE, 403)
    _fail(staged, FUND_PAGE, 404)
    pipeline.run(list(pipeline.ORDER), staged.data_dir, log=lambda _: None)
    after = _build(staged, "after").manifest

    for sid in ("x5_navigator", "fund"):
        status = after["sources"][sid]
        assert status["stale"] is True
        assert status["last_fetch_at"] == "2026-12-06T12:00:00Z"
        assert status["last_success_at"] == "2026-12-05T12:00:00Z"
    assert after["sources"]["x5_navigator"]["failed_urls"] == [X5_PAGE]
    assert after["sources"]["x5_press"]["stale"] is False
    # The last good records are kept: same records, same content.
    assert after["record_counts"] == before["record_counts"]
    assert after["content_sha256"] == before["content_sha256"]


def test_url_that_never_worked_does_not_make_a_source_stale(staged):
    _fail(staged, "https://xn--80adk2ars2a3a.xn--p1ai/directions", 404)
    status = source_status(staged.data_dir / "state.db")
    assert status["fund"]["stale"] is False


def test_large_drop_blocks_publication(staged):
    result = _build(staged, "small")
    previous = {
        "dataset_version": "2026.12.01",
        "record_counts": {"x5_press": {"press_item": 944}, "fund": {"fund_news": 5}},
    }
    validation = validate(result.out_dir, staged.data_dir, previous)
    failed = {c.name for c in validation.checks if not c.ok}
    assert "volume_guard" in failed
    assert not validation.passed
    assert json.loads((result.out_dir / VALIDATION_FILE).read_text())["passed"] is False
    with pytest.raises(ReleaseError, match="validation failed"):
        check_build(result.out_dir)


def test_volume_guard_threshold():
    previous = {"s": {"k": 100}}
    assert volume_checks({"s": {"k": 80}}, previous, "x")[0].ok
    assert not volume_checks({"s": {"k": 79}}, previous, "x")[0].ok
    assert not volume_checks({}, previous, "x")[0].ok


def test_release_refuses_unvalidated_or_changed_builds(staged):
    result = _build(staged, "x")
    with pytest.raises(ReleaseError, match="not been validated"):
        check_build(result.out_dir)
    (result.out_dir / VALIDATION_FILE).write_text(
        json.dumps({"passed": True, "content_sha256": "other", "checks": []})
    )
    with pytest.raises(ReleaseError, match="changed after validation"):
        check_build(result.out_dir)
    manifest = json.loads((result.out_dir / MANIFEST).read_text())
    (result.out_dir / VALIDATION_FILE).write_text(
        json.dumps({"passed": True, "content_sha256": manifest["content_sha256"], "checks": []})
    )
    assert check_build(result.out_dir)["dataset_version"] == "x"


def test_state_archive_round_trip(staged, tmp_path):
    archive = tmp_path / "state.tar.gz"
    n = write_state(staged.data_dir, archive)
    assert n > 2
    target = tmp_path / "restored"
    restore_state(archive, target)
    assert (target / "staging.duckdb").exists() and (target / "state.db").exists()
    st = Staging(target)
    try:
        assert st.value("SELECT count(*) FROM current_press_item") == 10
    finally:
        st.close()


def test_dataset_version_suffix():
    from datetime import date

    day = date(2026, 12, 5)
    assert dataset_version(day, set()) == "2026.12.05"
    assert dataset_version(day, {"2026.12.05"}) == "2026.12.05-2"
    assert dataset_version(day, {"2026.12.05", "2026.12.05-2"}) == "2026.12.05-3"
