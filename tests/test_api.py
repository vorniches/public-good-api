"""REST and MCP over the published database (session 4, phases 5 and 6).

Contract tests run on a release built from the stored fixtures. The acceptance examples
of master plan section 2 run on the real release database when it is on disk
(data/build/<version>/public-good.sqlite, or PG_RELEASE_DB); otherwise they are skipped.
"""

import asyncio
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openapi_spec_validator import validate as validate_openapi

from public_good import queries as q
from public_good.api import StaticDatabase, create_app, openapi_document
from public_good.build import DB_FILE, OPENAPI
from public_good.mcp_server import CAVEAT_TEXT, build_server

PROVENANCE = {"source_id", "source_name", "source_url", "period", "fetched_at"}
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
    "mcp-protocol-version": "2025-06-18",
}


def real_db() -> Path | None:
    env = os.environ.get("PG_RELEASE_DB")
    if env:
        return Path(env)
    builds = sorted(Path("data/build").glob(f"*/{DB_FILE}"))
    return builds[-1] if builds else None


@pytest.fixture(scope="module")
def client(built_release):
    _, out = built_release
    with TestClient(create_app(StaticDatabase(out / DB_FILE))) as c:
        yield c


@pytest.fixture(scope="module")
def real():
    path = real_db()
    if path is None or not path.exists():
        pytest.skip("no release database on disk")
    source = StaticDatabase(path)
    with TestClient(create_app(source)) as c:
        yield source.db, c


