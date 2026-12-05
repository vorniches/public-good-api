from public_good.staging import Record, Staging


def _project(slug, name, snap, at):
    data = {
        "slug": slug,
        "url": f"https://x5region.ru/{slug}",
        "name": name,
        "page_title": name,
        "description": "d",
        "value_text": "",
        "how_text": "",
        "results_text": "",
    }
    return Record("x5_project", slug, data, snap, at)


def _upsert(staging, records, snapshots, at):
    return staging.upsert("x5_navigator", ["x5_project"], records, snapshots, at)


def _rows(staging):
    return staging.rows(
        """SELECT natural_key, first_seen_at, last_seen_at, removed_at, missing_count
           FROM source_record ORDER BY id"""
    )


def test_unchanged_record_moves_last_seen(tmp_path):
    st = Staging(tmp_path)
    _upsert(st, [_project("fish", "Рыба", 1, "T1")], [1], "T1")
    stats = _upsert(st, [_project("fish", "Рыба", 2, "T2")], [2], "T2")
    assert stats["x5_project"].unchanged == 1 and stats["x5_project"].new_versions == 0
    assert _rows(st) == [("fish", "T1", "T2", None, 0)]
    assert st.value("SELECT last_snapshot_id FROM source_record") == 2


def test_changed_record_adds_a_version_and_keeps_the_old(tmp_path):
    st = Staging(tmp_path)
    _upsert(st, [_project("fish", "Рыба", 1, "T1")], [1], "T1")
    _upsert(st, [_project("fish", "Дальневосточная рыба", 2, "T2")], [2], "T2")
    assert _rows(st) == [("fish", "T1", "T1", None, 0), ("fish", "T2", "T2", None, 0)]
    assert st.rows("SELECT name FROM current_x5_project") == [("Дальневосточная рыба",)]
    assert st.value("SELECT count(*) FROM stg_x5_project") == 2


def test_removed_only_after_two_fetches_without_the_record(tmp_path):
    st = Staging(tmp_path)
    both = [_project("fish", "Рыба", 1, "T1"), _project("farmers", "Фермеры", 1, "T1")]
    _upsert(st, both, [1], "T1")
    _upsert(st, [_project("fish", "Рыба", 2, "T2")], [2], "T2")
    assert st.rows(
        "SELECT removed_at, missing_count FROM source_record WHERE natural_key = 'farmers'"
    ) == [(None, 1)]
    # The same snapshots parsed again are not a new fetch.
    _upsert(st, [_project("fish", "Рыба", 2, "T2")], [2], "T2")
    assert st.rows(
        "SELECT removed_at, missing_count FROM source_record WHERE natural_key = 'farmers'"
    ) == [(None, 1)]
    _upsert(st, [_project("fish", "Рыба", 3, "T3")], [3], "T3")
    assert st.rows("SELECT removed_at FROM source_record WHERE natural_key = 'farmers'") == [
        ("T3",)
    ]
    assert st.rows("SELECT natural_key FROM current_x5_project") == [("fish",)]
    # A removed record that comes back is current again.
    _upsert(
        st, [_project("fish", "Рыба", 4, "T4"), _project("farmers", "Фермеры", 4, "T4")], [4], "T4"
    )
    assert st.rows("SELECT natural_key FROM current_x5_project ORDER BY 1") == [
        ("farmers",),
        ("fish",),
    ]


def test_missing_once_then_back_resets_the_counter(tmp_path):
    st = Staging(tmp_path)
    both = [_project("fish", "Рыба", 1, "T1"), _project("farmers", "Фермеры", 1, "T1")]
    _upsert(st, both, [1], "T1")
    _upsert(st, [_project("fish", "Рыба", 2, "T2")], [2], "T2")
    _upsert(
        st, [_project("fish", "Рыба", 3, "T3"), _project("farmers", "Фермеры", 3, "T3")], [3], "T3"
    )
    _upsert(st, [_project("fish", "Рыба", 4, "T4")], [4], "T4")
    assert st.rows(
        "SELECT removed_at, missing_count FROM source_record WHERE natural_key = 'farmers'"
    ) == [(None, 1)]


def test_same_input_twice_leaves_content_hash(tmp_path):
    st = Staging(tmp_path)
    records = [_project("fish", "Рыба", 1, "T1"), _project("farmers", "Фермеры", 1, "T1")]
    _upsert(st, records, [1], "T1")
    first = st.content_hash()
    _upsert(st, records, [1], "T1")
    assert st.content_hash() == first
