"""Public pages, Markdown mirrors and discovery documents (site.py)."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from public_good import site
from public_good.api import StaticDatabase, create_app
from public_good.build import DB_FILE


@pytest.fixture(scope="module")
def client(built_release):
    _, out = built_release
    with TestClient(create_app(StaticDatabase(out / DB_FILE))) as c:
        yield c


def text_of(html: str) -> str:
    main = re.search(r"<main>(.*)</main>", html, re.S).group(1)
    return re.sub(r"<[^>]+>", "", main).strip()


@pytest.mark.parametrize("page", site.PAGES, ids=lambda p: p.path)
def test_page_html_and_markdown_agree(client, page):
    r = client.get(page.path, headers={"Accept": "text/html"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["vary"] == "Accept"
    assert f'<{page.md_path}>; rel="alternate"; type="text/markdown"' in r.headers["link"]
    html = r.text
    assert '<html lang="ru">' in html
    assert f'<link rel="canonical" href="{site.BASE_URL}{page.path}">' in html
    assert 'property="og:image"' in html and 'property="og:type"' in html
    assert len(re.findall(r"<h1>", html)) == 1
    assert len(text_of(html)) >= 500  # readable without JavaScript

    md = client.get(page.md_path)
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    assert md.text == page.markdown_document()
    assert md.text.startswith("---\ntitle: ")

    negotiated = client.get(page.path, headers={"Accept": "text/markdown"})
    assert negotiated.headers["content-type"].startswith("text/markdown")
    assert negotiated.text == md.text


def test_root_still_answers_json_when_asked(client):
    r = client.get("/", headers={"Accept": "application/json"})
    assert r.status_code == 200
    body = r.json()
    assert body["mcp"] == "/mcp" and body["openapi"] == "/openapi.json"
    assert (
        client.get("/", headers={"Accept": "*/*"}).headers["content-type"].startswith("text/html")
    )


def test_head_is_supported(client):
    for path in ["/", "/llms.txt", "/.well-known/api-catalog", "/.well-known/ard.json"]:
        assert client.head(path).status_code == 200, path


def test_home_json_ld(client):
    html = client.get("/").text
    raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
    graph = json.loads(raw)["@graph"]
    api = next(n for n in graph if n["@type"] == "WebAPI")
    assert api["offers"]["price"] == "0" and api["isAccessibleForFree"] is True
    assert api["documentation"] == f"{site.BASE_URL}/docs"


def test_llms_txt(client):
    r = client.get("/llms.txt")
    assert r.status_code == 200
    assert r.text.startswith("# Public Good API\n\n> ")
    assert "## Когда использовать (when to use)" in r.text
    assert "## Когда не использовать (when not to use)" in r.text
    for tool in site.MCP_TOOLS:
        assert f"`{tool}`" in r.text
    # Every link on this host resolves.
    for url in re.findall(r"\]\((https?://[^)]+)\)", r.text):
        if url.startswith(site.BASE_URL):
            path = url[len(site.BASE_URL) :]
            assert client.get(path).status_code == 200, url


def test_robots_and_sitemap(client):
    robots = client.get("/robots.txt").text
    assert f"Sitemap: {site.BASE_URL}/sitemap.xml" in robots
    assert "Disallow" not in robots
    sitemap = client.get("/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml")
    for page in site.PAGES:
        assert f"<loc>{site.BASE_URL}{page.path}</loc>" in sitemap.text


def test_api_catalog_rfc9727(client):
    for method in (client.get, client.head):
        r = method("/.well-known/api-catalog")
        assert r.status_code == 200
        assert r.headers["content-type"] == (
            'application/linkset+json; profile="https://www.rfc-editor.org/info/rfc9727"'
        )
        assert 'rel="api-catalog"' in r.headers["link"]
    linkset = client.get("/.well-known/api-catalog").json()["linkset"]
    assert linkset[0]["anchor"] == f"{site.BASE_URL}/.well-known/api-catalog"
    api = linkset[1]
    assert api["service-desc"][0]["href"] == f"{site.BASE_URL}/openapi.json"
    assert client.get("/openapi.json").status_code == 200


def test_ard_catalog_and_server_card(client):
    entries = client.get("/.well-known/ard.json").json()["entries"]
    assert {e["type"] for e in entries} == {
        "application/mcp-server-card+json",
        site.OPENAPI_TYPE,
    }
    for e in entries:
        assert e["identifier"].startswith("urn:air:api.grm.sh:")
        assert e["displayName"] and e["url"].startswith(site.BASE_URL)
        assert 2 <= len(e["representativeQueries"]) <= 5

    r = client.get("/mcp/server-card")
    assert r.headers["content-type"] == "application/mcp-server-card+json"
    card = r.json()
    assert card["$schema"] == site.SERVER_CARD_SCHEMA
    assert re.fullmatch(r"[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+", card["name"])
    assert 1 <= len(card["description"]) <= 100
    assert card["remotes"] == [{"type": "streamable-http", "url": f"{site.BASE_URL}/mcp"}]


def test_mcp_still_answers_next_to_server_card(client):
    r = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={
            "Accept": "application/json, text/event-stream",
            "mcp-protocol-version": "2025-06-18",
        },
    )
    assert r.status_code == 200
    names = [t["name"] for t in r.json()["result"]["tools"]]
    assert names == list(site.MCP_TOOLS)


def test_unknown_paths_get_markdown_404(client):
    for path in ["/nope", "/about/x"]:
        r = client.get(path)
        assert r.status_code == 404, path
        assert r.headers["content-type"].startswith("text/markdown")
        assert "/llms.txt" in r.text
    r = client.get("/v1/nope")
    assert r.status_code == 404 and r.json()["openapi"] == "/openapi.json"
    # Known /v1 routes keep their JSON errors.
    r = client.get("/v1/territories/does-not-exist")
    assert r.status_code == 404 and r.headers["content-type"] == "application/json"


def test_markdown_renderer_escapes_and_links():
    out = site.markdown_to_html("# T <x>\n\nA [b](/c) `d<e>` **f**\n\n- one\n  two\n- three")
    assert "<h1>T &lt;x&gt;</h1>" in out
    assert '<a href="/c">b</a>' in out and "<code>d&lt;e&gt;</code>" in out
    assert "<strong>f</strong>" in out
    assert "<ul><li>one two</li><li>three</li></ul>" in out
