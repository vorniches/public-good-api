import pytest
from conftest import read_csv

from public_good.parsers.x5_navigator import parse_chips
from public_good.sources.x5_navigator import parse_navigation
from public_good.territories import (
    Resolver,
    UnresolvedNames,
    build_spine,
    load_alias_file,
    normalize_name,
    oktmo_prefix,
)


def test_normalize_name():
    assert normalize_name("Республика Северная Осетия — Алания") == normalize_name(
        "Республика Северная Осетия-Алания"
    )
    assert normalize_name("Кабардино-Балкарская республика") == normalize_name(
        "Кабардино-Балкарская Республика"
    )
    assert normalize_name("Ханты-Мансийский автономный округ — Югра") == normalize_name(
        "ханты-мансийский  автономный округ - югра"
    )
    assert normalize_name("Орёл") == "орел"
    assert normalize_name("Красноярский край") != normalize_name("Краснодарский край")


def test_oktmo_prefix():
    assert oktmo_prefix("45000000") == "45"
    assert oktmo_prefix("71800000") == "718"


def _spine():
    settlements = [
        {
            **row,
            "settlement_name": "Значение отсутствует",
            "oktmo": "",
            "okato": "",
            "geo_lat": "",
            "geo_lon": "",
        }
        for row in read_csv("tochno/settlement_regions.csv")
    ]
    grants = [(r["region"], r["oktmo"], r["okato"]) for r in read_csv("tochno/grant_regions.csv")]
    territories, names = build_spine(
        read_csv("tochno/rc_objects.csv"),
        grants,
        settlements,
        read_csv("tochno/municipalities.csv"),
        load_alias_file(),
    )
    return {t["id"]: t for t in territories}, names


def test_alias_file_rows_are_valid():
    rows = load_alias_file()
    assert rows and all(r.note for r in rows)
    territories, _ = _spine()
    Resolver(list(territories.values()), rows)  # raises if a row points nowhere


def test_spine_regions():
    territories, _ = _spine()
    regions = {k: v for k, v in territories.items() if v["kind"] == "region"}
    assert len(regions) == 92  # 87 from regions_collection + 5 only in grants
    assert territories["r-93000000"]["name"] == "Республика Тыва"
    assert territories["r-93000000"]["iso_3166_2"] == "RU-TY"
    assert territories["r-93000000"]["parent_id"] == "fd-sibirskiy"
    # Composite regions: with and without the autonomous okrugs are separate territories.
    assert territories["r-71000000"]["name"] == "Тюменская область (без автономных округов)"
    assert territories["r-71000000-with-okrugs"]["parent_id"] == "fd-uralskiy"
    assert territories["r-11000000-with-okrugs"]["name"].startswith("Архангельская область (с")
    # Grants-only territories keep the grants codes.
    assert territories["r-55000000"]["name"] == "Иные территории, включая Байконур"
    assert territories["r-21000000"]["origin_source_id"] == "tochno_pres_grants"
    # Crimea has the placeholder 'ISO' in settlements: no code rather than a wrong one.
    assert territories["r-35000000"]["iso_3166_2"] is None
    codes = [t["iso_3166_2"] for t in regions.values() if t["iso_3166_2"]]
    assert len(codes) == len(set(codes)) == 83


def test_municipality_parent_by_oktmo():
    territories, _ = _spine()
    okrug_parts = [t for t in territories.values() if t["kind"] == "municipality"]
    by_prefix = {t["oktmo"][:3]: t["parent_id"] for t in okrug_parts}
    assert by_prefix["718"] == "r-71800000"
    assert by_prefix["719"] == "r-71900000"
    assert by_prefix["118"] == "r-11800000"


def test_every_structured_name_resolves(fixture_text):
    territories, names = _spine()
    resolver = Resolver(list(territories.values()), load_alias_file())
    nav = parse_navigation(fixture_text("x5/index.html"))
    chips = [c.label for c in parse_chips(fixture_text("x5/foodsharing.html")) if not c.is_legend]
    names["x5_navigator"] = {r.name for r in nav.regions} | set(chips)
    assert len(names["x5_navigator"]) == 75
    rows = resolver.resolve_all(names)
    per_source = {}
    for row in rows:
        per_source.setdefault(row["source_id"], {})[row["alias"]] = row["territory_id"]
    assert len(per_source["tochno_regions_collection"]) == 96
    assert len(per_source["tochno_pres_grants"]) == 90
    x5 = per_source["x5_navigator"]
    assert x5["Тюменская область"] == "r-71000000"
    assert x5["Республика Удмуртия"] == "r-94000000"
    assert x5["Ханты-Мансийский АО"] == "r-71800000"
    assert x5["Красноярский край"] == "r-04000000"
    assert len(set(x5.values())) == 75
    mun = per_source["tochno_mun_demography"]
    assert mun["Тюменская область"] == "r-71000000-with-okrugs"
    assert mun["Архангельская область и Ненецкий АО"] == "r-11000000-with-okrugs"


def test_unknown_spelling_fails():
    territories, _ = _spine()
    resolver = Resolver(list(territories.values()), load_alias_file())
    assert resolver.resolve("Тверская обл.", "x5_navigator") is None
    with pytest.raises(UnresolvedNames, match="Тверская обл."):
        resolver.resolve_all({"x5_navigator": {"Тверская обл.", "Москва"}})
