from collections import Counter

import pytest

from public_good.parsers.x5_navigator import parse_chips, parse_project_page, parse_shelf


def test_foodsharing_chips_by_data_style(fixture_text):
    chips = parse_chips(fixture_text("x5/foodsharing.html"))
    assert len(chips) == 77
    legend = [c for c in chips if c.is_legend]
    assert [(c.label, c.style) for c in legend] == [
        ("Фудшеринг действует", "green"),
        ("Фудшеринга пока нет", "grey"),
    ]
    green = sorted(c.label for c in chips if c.style == "green" and not c.is_legend)
    assert green == [
        "Красноярский край",  # kept as published (possibly a typo for Краснодарский край)
        "Москва",
        "Мурманская область",
        "Ростовская область",
        "Рязанская область",
        "Свердловская область",
        "Челябинская область",
    ]
    assert Counter(c.style_basis for c in chips if not c.is_legend) == {"data-style": 75}


def test_safety_chips_by_css_color(fixture_text):
    chips = parse_chips(fixture_text("x5/safety.html"))
    regions = [c for c in chips if not c.is_legend]
    assert len(chips) == 77 and len(regions) == 75
    assert {c.style_basis for c in chips} == {"css-color"}
    assert Counter(c.style for c in regions) == {"green": 75}


def test_communities_green_count(fixture_text):
    chips = parse_chips(fixture_text("x5/communities.html"))
    regions = [c for c in chips if not c.is_legend]
    assert sum(c.style == "green" for c in regions) == 67


def test_unknown_chip_color_fails():
    html = (
        '<style>.tn-elem[data-elem-id="1"] { color:#123456; }</style>'
        "<div class='t396__elem tn-elem' data-elem-id='1' data-elem-type='button'>"
        "<div class='tn-atom'><div class='tn-atom__button-content'>"
        '<span class="tn-atom__button-text">● Москва</span></div></div></div>'
    )
    with pytest.raises(ValueError, match="unknown color"):
        parse_chips(html)


def test_project_page_texts(fixture_text):
    page = parse_project_page(fixture_text("x5/foodsharing.html"))
    assert page.name == "Фудшеринг"
    assert page.description.startswith("Проект безвозмездной передачи нуждающимся людям")
    assert page.value_text.startswith("Так Х5 решает проблему")
    assert page.how_text.startswith("Каждый день сотрудники магазинов")
    assert "433 918" in page.results_text and "629" in page.results_text
    assert "Что за проект?" not in page.description


def test_project_page_results_below_heading(fixture_text):
    page = parse_project_page(fixture_text("x5/safety.html"))
    assert page.name == "Островки безопасности"
    assert "1447" in page.results_text


def test_shelf_items(fixture_text):
    items = parse_shelf(fixture_text("x5/index.html"))
    assert [i.name for i in items] == [
        "Фермерские островки",
        "Академия фермеров",
        "Агроагрегатор",
        "Агроконтракт",
        "ОКОЛО",
    ]
    assert {i.url for i in items} == {"https://bolshayapolka.ru/"}
