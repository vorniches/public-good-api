import httpx

from public_good.http import PoliteClient
from public_good.snapshots import SnapshotStore
from public_good.sources import SOURCES
from public_good.sources.fund import main_content_key


def make(tmp_path, handler):
    store = SnapshotStore(tmp_path)
    store.seed_sources(SOURCES)
    store.start_run("test")
    client = PoliteClient(
        transport=httpx.MockTransport(handler), sleep=lambda s: None, respect_robots=False
    )
    return store, client


def blobs(store):
    return sorted(p.name for p in store.blob_dir.glob("*/*"))


def test_identical_content_is_stored_once(tmp_path):
    store, client = make(tmp_path, lambda r: httpx.Response(200, text="same"))
    a = store.fetch(client, "fund", "https://example.org/a")
    b = store.fetch(client, "fund", "https://example.org/b")
    assert a.content_sha256 == b.content_sha256
    assert a.new_blob and not b.new_blob
    assert len(blobs(store)) == 1
    assert store.read(b) == b"same"
    assert a.storage_path == f"blobs/sha256/{a.content_sha256[:2]}/{a.content_sha256}"


def test_conditional_request_reuses_the_previous_body(tmp_path):
    seen = []

    def handler(request):
        seen.append(dict(request.headers))
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304, headers={"etag": '"v1"'})
        return httpx.Response(
            200,
            text="body",
            headers={"etag": '"v1"', "last-modified": "Tue, 01 Sep 2026 00:00:00 GMT"},
        )

    store, client = make(tmp_path, handler)
    first = store.fetch(client, "fund", "https://example.org/a")
    second = store.fetch(client, "fund", "https://example.org/a")
    assert second.http_status == 304 and second.reuse_basis == "not_modified"
    assert second.content_sha256 == first.content_sha256
    assert seen[1]["if-modified-since"] == "Tue, 01 Sep 2026 00:00:00 GMT"
    assert store.db.execute("SELECT COUNT(*) FROM snapshot").fetchone()[0] == 2
    assert len(blobs(store)) == 1


def test_head_first_skips_download_when_etag_matches(tmp_path):
    methods = []

    def handler(request):
        methods.append(request.method)
        return httpx.Response(
            200, text="" if request.method == "HEAD" else "zip", headers={"etag": '"e1"'}
        )

    store, client = make(tmp_path, handler)
    url = "https://storage.example.org/latest/file.zip"
    store.fetch(client, "tochno_pres_grants", url, head_first=True)
    again = store.fetch(client, "tochno_pres_grants", url, head_first=True)
    assert methods == ["GET", "HEAD"]
    assert again.method == "HEAD" and again.reuse_basis == "head_unchanged" and again.ok


def test_head_first_without_local_body(tmp_path):
    """After a state restore the large file is not on disk: an unchanged HEAD is enough,
    a changed one downloads the file in full."""
    etag = ['"e1"']
    methods = []

    def handler(request):
        methods.append((request.method, request.headers.get("if-none-match")))
        return httpx.Response(
            200, text="" if request.method == "HEAD" else "zip" + etag[0],
            headers={"etag": etag[0]},
        )  # fmt: skip

    store, client = make(tmp_path, handler)
    url = "https://storage.example.org/latest/file.zip"
    first = store.fetch(client, "tochno_pres_grants", url, head_first=True)
    (tmp_path / first.storage_path).unlink()
    again = store.fetch(client, "tochno_pres_grants", url, head_first=True)
    assert again.reuse_basis == "head_unchanged"
    assert again.content_sha256 == first.content_sha256
    etag[0] = '"e2"'
    changed = store.fetch(client, "tochno_pres_grants", url, head_first=True)
    assert changed.method == "GET" and changed.content_sha256 != first.content_sha256
    assert (tmp_path / changed.storage_path).exists()
    assert methods == [("GET", None), ("HEAD", None), ("HEAD", None), ("GET", None)]


def test_failures_are_recorded(tmp_path):
    def handler(request):
        if request.url.path == "/missing":
            return httpx.Response(404)
        raise httpx.ConnectError("down", request=request)

    store, client = make(tmp_path, handler)
    missing = store.fetch(client, "x5_navigator", "https://example.org/missing")
    down = store.fetch(client, "x5_navigator", "https://example.org/down")
    assert missing.http_status == 404 and missing.error == "HTTP 404"
    assert down.http_status is None and down.error.startswith("ConnectError")
    summary = store.run_summary()
    assert [(r["source_id"], r["snapshots"], r["failures"]) for r in summary] == [
        ("x5_navigator", 2, 2)
    ]


class BreakingStream(httpx.SyncByteStream):
    """Yields the first part of a body, then fails like a stalled connection."""

    def __init__(self, data: bytes, fail_after: int):
        self.data, self.fail_after = data, fail_after

    def __iter__(self):
        yield self.data[: self.fail_after]
        raise httpx.ReadTimeout("stalled")


def test_interrupted_download_resumes_with_range(tmp_path):
    body = b"0123456789" * 100
    headers = {"etag": '"z1"', "accept-ranges": "bytes"}
    ranges = []

    def handler(request):
        if "range" in request.headers:
            ranges.append((request.headers["range"], request.headers["if-range"]))
            start = int(request.headers["range"].removeprefix("bytes=").rstrip("-"))
            return httpx.Response(
                206,
                content=body[start:],
                headers={**headers, "content-range": f"bytes {start}-{len(body) - 1}/{len(body)}"},
            )
        return httpx.Response(200, stream=BreakingStream(body, 300), headers=headers)

    store, client = make(tmp_path, handler)
    snap = store.fetch(client, "tochno_pres_grants", "https://storage.example.org/f.zip")
    assert snap.ok
    assert store.read(snap) == body
    assert ranges == [("bytes=300-", '"z1"')]
    assert list((tmp_path / "blobs" / "tmp").iterdir()) == []


def test_interrupted_download_without_range_support_is_a_recorded_failure(tmp_path):
    def handler(request):
        return httpx.Response(200, stream=BreakingStream(b"x" * 100, 10))

    store, client = make(tmp_path, handler)
    snap = store.fetch(client, "tochno_pres_grants", "https://storage.example.org/f.zip")
    assert snap.error.startswith("ReadTimeout")
    assert list((tmp_path / "blobs" / "tmp").iterdir()) == []


def test_same_content_key_keeps_the_earlier_blob(tmp_path):
    bodies = iter(
        [
            b"<html><head><title>T</title></head><main>text<!--$--></main></html>",
            b"<html><head></head><main>text<!--$?--></main><title>T</title></html>",
            b"<html><head></head><main>new text</main></html>",
        ]
    )
    store, client = make(tmp_path, lambda request: httpx.Response(200, content=next(bodies)))
    url = "https://xn--80adk2ars2a3a.xn--p1ai/news/a"
    first = store.fetch(client, "fund", url, content_key=main_content_key)
    second = store.fetch(client, "fund", url, content_key=main_content_key)
    third = store.fetch(client, "fund", url, content_key=main_content_key)
    assert second.reuse_basis == "same_content"
    assert second.content_sha256 == first.content_sha256
    assert third.reuse_basis is None and third.content_sha256 != first.content_sha256
    assert len(blobs(store)) == 2
