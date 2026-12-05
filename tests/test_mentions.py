from public_good.mentions import (
    FUND_ORG_ID,
    Doc,
    OrganizationMatcher,
    ProgramMatcher,
    Stoplist,
    TerritoryMatcher,
    Town,
    core_name,
    find_mentions,
    load_stoplist,
    organization_mentions,
    quoted_after,
)
from public_good.programs import CrosswalkRow, SourceRef


def stoplist(**entries: set[str]) -> Stoplist:
    stop = Stoplist()
    for kind, values in entries.items():
        stop.entries[kind] = values
    return stop


def territories(stop: Stoplist | None = None) -> TerritoryMatcher:
    return TerritoryMatcher(
        region_names=[
            ("r-98000000", "Республика Саха (Якутия)"),
            ("r-57000000", "Пермский край"),
            ("r-25000000", "Иркутская область"),
            ("r-70000000", "Тульская область"),
        ],
        short_forms=[("r-98000000", "Якути*")],
        towns=[
            Town("s-usolye-perm", "Усолье", "r-57000000"),
            Town("s-usolye-irk", "Усолье", "r-25000000"),
            Town("s-tula", "Тула", "r-70000000"),
            Town("s-yasny", "Ясный", "r-53000000"),
        ],
        stoplist=stop or stoplist(town={"ясный"}),
    )


def ids(mentions, method=None):
    return sorted((m.entity_id, m.confidence) for m in mentions if not method or m.method == method)


def test_regions_short_forms_and_no_saha_in_sugar():
    matcher = territories()
    doc = Doc("d1", "fund", "Сахар и сахарный песок отправили в Якутию и в Тулу.")
    assert ids(matcher.mentions(doc)) == [("r-98000000", "unique_name"), ("s-tula", "unique_name")]


def test_ambiguous_town_needs_its_region_in_the_document():
    matcher = territories()
    assert matcher.mentions(Doc("d1", "fund", "Конкурс «Усолье на ладони» в Усолье")) == []
    assert ("d1", "Усолье") in matcher.unresolved
    found = matcher.mentions(Doc("d2", "fund", "В Пермском крае, в Усолье, прошла акция"))
    assert ids(found, "town_pattern") == [("s-usolye-perm", "unique_name")]


def test_stoplisted_town_is_never_matched():
    matcher = territories()
    assert matcher.mentions(Doc("d1", "fund", "Город Ясный и проект «Ясные рецепты»")) == []


def test_program_dictionary_tag_and_page():
    rows = [
        CrosswalkRow("korzina", "Корзина доброты", "campaign", "", (), ("Корзин* доброты",), "n"),
        CrosswalkRow("esg-food", "Продовольственная помощь", "x5_esg_program", "",
                     (SourceRef("x5_press_tag", "food-aid"),), (), "n"),
    ]  # fmt: skip
    matcher = ProgramMatcher(rows)
    doc = Doc("x5-press-1", "x5_press", "Итоги «Корзины доброты»", tag_slug="food-aid")
    assert sorted((m.entity_id, m.method, m.confidence) for m in matcher.mentions(doc)) == [
        ("esg-food", "source_tag", "identifier"),
        ("korzina", "dictionary", "unique_name"),
    ]


def test_core_name_and_quoted_after():
    assert core_name('БЛАГОТВОРИТЕЛЬНЫЙ ФОНД "ПРЕКРАСНОЕ ДАЛЁКО"') == "прекрасное далеко"
    assert core_name("ООО РОМАШКА") is None
    text = "фондами «Добрый город Петербург» и «Хорошие истории». Потом «Другое»"
    names = [n for _, _, n in quoted_after(text, len("фондами"))]
    assert names == ["Добрый город Петербург", "Хорошие истории"]
    nested = "банк еды «Банк еды «Русь»» и"
    assert [n for _, _, n in quoted_after(nested, len("банк еды"))] == ["Банк еды «Русь»"]


def test_organizations_never_merge_and_need_two_owners_for_unique_name():
    names = [
        ("inn-1", 'БФ "Хорошие истории"'),
        ("inn-2", 'БЛАГОТВОРИТЕЛЬНЫЙ ФОНД "ПРЕКРАСНОЕ ДАЛЁКО"'),
        ("inn-3", 'АНО "Старость в радость"'),
        ("inn-4", 'БФ "Старость в радость"'),
        ("inn-5", 'БФ ПРОДОВОЛЬСТВЕННЫЙ "БАНК ЕДЫ "РУСЬ""'),
        ("inn-6", 'АНО "РУСЬ"'),
    ]
    matcher = OrganizationMatcher(names, stoplist(), skip=set())
    fund_doc = Doc(
        "fund-news-a", "fund",
        "Фонды «Хорошие истории» и «Прекрасное далёко», фонд «Старость в радость», "
        "банк еды «Русь» и фонд «Выручаем».",
    )  # fmt: skip
    x5_doc = Doc("x5-press-1", "x5_press", "В партнёрстве с фондом «Хорошие истории».")
    found = organization_mentions(matcher, [fund_doc, x5_doc])
    assert sorted({(m.entity_id, m.confidence) for m in found}) == sorted(
        [
            (FUND_ORG_ID, "identifier"),
            ("inn-1", "unique_name"),
            ("inn-2", "candidate"),
            ("inn-3", "candidate"),
            ("inn-4", "candidate"),
            ("inn-5", "candidate"),
        ]
    )


def test_find_mentions_dedupes_per_method():
    matcher = territories()
    alias = ("Корзин* доброты",)
    rows = [CrosswalkRow("korzina", "Корзина доброты", "campaign", "", (), alias, "n")]
    docs = [Doc("d1", "fund", "«Корзина доброты» в Туле. Ещё раз «Корзина доброты» в Туле.")]
    result = find_mentions(
        docs, ProgramMatcher(rows), matcher, OrganizationMatcher([], stoplist(), set())
    )
    assert [(m.entity_id, m.start) for m in result.mentions] == [("korzina", 1), ("s-tula", 20)]


def test_curated_stoplist_loads():
    stop = load_stoplist()
    assert stop.blocks("town", "Ясный")
    assert stop.blocks("organization", "Пятерочка")
