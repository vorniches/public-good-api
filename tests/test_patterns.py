import re

from public_good.patterns import (
    AFTER,
    BEFORE,
    city_name,
    inflect_name,
    region_name_pattern,
    snippet,
    star_pattern,
)


def matches(pattern: str, text: str) -> list[str]:
    return [m.group(0) for m in re.finditer(BEFORE + "(?:" + pattern + ")" + AFTER, text)]


def test_star_pattern_inflects_marked_stems_only():
    p = star_pattern("Корзин* доброты")
    found = matches(p, "в «Корзине доброты», корзину доброты")
    assert found == ["Корзине доброты", "корзину доброты"]
    assert matches(p, "Корзина добротная") == []


def test_star_pattern_dashes_and_yo():
    p = star_pattern("Волонтёрство — новый спорт")
    assert matches(p, "«Волонтерство - новый спорт»") == ["Волонтерство - новый спорт"]
    assert matches(star_pattern("ЗОЖ-экскурси*"), "ЗОЖ–экскурсии") == ["ЗОЖ–экскурсии"]


def test_place_patterns_are_case_sensitive():
    assert matches(star_pattern("Тыв*", free_first_letter=False), "в Тыве, тыва") == ["Тыве"]
    assert matches(inflect_name("Луга"), "заливные луга, в Луге") == ["Луге"]


def test_region_name_pattern():
    p = region_name_pattern("Тверская область")
    assert matches(p, "в Тверской области и Тверскую область") == [
        "Тверской области",
        "Тверскую область",
    ]
    p = region_name_pattern("Республика Саха (Якутия)")
    assert matches(p, "в Республике Саха (Якутия)") == ["Республике Саха"]
    assert region_name_pattern("Иные территории, включая Байконур") is None
    p = region_name_pattern("Тюменская область (без автономных округов)")
    assert matches(p, "в Тюменской области") == ["Тюменской области"]


def test_town_inflection_keeps_gender_and_number():
    assert matches(inflect_name("Ясный"), "«Ясные рецепты», в Ясном") == ["Ясном"]
    assert matches(inflect_name("Ростов-на-Дону"), "в Ростове-на-Дону") == ["Ростове-на-Дону"]
    assert matches(inflect_name("Усолье"), "в Усолье-Сибирском и в Усолье") == ["Усолье"]
    assert matches(inflect_name("Сурск"), "на Сурском водохранилище, в Сурске") == ["Сурске"]


def test_city_name_and_snippet():
    assert city_name("г. Тула") == "Тула"
    assert city_name("село Агой") is None
    text = "Первая строка.\nВторая строка про Тулу и ещё текст.\nТретья."
    start = text.index("Тулу")
    assert snippet(text, start, start + 4) == "Вторая строка про Тулу и ещё текст."
