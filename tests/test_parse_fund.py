import pytest

from public_good.parsers.fund import parse_direction_page, parse_news_page
from public_good.parsers.fund_classes import DOC_KINDS, RULES, NewsFacts, classify


def test_news_page_without_header_image(fixture_text):
    page = parse_news_page(fixture_text("fund/news_otchet-oktyabr-2026.html"))
    assert page.title == "41 182 человека получили продуктовую помощь в октябре!"
    assert page.date_text == "11 ноября 2026"
    assert page.published_at == "2026-11-11"
    assert page.page_type == "Новость"
    assert page.og_title == "41 182 человека получили продуктовую помощь в октябре"
    assert page.text.startswith("В октябре мы поддержали 48 благотворительных организаций")
    assert page.event_location is None


def test_news_page_with_header_image(fixture_text):
    page = parse_news_page(fixture_text("fund/news_vyruchaem-vmeste-28-30-maya.html"))
    assert page.published_at == "2026-05-27"
    assert page.title == "28-30 мая «Выручаем вместе»!"


def test_results_page_date(fixture_text):
    page = parse_news_page(fixture_text("fund/news_vyruchaem-vmeste-28-30-maya-itogi.html"))
    assert page.published_at == "2026-06-16"
    assert "17 тонн" in page.text


def test_event_page(fixture_text):
    page = parse_news_page(fixture_text("fund/news_akcija-s-health-nutrition.html"))
    assert page.page_type == "Событие"
    assert page.published_at == "2025-05-20"
    assert page.event_location == "Все магазины торговой сети «Пятёрочка»"
    assert page.event_period_text == "20 мая 2025 г. - 20 июня 2025 г."


def test_page_without_date_fails():
    html = (
        "<main><h1>Заголовок</h1><div class='page_event__info__wrapper__x'><h3>Новость</h3>"
        "</div></main>"
    )
    with pytest.raises(ValueError, match="one publication date"):
        parse_news_page(html)


def test_direction_page(fixture_text):
    page = parse_direction_page(fixture_text("fund/directions_product-help.html"))
    assert page.name == "Продуктовая помощь"
    assert page.description.startswith("Комплексная программа продуктовой помощи")
    assert [p["name"] for p in page.projects] == ["«Корзина доброты»", "Фудшеринг"]
    assert "корзинадоброты.рф" in page.projects[0]["links"]


@pytest.mark.parametrize(
    ("slug", "title", "page_type", "expected"),
    [
        ("vyruchaem-vmeste-28-30-maya-itogi", "Даже небольшие шаги: итоги акции", "Новость",
         "results"),
        ("vyruchaem-vmeste-28-30-maya", "28-30 мая «Выручаем вместе»!", "Новость",
         "announcement"),
        ("otchet-oktyabr-2026", "41 182 человека получили помощь", "Новость", "monthly_report"),
        ("vtoroj-sezon-otlichnye-sosedi", "Второй сезон", "Новость", "contest"),
        ("akcija-s-health-nutrition", "Акция", "Событие", "event"),
        ("otzyv-babushka", "Ваша забота порадовала Светлану", "Новость", "story"),
        ("korzina-dobroty-mart-2026", "«Корзина доброты» пройдет 20–21 марта", "Новость",
         "announcement"),
        ("korzina-dobroty-sobrala-bolee-4-5-tonny-korma",
         "«Корзина доброты» собрала более 4,5 тонн корма", "Новость", "results"),
        ("anna-skorobogatova-naznachena", "Анна Скоробогатова назначена президентом", "Новость",
         "other"),
    ],
)  # fmt: skip
def test_classification(slug, title, page_type, expected):
    doc_kind, _rule = classify(NewsFacts(slug, title, page_type, ""))
    assert doc_kind == expected


def test_rules_use_known_classes():
    assert {r.doc_kind for r in RULES} <= set(DOC_KINDS)
    assert len({r.name for r in RULES}) == len(RULES)