def records(obj):
    """Every dict in a response that carries a source (has `source_id`)."""
    if isinstance(obj, dict):
        if "source_id" in obj and "fetched_at" in obj:
            yield obj
        for v in obj.values():
            yield from records(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from records(v)


def assert_provenance(body: dict) -> int:
    n = 0
    for rec in records(body):
        assert rec.keys() >= PROVENANCE, rec
        assert rec["source_url"], rec
        n += 1
    assert body["caveats"] == q.CAVEATS
    return n


# OpenAPI ------------------------------------------------------------------------------


def test_openapi_document_validates_and_is_published_with_the_build(built_release):
    doc = openapi_document()
    validate_openapi(doc)
    assert doc["openapi"].startswith("3.1")
    paths = set(doc["paths"])
    assert {
        "/v1/territories", "/v1/territories/{id}", "/v1/programs", "/v1/programs/{id}",
        "/v1/organizations", "/v1/organizations/{id}", "/v1/grants", "/v1/documents",
        "/v1/indicators", "/v1/observations", "/v1/compare/territories", "/v1/meta",
    } <= paths  # fmt: skip
    assert all(p.startswith("/v1/") for p in paths)
    assert all(set(ops) == {"get"} for ops in doc["paths"].values())  # read-only
    assert "Отсутствие записи" in doc["info"]["description"]
    _, out = built_release
    published = json.loads((out / OPENAPI).read_text(encoding="utf-8"))
    assert published == json.loads(json.dumps(doc))
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert OPENAPI in manifest["files"]


# Contract ------------------------------------------------------------------------------

ROUTES = [
    ("/v1/territories", {"kind": "region", "limit": 5}),
    ("/v1/territories", {"q": "тыва"}),
    ("/v1/territories/r-93000000", {}),
    ("/v1/territories/Республика Тыва", {}),
    ("/v1/territories/s-01701000001", {}),
    ("/v1/programs", {}),
    ("/v1/programs/foodsharing", {}),
    ("/v1/programs/Фудшеринг", {}),
    ("/v1/organizations", {"inn": "9722063172"}),
    ("/v1/organizations", {"q": "Организация", "limit": 3}),
    ("/v1/organizations", {"territory": "Москва", "topic": "Ясные"}),
    ("/v1/organizations/9722063172", {}),
    ("/v1/organizations/inn-9722063172", {"include_candidates": "true"}),
    ("/v1/grants", {"inn": "9722063172"}),
    ("/v1/grants", {"territory": "r-45000000", "year": 2026, "contest": "первый"}),
    ("/v1/documents", {"kind": "press_release", "limit": 3}),
    ("/v1/documents", {"program": "foodsharing"}),
    ("/v1/documents", {"from": "2026-01-01", "to": "2026-12-31", "q": "Выручаем"}),
    ("/v1/documents/fund-news-vyruchaem-vmeste-28-30-maya-itogi", {}),
    ("/v1/indicators", {}),
    ("/v1/observations", {"indicator": "poverty_share", "territory": "r-93000000"}),
    ("/v1/compare/territories", {"ids": "r-93000000,Москва"}),
    ("/v1/compare/territories", {"ids": "r-93000000", "indicators": "poverty_share", "year": 2024}),
    ("/v1/search", {"q": "Выручаем"}),
    ("/v1/search", {"q": "Тыва", "types": "territory,program"}),
    ("/v1/meta", {}),
]  # fmt: skip


@pytest.mark.parametrize(("path", "params"), ROUTES)
def test_route_returns_records_with_provenance(client, path, params):
    resp = client.get(path, params=params)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert_provenance(body)
    if "items" in body:
        assert body["total"] >= len(body["items"])


def test_every_list_route_is_covered():
    doc = openapi_document()
    covered = {p for p, _ in ROUTES}
    for path in doc["paths"]:
        if "{" not in path:
            assert path in covered, path


def test_pagination_by_cursor(client):
    first = client.get("/v1/territories", params={"kind": "region", "limit": 10}).json()
    assert first["next_cursor"]
    second = client.get(
        "/v1/territories", params={"kind": "region", "limit": 10, "cursor": first["next_cursor"]}
    ).json()
    ids = [t["id"] for t in first["items"] + second["items"]]
    assert len(ids) == len(set(ids)) == 20
    everything = client.get("/v1/territories", params={"kind": "region", "limit": 500}).json()
    assert [t["id"] for t in everything["items"][:20]] == ids
    assert everything["next_cursor"] is None


def test_errors_say_no_record_found(client):
    resp = client.get("/v1/territories/nowhere")
    assert resp.status_code == 404
    assert "Запись не найдена" in resp.json()["detail"]
    assert resp.json()["caveats"] == q.CAVEATS
    resp = client.get("/v1/grants", params={"cursor": "bm9wZQ"})
    assert resp.status_code == 400
    empty = client.get("/v1/grants", params={"inn": "0000000000"}).json()
    assert empty["total"] == 0 and empty["items"] == []
    assert "не означает" in empty["note"]


def test_cursor_from_another_dataset_is_refused(client, built_release, tmp_path):
    other = q.Database(built_release[1] / DB_FILE, manifest={"content_sha256": "f" * 64})
    cursor = q.encode_cursor(other, 10)
    resp = client.get("/v1/territories", params={"cursor": cursor})
    assert resp.status_code == 400
    assert "другой версии" in resp.json()["detail"]


def test_examples_on_the_fixture_release(client):
    tyva = client.get("/v1/territories/r-93000000").json()
    poverty = [i for i in tyva["indicators"] if i["indicator_id"] == "poverty_share"]
    assert poverty[0]["value"] == 20.0
    assert poverty[0]["period"] == {"start": "2024-01-01", "end": "2024-12-31"}
    assert poverty[0]["source_url"] == "https://tochno.st/datasets/regions_collection"

    food = client.get("/v1/programs/foodsharing").json()
    assert len(food["presence"]["present"]) == 7
    claim = food["presence"]["present"][0]
    assert claim["source_url"] == "https://x5region.ru/foodsharing"
    assert claim["period"] == {"start": "2025-01-01", "end": "2025-12-31"}

    grants = client.get("/v1/grants", params={"inn": "9722063172"}).json()
    assert [g["req_num"] for g in grants["items"]] == ["26-1-010620"]  # winners only
    assert grants["items"][0]["winner"] is True

    doc = client.get("/v1/documents/fund-news-vyruchaem-vmeste-28-30-maya-itogi").json()
    link = doc["links"][0]
    assert link["link_type"] == "results_of"
    assert link["entity_b_id"] == "fund-news-vyruchaem-vmeste-28-30-maya"
    assert {"basis", "confidence"} <= link.keys()


def test_candidates_only_on_request(built_release):
    db = q.Database(built_release[1] / DB_FILE)
    with db.connect() as con:
        con_rows = con.execute(
            "SELECT document_id FROM mention WHERE confidence = 'candidate'"
        ).fetchall()
    for (doc_id,) in con_rows:
        default = q.get_document(db, doc_id)
        assert all(m["confidence"] != "candidate" for m in default["mentions"])
        full = q.get_document(db, doc_id, include_candidates=True)
        assert any(m["confidence"] == "candidate" for m in full["mentions"])


# MCP -----------------------------------------------------------------------------------

TOOL_NAMES = {
    "search", "get_territory_profile", "get_program_coverage", "find_organizations",
    "list_grants", "compare_territories", "get_document", "get_sources_and_freshness",
}  # fmt: skip

# The same question to both interfaces: (REST path, params, MCP tool, arguments).
SAME_QUESTIONS = [
    ("/v1/territories/r-93000000", {}, "get_territory_profile", {"territory": "r-93000000"}),
    ("/v1/programs/foodsharing", {}, "get_program_coverage", {"program": "Фудшеринг"}),
    ("/v1/grants", {"inn": "9722063172", "limit": 20}, "list_grants", {"inn": "9722063172"}),
    ("/v1/organizations", {"territory": "Москва", "topic": "Ясные", "limit": 20},
     "find_organizations", {"territory": "Москва", "topic": "Ясные"}),
    ("/v1/compare/territories", {"ids": "r-93000000,Москва"}, "compare_territories",
     {"territories": ["r-93000000", "Москва"]}),
    ("/v1/documents/fund-news-vyruchaem-vmeste-28-30-maya-itogi", {}, "get_document",
     {"id": "fund-news-vyruchaem-vmeste-28-30-maya-itogi"}),
    ("/v1/search", {"q": "Выручаем"}, "search", {"query": "Выручаем"}),
    ("/v1/meta", {}, "get_sources_and_freshness", {}),
]  # fmt: skip


def _rpc(client, method, params, id_=1):
    resp = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params},
        headers=MCP_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["result"]


