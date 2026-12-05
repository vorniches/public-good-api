"""Scheduled operation (phase 7) without network: fetches are simulated with stored pages
and GitHub calls are replaced. Two consecutive runs: one with no source change publishes
nothing, one with a change publishes a release whose CHANGES.md shows the change."""

import json
import shutil
from datetime import date

import pytest
from conftest import FIXTURES, FakeStore, put_tochno, put_web

from public_good import pipeline, update
from public_good.build import DB_FILE, build
from public_good.parsers import BlobNotLocal
from public_good.update import FetchOutcome, due_sources, run_update

PRESS_URL = "https://esg.x5.ru/page-data/ru/news/page/1/page-data.json"


def test_due_sources_follow_the_schedule():
    assert due_sources(date(2026, 12, 7)) == ["x5-navigator", "x5-press", "fund", "tochno"]
    assert due_sources(date(2026, 12, 8)) == ["x5-press", "fund"]


@pytest.fixture
def pipeline_env(tmp_path, monkeypatch):
    """A data directory with one published release and fakes for fetch and GitHub."""
    store = FakeStore(tmp_path / "data")
    put_tochno(store)
    put_web(store)
    pipeline.run(list(pipeline.ORDER), store.data_dir, log=lambda _: None)
    released = tmp_path / "released"
    build(store.data_dir, released, "2026.12.05", log=lambda _: None)

    calls = {"published": [], "state_saved": 0, "previous": released}

    def fetch_previous(repo, dest):
        prev = calls["previous"]
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy(prev / DB_FILE, dest / DB_FILE)
        return json.loads((prev / "manifest.json").read_text()), dest / DB_FILE

    def publish(build_dir, data_dir, repo, log=print):
        calls["published"].append(build_dir)
        calls["previous"] = build_dir  # the new release becomes the latest
        return "data-" + build_dir.name

    def save_state(data_dir, out_dir, repo, log=print):
        calls["state_saved"] += 1

    monkeypatch.setattr(update.rel, "fetch_previous", fetch_previous)
    monkeypatch.setattr(update.rel, "released_versions", lambda repo: {"2026.12.05"})
    monkeypatch.setattr(update.rel, "publish", publish)
    monkeypatch.setattr(update.rel, "verify_latest", lambda repo, manifest: "ok")
    monkeypatch.setattr(update, "save_state", save_state)
    # The release golden facts need the real data; the other checks run as they are.
    golden = tmp_path / "golden.yaml"
    golden.write_text("facts: []\n", encoding="utf-8")
    real_validate = update.validate
    monkeypatch.setattr(
        update, "validate", lambda b, d, p: real_validate(b, d, p, golden_file=golden)
    )

    def fake_fetch(press_body: bytes, fetched_at: str):
        def fetch_targets(data_dir, names, log=print, client_factory=None):
            put_web(store, fetched_at)
            store.put("x5_press", PRESS_URL, press_body, fetched_at)
            return FetchOutcome("run-" + fetched_at, crashed=[])

        return fetch_targets

    yield store, calls, fake_fetch, monkeypatch
    store.close()


def _run(store):
    return run_update(store.data_dir, ["x5-press", "fund"], "owner/repo", publish=True,
                      log=lambda _: None, today=date(2026, 12, 6))  # fmt: skip


def test_two_runs_unchanged_then_changed(pipeline_env):
    store, calls, fake_fetch, monkeypatch = pipeline_env
    press = (FIXTURES / "x5_press/page-1.json").read_bytes()

    # Run 1: the sources answer with the same content.
    monkeypatch.setattr(update, "fetch_targets", fake_fetch(press, "2026-12-06T03:00:00Z"))
    first = _run(store)
    assert first.decision == "unchanged"
    assert first.content_sha256 == first.previous_sha256
    assert calls["published"] == []
    assert calls["state_saved"] == 1

    # Run 2: one press release changed its title.
    data = json.loads(press)
    item = data["result"]["pageContext"]["articles"]["results"][0]
    item["titleRu"] += " (обновлено)"
    changed = json.dumps(data, ensure_ascii=False).encode()
    monkeypatch.setattr(update, "fetch_targets", fake_fetch(changed, "2026-12-07T03:00:00Z"))
    second = _run(store)
    assert second.decision == "published", second.failed_checks
    assert second.version == "2026.12.06"
    assert second.content_sha256 != second.previous_sha256
    assert [p.name for p in calls["published"]] == ["2026.12.06"]
    assert calls["state_saved"] == 2
    changes = (calls["published"][0] / "CHANGES.md").read_text(encoding="utf-8")
    assert "| Пресс-центр X5 (esg.x5.ru), пресс-релизы | 0 | 1 | 0 |" in changes
    assert f"- Изменено: `{item['id']}`" in changes
    assert "Навигатор" not in changes  # nothing else changed


