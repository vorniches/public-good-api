from public_good.figures import extract


def values(text: str) -> list[tuple[str, float, str]]:
    return [(f.indicator_id, f.value, f.value_text) for f in extract(text)]


def test_units_numbers_and_multipliers():
    assert values("собрали 16,6 тонны в 231 магазине") == [
        ("reported_tonnes", 16.6, "16,6 тонны"),
        ("reported_stores", 231.0, "231 магазине"),
    ]
    assert values("более 1 млн человек из 75 регионов") == [
        ("reported_people", 1_000_000.0, "более 1 млн человек"),
        ("reported_regions", 75.0, "75 регионов"),
    ]
    assert values("Воронеж 22 862 кг, 20 тыс. тонн, 429 т продуктов") == [
        ("reported_kg", 22862.0, "22 862 кг"),
        ("reported_tonnes", 20000.0, "20 тыс. тонн"),
        ("reported_tonnes", 429.0, "429 т"),
    ]


def test_differences_and_sizes_per_unit_are_skipped():
    assert values("почти на 100 тонн превышает результат") == []
    assert values("на 27 тысяч тонн больше") == []
    assert values("команды по 2 человека") == []
    assert values("№ 5 магазинов") == []


def test_snippet_is_kept():
    [figure] = extract("Итоги.\nМы собрали 5 тонн продуктов.\nСпасибо!")
    assert figure.snippet == "Мы собрали 5 тонн продуктов."
