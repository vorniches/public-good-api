import csv
import hashlib
import io
import zipfile
from pathlib import Path

import duckdb
import pytest

from public_good.snapshots import SnapshotStore
from public_good.sources import SOURCES
from public_good.sources.tochno import DATASET_URL, choose_file, file_links
from public_good.staging import KINDS

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_text():
    def read(relative: str) -> str:
        return (FIXTURES / relative).read_text(encoding="utf-8")

    return read


def read_csv(relative: str) -> list[dict[str, str]]:
    with (FIXTURES / relative).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class FakeStore:
    """A data directory with state.db and blobs, filled with given bodies (no network)."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.store = SnapshotStore(data_dir)
        self.store.seed_sources(SOURCES)

    def put(
        self, source_id: str, url: str, body: bytes, fetched_at: str = "2026-12-05T12:00:00Z"
    ) -> int:
        sha = hashlib.sha256(body).hexdigest()
        path = self.store.blob_path(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        cur = self.store.db.execute(
            """INSERT INTO snapshot (source_id, url, method, fetched_at, http_status,
                                     content_sha256, storage_path)
               VALUES (?, ?, 'GET', ?, 200, ?, ?)""",
            (source_id, url, fetched_at, sha, self.store.relative(path)),
        )
        self.store.db.commit()
        return cur.lastrowid

    def close(self) -> None:
        self.store.close()


@pytest.fixture
def fake_store(tmp_path):
    store = FakeStore(tmp_path / "data")
    yield store
    store.close()


def _parquet(sql: str) -> bytes:
    con = duckdb.connect()
    target = Path(con.execute("SELECT current_setting('temp_directory')").fetchall()[0][0])
    target.mkdir(parents=True, exist_ok=True)
    out = target / f"fixture-{hashlib.sha256(sql.encode()).hexdigest()[:12]}.parquet"
    con.execute(f"COPY ({sql}) TO '{out}' (FORMAT parquet)")
    con.close()
    data = out.read_bytes()
    out.unlink()
    return data


def _zip(name: str, data: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(name, data)
        archive.writestr("description.pdf", b"%PDF-1.4 placeholder")
    return buf.getvalue()


def _values(rows: list[dict[str, object]], columns: list[str]) -> str:
    def lit(v: object) -> str:
        if v is None:
            return "NULL"
        if isinstance(v, bool):
            return "TRUE" if v else "FALSE"
        if isinstance(v, (int, float)):
            return repr(v)
        return "'" + str(v).replace("'", "''") + "'"

    body = ",\n".join("(" + ", ".join(lit(r[c]) for c in columns) + ")" for r in rows)
    return f"SELECT * FROM (VALUES {body}) AS t({', '.join(columns)})"


def tochno_files() -> dict[str, tuple[str, bytes]]:
    """Small data files in the shape of the four tochno.st datasets, built from fixtures.

    Returns {dataset: (file name suffix, bytes)}.
    """
    indicators = read_csv("../../curated/indicators.csv")
    objects = read_csv("tochno/rc_objects.csv")
    rc_rows = []
    for obj in objects:
        for ind in indicators:
            value = 20.0 if (obj["oktmo"], ind["id"]) == ("93000000", "poverty_share") else 1.5
            rc_rows.append(
                {
                    "section": "S",
                    "indicator_code": ind["source_code"],
                    "indicator_name": ind["source_name"],
                    "subsection": ind["breakdown"],
                    "object_name": obj["object_name"],
                    "object_level": obj["object_level"],
                    "object_oktmo": obj["oktmo"],
                    "object_okato": obj["okato"],
                    "year": 2024,
                    "indicator_value": value,
                    "indicator_unit": ind["unit"],
                    "comment": None,
                    "source": "fixture",
                    "version_date": "v20260313",
                }
            )
    rc = _parquet(_values(rc_rows, list(rc_rows[0])))

    settlement_cols = [c for c, _ in KINDS["settlement_row"].columns if c != "occurrence"]
    settlements = []
    for row in read_csv("tochno/settlement_regions.csv"):
        base = dict.fromkeys(settlement_cols, "")
        base.update(row)
        base["settlement_name"] = "Значение отсутствует"
        base["urban_type"] = "Сельское население"
        base["oktmo"] = "01000000"
        settlements.append(base)
    barnaul = dict.fromkeys(settlement_cols, "")
    barnaul.update(
        region="Алтайский край",
        region_iso_code="RU-ALT",
        federal_district="Сибирский",
        settlement_name="г. Барнаул",
        urban_type="Городское население",
        oktmo="01701000001",
        okato="01401000000",
        geo_lat="53.3479968",
        geo_lon="83.7798064",
    )
    settlements.append(barnaul)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=settlement_cols, lineterminator="\n")
    writer.writeheader()
    writer.writerows(settlements)
    settlement_zip = _zip("data_settlements_115_v20240326.csv", buf.getvalue().encode())

    mun_rows = [
        {
            "oktmo": m["oktmo"],
            "not_zato": 1,
            "region": m["region"],
            "mun_type": "Муниципальный район",
            "municipality": m["municipality"],
            "year": 2024,
            "population": 1000,
            "average_population": 1000.0,
            "deaths": 10,
            "births": 9,
            "migration": -1,
            "mortality_rate": 10.0,
            "birth_rate": 9.0,
            "migration_rate": -1.0,
        }
        for m in read_csv("tochno/municipalities.csv")
    ]
    mun_zip = _zip(
        "data_mun_demography_123_v20261126.parquet", _parquet(_values(mun_rows, list(mun_rows[0])))
    )

    grant_cols = [
        "name", "contest", "year", "direction", "date_req", "region", "org", "inn", "ogrn",
        "implem_start", "implem_end", "winner", "rate", "money_req_grant", "cofunding",
        "total_money", "description", "goal", "tasks", "soc_signif", "pj_geo",
        "target_groups", "address", "web_site", "req_num", "link", "okato", "oktmo", "level",
    ]  # fmt: skip

    def grant(req_num, region, oktmo, okato, inn, winner, name="Проект", money=100000.0):
        return {
            "name": name, "contest": "Первый конкурс 2026", "year": 2026,
            "direction": "Социальное обслуживание", "date_req": "2025-10-15", "region": region,
            "org": f"Организация {inn}", "inn": inn, "ogrn": "1" + inn, "implem_start": None,
            "implem_end": None, "winner": winner, "rate": 50.0, "money_req_grant": money,
            "cofunding": 0.0, "total_money": money, "description": "текст заявки",
            "goal": "цель", "tasks": "задачи", "soc_signif": "значимость", "pj_geo": region,
            "target_groups": "группы", "address": "адрес", "web_site": None,
            "req_num": req_num, "link": f"https://example.invalid/{req_num}", "okato": okato,
            "oktmo": oktmo, "level": "регион",
        }  # fmt: skip

    grants = [
        grant(f"26-1-{i:06d}", r["region"], r["oktmo"], r["okato"], f"77{i:08d}", True)
        for i, r in enumerate(read_csv("tochno/grant_regions.csv"))
    ]
    grants += [
        grant("26-1-010620", "Москва", "45000000", "45000000", "9722063172", True,
              "Ясные рецепты", 990000.0),
        grant("25-2-008417", "Москва", "45000000", "45000000", "9722063172", False),
        grant("26-2-000001", "Москва", "45000000", "45000000", "7700000001", None),
    ]  # fmt: skip
    grant_sql = _values(grants, grant_cols)
    grant_sql = (
        f"SELECT * REPLACE (CAST(date_req AS DATE) AS date_req, "
        f"CAST(implem_start AS DATE) AS implem_start, CAST(implem_end AS DATE) AS implem_end) "
        f"FROM ({grant_sql})"
    )
    grants_zip = _zip("data_pres_grants_114.parquet", _parquet(grant_sql))

    return {
        "regions_collection": rc,
        "settlements": settlement_zip,
        "mun_demography": mun_zip,
        "pres_grants": grants_zip,
    }


def put_tochno(store: FakeStore, fetched_at: str = "2026-12-05T12:00:00Z") -> None:
    files = tochno_files()
    for dataset, body in files.items():
        md = (FIXTURES / "tochno" / f"{dataset}.md").read_bytes()
        source_id = f"tochno_{dataset}"
        store.put(source_id, DATASET_URL.format(name=dataset), md, fetched_at)
        url = choose_file(file_links(md.decode("utf-8")))
        store.put(source_id, url, body, fetched_at)


def put_web(store: FakeStore, fetched_at: str = "2026-12-05T12:00:00Z") -> None:
    """X5, press center and fund pages from the stored fixtures."""
    x5 = "https://x5region.ru"
    store.put("x5_navigator", x5 + "/", (FIXTURES / "x5/index.html").read_bytes(), fetched_at)
    for slug in ("foodsharing", "safety", "communities"):
        body = (FIXTURES / f"x5/{slug}.html").read_bytes()
        store.put("x5_navigator", f"{x5}/{slug}", body, fetched_at)
    store.put(
        "x5_press",
        "https://esg.x5.ru/page-data/ru/news/page/1/page-data.json",
        (FIXTURES / "x5_press/page-1.json").read_bytes(),
        fetched_at,
    )
    fund = "https://xn--80adk2ars2a3a.xn--p1ai"
    store.put(
        "fund", fund + "/sitemap.xml", (FIXTURES / "fund/sitemap.xml").read_bytes(), fetched_at
    )
    store.put("fund", fund + "/news", (FIXTURES / "fund/news.html").read_bytes(), fetched_at)
    for name in (
        "news_otchet-oktyabr-2026",
        "news_vyruchaem-vmeste-28-30-maya",
        "news_vyruchaem-vmeste-28-30-maya-itogi",
        "news_akcija-s-health-nutrition",
        "directions_product-help",
    ):
        path = "/" + name.replace("_", "/", 1)
        body = (FIXTURES / f"fund/{name}.html").read_bytes()
        store.put("fund", fund + path, body, fetched_at)


@pytest.fixture(scope="session")
def built_release(tmp_path_factory):
    """A release build from the stored fixtures: (data dir, build dir). Built once."""
    from public_good import pipeline
    from public_good.build import build

    root = tmp_path_factory.mktemp("release")
    store = FakeStore(root / "data")
    put_tochno(store)
    put_web(store)
    store.close()
    pipeline.run(list(pipeline.ORDER), store.data_dir, log=lambda _: None)
    out = store.data_dir / "build" / "2026.12.05"
    build(store.data_dir, out, "2026.12.05", log=lambda _: None)
    return store.data_dir, out