def test_mcp_lists_tools_with_both_caveats(client):
    _rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "test", "version": "0"}})  # fmt: skip
    tools = _rpc(client, "tools/list", {})["tools"]
    assert {t["name"] for t in tools} == TOOL_NAMES
    for tool in tools:
        assert CAVEAT_TEXT in tool["description"]
        assert "не означает отсутствия деятельности" in tool["description"]
        assert "не означает реализованный проект" in tool["description"]
        assert tool["annotations"]["readOnlyHint"] is True


@pytest.mark.parametrize(("path", "params", "tool", "arguments"), SAME_QUESTIONS)
def test_mcp_over_http_gives_the_same_answer_as_rest(client, path, params, tool, arguments):
    rest = client.get(path, params=params).json()
    result = _rpc(client, "tools/call", {"name": tool, "arguments": arguments})
    assert not result.get("isError"), result
    answer = result["structuredContent"]
    assert answer == rest
    assert answer["caveats"] == q.CAVEATS
    assert_provenance(answer)


def test_mcp_in_process_client(built_release):
    from mcp import Client

    db = q.Database(built_release[1] / DB_FILE)
    server = build_server(lambda: db)

    async def run():
        async with Client(server) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            res = await c.call_tool("get_territory_profile", {"territory": "Республика Тыва"})
            missing = await c.call_tool("get_document", {"id": "nope"})
            return names, res, missing

    names, res, missing = asyncio.run(run())
    assert names == TOOL_NAMES
    assert res.structured_content == q.get_territory(db, "r-93000000")
    assert missing.is_error
    assert "Запись не найдена" in missing.content[0].text


def test_mcp_stdio_command(built_release):
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command="uv",
        args=["run", "public-good", "mcp", "--db", str(built_release[1] / DB_FILE)],
    )

    async def run():
        async with Client(params) as c:
            res = await c.call_tool("list_grants", {"inn": "9722063172"})
            return res.structured_content

    answer = asyncio.run(run())
    assert [g["req_num"] for g in answer["items"]] == ["26-1-010620"]


# Acceptance on the real release (master plan, section 10, phases 5 and 6) ------------


def test_real_foodsharing_coverage(real):
    db, client = real
    body = client.get("/v1/programs/foodsharing").json()
    regions = sorted(c["territory_name"] for c in body["presence"]["present"])
    assert len(regions) == 7
    assert all(c["source_url"] == "https://x5region.ru/foodsharing"
               for c in body["presence"]["present"])  # fmt: skip
    assert body["documents"]["by_source"]["x5_press"] > 0
    assert body["documents"]["by_source"]["fund"] > 0
    assert any(d["url"].startswith("https://esg.x5.ru") for d in body["documents"]["items"])
    mcp = q.get_program_coverage(db, "Фудшеринг")
    assert sorted(c["territory_name"] for c in mcp["presence"]["present"]) == regions


def test_real_fund_grant_by_inn(real):
    _, client = real
    body = client.get("/v1/grants", params={"inn": "9722063172"}).json()
    grant = next(g for g in body["items"] if g["req_num"] == "26-1-010620")
    assert grant["money_req_grant"] == 990000.0
    assert grant["source_url"] == "https://tochno.st/datasets/pres_grants"
    assert all(g["req_num"] != "25-2-008417" for g in body["items"])  # the losing application
    org = client.get("/v1/organizations/9722063172").json()
    assert any(link["entity_b_id"] == "yasnye-retsepty" for link in org["links"])


def test_real_tyva_profile(real):
    _, client = real
    body = client.get("/v1/territories/Республика Тыва").json()
    assert body["territory"]["id"] == "r-93000000"
    poverty = next(i for i in body["indicators"] if i["indicator_id"] == "poverty_share")
    assert (poverty["value"], poverty["period"]["start"]) == (20.0, "2024-01-01")
    assert len(body["programs"]["present"]) == 11
    assert len(body["programs"]["absent"]) == 5
    assert body["grants"]["winning_applications"] == 63


def test_real_compare_matches_master_plan(real):
    _, client = real
    body = client.get(
        "/v1/compare/territories",
        params={"ids": "Республика Тыва,Курская область,Рязанская область"},
    ).json()
    by_name = {t["territory"]["name"]: t for t in body["territories"]}
    kursk = by_name["Курская область"]
    assert (len(kursk["programs"]["present"]), len(kursk["programs"]["absent"])) == (11, 5)
    assert kursk["grants"]["winning_applications"] == 229
    poverty = next(i for i in kursk["indicators"] if i["indicator_id"] == "poverty_share")
    assert poverty["value"] == 6.3