def test_failed_validation_publishes_nothing_and_saves_no_state(pipeline_env):
    store, calls, fake_fetch, monkeypatch = pipeline_env
    data = json.loads((FIXTURES / "x5_press/page-1.json").read_bytes())
    data["result"]["pageContext"]["articles"]["results"][0]["titleRu"] += " (новое)"
    monkeypatch.setattr(
        update, "fetch_targets",
        fake_fetch(json.dumps(data, ensure_ascii=False).encode(), "2026-12-06T03:00:00Z"),
    )  # fmt: skip
    monkeypatch.setattr(
        update, "validate",
        lambda *a, **k: type("V", (), {"passed": False, "checks": []})(),
    )  # fmt: skip
    result = _run(store)
    assert result.decision == "validation_failed"
    assert calls["published"] == [] and calls["state_saved"] == 0


def test_crashed_source_is_not_parsed(pipeline_env):
    store, calls, _, monkeypatch = pipeline_env
    parsed = []
    real_run = pipeline.run

    def spy(targets, data_dir, log=print, keep_unchanged_missing=False):
        parsed.append(list(targets))
        return real_run(targets, data_dir, log, keep_unchanged_missing)

    monkeypatch.setattr(update.pipeline, "run", spy)
    monkeypatch.setattr(
        update, "fetch_targets",
        lambda data_dir, names, log=print, client_factory=None: FetchOutcome("r", crashed=["fund"]),
    )  # fmt: skip
    result = _run(store)
    assert parsed == [["x5-press"]]
    assert result.decision == "unchanged"


def test_unchanged_file_missing_after_restore_keeps_staged_records(pipeline_env):
    """The state archive leaves out the pres_grants archive; a later HEAD finds it
    unchanged. The parse keeps the staged grants instead of failing."""
    store, *_ = pipeline_env
    db = store.store.db
    url, sha, path = db.execute(
        "SELECT url, content_sha256, storage_path FROM snapshot "
        "WHERE source_id = 'tochno_pres_grants' AND url LIKE '%.zip'"
    ).fetchone()
    (store.data_dir / path).unlink()
    shutil.rmtree(store.data_dir / "extracted", ignore_errors=True)
    db.execute(
        """INSERT INTO snapshot (source_id, url, method, fetched_at, http_status,
                                 content_sha256, storage_path, reuse_basis)
           VALUES ('tochno_pres_grants', ?, 'HEAD', '2026-12-07T03:00:00Z', 200, ?, ?,
                   'head_unchanged')""",
        (url, sha, path),
    )
    db.commit()
    with pytest.raises(BlobNotLocal):
        pipeline.run(["tochno"], store.data_dir, log=lambda _: None)
    _, _, notes = pipeline.run(
        ["tochno"], store.data_dir, log=lambda _: None, keep_unchanged_missing=True
    )
    assert any("staged records kept" in n for n in notes)

    # A changed file that is not on disk still fails: it must be fetched in full.
    db.execute(
        """INSERT INTO snapshot (source_id, url, method, fetched_at, http_status,
                                 content_sha256, storage_path)
           VALUES ('tochno_pres_grants', ?, 'GET', '2026-12-08T03:00:00Z', 200, ?, ?)""",
        (url, "0" * 64, "blobs/sha256/00/" + "0" * 64),
    )
    db.commit()
    with pytest.raises(BlobNotLocal):
        pipeline.run(["tochno"], store.data_dir, log=lambda _: None, keep_unchanged_missing=True)
