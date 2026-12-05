"""End to end on stored fixtures: snapshot store -> parse all -> staging."""

from conftest import put_tochno, put_web

from public_good import pipeline
from public_good.golden import check_golden, load_golden
from public_good.staging import Staging


def _run(data_dir):
    return pipeline.run(list(pipeline.ORDER), data_dir, log=lambda _: None)


def test_parse_all_on_fixtures(fake_store):
    put_tochno(fake_store)
    put_web(fake_store)
    reports, first_hash, notes = _run(fake_store.data_dir)
    assert [r.target for r in reports] == list(pipeline.ORDER)
    # Only 3 of the 16 project pages and a few fund news pages are fixtures.
    assert any("no snapshot of https://x5region.ru/fish" in n for n in notes)

    st = Staging(fake_store.data_dir)
    try:
        assert st.value("SELECT count(*) FROM current_grant_application") == 91
        assert st.value("SELECT count(*) FROM grant_application") == 91  # all regions resolve
        assert st.value("SELECT count(*) FROM organization") == 91
        foodsharing = """SELECT count(*), sum(is_legend::INT) FROM current_x5_chip
                         WHERE project_slug = 'foodsharing'"""
        assert st.rows(foodsharing) == [(77, 2)]
        assert (
            st.value("SELECT count(*) FROM presence_claim WHERE status = 'present'") == 7 + 75 + 67
        )
        assert st.value("SELECT count(*) FROM current_x5_shelf_item") == 5
        assert st.value("SELECT count(*) FROM current_press_item") == 10
        assert st.rows(
            "SELECT doc_kind FROM document WHERE id = 'fund-news-akcija-s-health-nutrition'"
        ) == [("event",)]
        results = {f.id: err for f, err in check_golden(st, load_golden())}
        for fact_id in (
            "fund_grant_win",
            "fund_grant_not_won",
            "fund_applications",
            "x5_foodsharing_chips",
            "x5_foodsharing_regions",
            "tyva_poverty_2024",
            "fund_news_results",
            "fund_news_announcement",
        ):
            assert results[fact_id] is None, (fact_id, results[fact_id])
    finally:
        st.close()

    # Parsing the same snapshots again changes nothing.
    _, second_hash, _ = _run(fake_store.data_dir)
    assert second_hash == first_hash


def test_new_fetch_with_same_content_moves_only_last_seen(fake_store):
    put_tochno(fake_store)
    put_web(fake_store)
    _run(fake_store.data_dir)
    put_web(fake_store, fetched_at="2026-12-06T12:00:00Z")
    _run(fake_store.data_dir)
    st = Staging(fake_store.data_dir)
    try:
        assert st.rows(
            """SELECT DISTINCT first_seen_at, last_seen_at FROM source_record
               WHERE source_id = 'x5_navigator'"""
        ) == [("2026-12-05T12:00:00Z", "2026-12-06T12:00:00Z")]
        assert st.value("SELECT count(*) FROM source_record WHERE source_id = 'x5_press'") == 10
    finally:
        st.close()
