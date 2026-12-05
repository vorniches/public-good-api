"""Reported figures from press releases (session 3, task 3).

A figure is an amount: a number with one of five units (tonnes, kilograms, people, stores, regions),
taken from the press release text (`contentRu`, which carries the figures of the PDF; see
docs/progress.md, session 2). Each figure becomes an `observation` of a "reported" indicator
whose subject is the document, with method `regex` and the sentence it came from. The
figure says what the release reports; the period it describes is in the snippet, so the
observation period is the publication date. Numbers after «на» (a difference: «на 100 тонн
больше») or «по» (a size per unit: «по 2 человека») are not amounts and are skipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .patterns import snippet

QUALIFIER = r"(?:(?:более чем|не менее|не более|более|свыше|почти|около|порядка|до|менее)\s+)?"
NUMBER = r"\d{1,3}(?:[  ]\d{3})+(?:[,.]\d+)?|\d+(?:[,.]\d+)?"
MULTIPLIER = r"(?:\s*(?P<mult>тыс\.|тысяч[аи]?|млн\.?|миллион(?:а|ов)?|млрд\.?|миллиард(?:а|ов)?))?"
UNITS = {
    "reported_tonnes": r"тонн(?:а|ы|у|ой|ами|ах)?|т\.?(?=[\s,;:)]|$)",
    "reported_kg": r"килограмм(?:а|ов|ами|ах)?|кг",
    "reported_people": r"человек(?:а)?|людей",
    "reported_stores": r"магазин(?:а|ов|ах|ами|е|у)?",
    "reported_regions": r"регион(?:а|ов|ах|ами|е|у)?",
}
INDICATORS = {
    "reported_tonnes": ("Сообщённая масса, тонны", "т"),
    "reported_kg": ("Сообщённая масса, килограммы", "кг"),
    "reported_people": ("Сообщённое число людей", "человек"),
    "reported_stores": ("Сообщённое число магазинов", "магазинов"),
    "reported_regions": ("Сообщённое число регионов", "регионов"),
}
_UNIT_GROUPS = "|".join(f"(?P<{k}>{v})" for k, v in UNITS.items())
FIGURE = re.compile(
    r"(?<![\w№.,\-–])(?<!№ )"
    + QUALIFIER
    + r"(?P<number>" + NUMBER + r")"
    + MULTIPLIER
    + r"\s+(?:" + _UNIT_GROUPS + r")(?![а-яё])",
    re.IGNORECASE,
)  # fmt: skip
FACTORS = {"тыс": 1e3, "тысяч": 1e3, "млн": 1e6, "миллион": 1e6, "млрд": 1e9, "миллиард": 1e9}


@dataclass(frozen=True)
class Figure:
    indicator_id: str
    value: float
    value_text: str
    snippet: str
    start: int


def parse_number(text: str, multiplier: str | None) -> float:
    value = float(re.sub(r"[  ]", "", text).replace(",", "."))
    if multiplier:
        word = multiplier.lower().rstrip(".")
        for stem, factor in FACTORS.items():
            if word.startswith(stem):
                return value * factor
    return value


# «на 100 тонн больше» is a difference and «по 2 человека» a size per unit, not amounts.
_NOT_AMOUNT = re.compile(r"(?:^|[^а-яё])(?:на|по)\s+$", re.IGNORECASE)


def extract(text: str) -> list[Figure]:
    figures = []
    for m in FIGURE.finditer(text):
        if _NOT_AMOUNT.search(text[max(0, m.start() - 8) : m.start()]):
            continue
        indicator = next(k for k in UNITS if m.group(k))
        figures.append(
            Figure(
                indicator_id=indicator,
                value=parse_number(m.group("number"), m.group("mult")),
                value_text=" ".join(m.group(0).split()),
                snippet=snippet(text, m.start(), m.end()),
                start=m.start(),
            )
        )
    return figures
