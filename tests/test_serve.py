"""Serving: download the latest release, check SHA-256, switch on a new release."""

import gzip
import hashlib
import json

import httpx
import pytest

from public_good.build import DB_ASSET, DB_FILE, MANIFEST
from public_good.serve import VERIFIED, ReleaseDatabase, ServeError

REPO = "owner/public-good-api"


class FakeGitHub:
    """Release downloads served from memory, through an httpx mock transport."""

    def __init__(self) -> None:
        self.latest: str | None = None
        self.assets: dict[str, dict[str, bytes]] = {}
        self.requests: list[str] = []

    def publish(self, tag: str, db_bytes: bytes, corrupt: bool = False) -> None:
        gz = gzip.compress(db_bytes, mtime=0)
        manifest = {
            "dataset_version": tag.removeprefix("data-"),
            "content_sha256": hashlib.sha256(tag.encode()).hexdigest(),
            "files": {
                DB_ASSET: {"sha256": hashlib.sha256(gz).hexdigest()},
                DB_FILE: {"sha256": hashlib.sha256(db_bytes).hexdigest()},
            },
        }
        self.assets[tag] = {
            MANIFEST: json.dumps(manifest).encode(),
            DB_ASSET: gz + (b"x" if corrupt else b""),
        }
        self.latest = tag

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append(path)
        if path == f"/{REPO}/releases/latest":
            if self.latest is None:
                return httpx.Response(404)
            loc = f"https://github.com/{REPO}/releases/tag/{self.latest}"
            return httpx.Response(302, headers={"location": loc})
        prefix = f"/{REPO}/releases/download/"
        if path.startswith(prefix):
            tag, name = path.removeprefix(prefix).split("/", 1)
            body = self.assets.get(tag, {}).get(name)
            return httpx.Response(200, content=body) if body else httpx.Response(404)
        return httpx.Response(404)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def db_bytes(built_release):
    return (built_release[1] / DB_FILE).read_bytes()


def test_start_downloads_verifies_and_switches(tmp_path, db_bytes):
    gh = FakeGitHub()
    gh.publish("data-2026.12.05", db_bytes)
    source = ReleaseDatabase(REPO, tmp_path, interval=3600, client_factory=gh.client,
                             log=lambda _: None)  # fmt: skip
    source.start()
    try:
        assert source.tag == "data-2026.12.05"
        assert source.get().version == "2026.12.05"
        assert (tmp_path / "data-2026.12.05" / VERIFIED).exists()
        assert not (tmp_path / "data-2026.12.05" / DB_ASSET).exists()

        assert source.check() is False  # same release: nothing downloaded
        downloads = [r for r in gh.requests if "/download/" in r]
        assert len(downloads) == 2

        old = source.get()
        gh.publish("data-2026.12.06", db_bytes)
        assert source.check() is True
        assert source.tag == "data-2026.12.06"
        assert source.get() is not old
        assert old._closed

        gh.publish("data-2026.12.07", db_bytes, corrupt=True)
        with pytest.raises(ServeError, match="does not match manifest"):
            source.check()
        assert source.tag == "data-2026.12.06"  # the current release keeps serving
    finally:
        source.stop()


def test_start_falls_back_to_a_verified_local_copy(tmp_path, db_bytes):
    gh = FakeGitHub()
    gh.publish("data-2026.12.05", db_bytes)
    first = ReleaseDatabase(REPO, tmp_path, client_factory=gh.client, log=lambda _: None)
    first.start()
    first.stop()

    offline = FakeGitHub()  # no release reachable
    second = ReleaseDatabase(REPO, tmp_path, client_factory=offline.client, log=lambda _: None)
    second.start()
    try:
        assert second.tag == "data-2026.12.05"
    finally:
        second.stop()


def test_start_without_any_release_fails(tmp_path):
    source = ReleaseDatabase(REPO, tmp_path, client_factory=FakeGitHub().client,
                             log=lambda _: None)  # fmt: skip
    with pytest.raises(ServeError):
        source.start()
