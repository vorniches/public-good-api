"""Text patterns for mentions: program aliases, region names and city names.

Nothing here is fuzzy. A pattern matches a fixed sequence of words; a word may vary only in
its grammatical ending, by one of two means:

- in the curated files (program aliases, territory short forms), `*` after a stem stands for
  an ending of up to three Cyrillic letters ("Корзин* доброты" matches «Корзины доброты»,
  «Корзину доброты»); everything else is literal;
- region and city names are inflected by the rules below (adjective endings, noun endings by
  the final letter), which only cover the case forms of the published name.

Program aliases are case-sensitive except for the first letter; place names are
case-sensitive throughout (a place name is a proper noun, so «луга» is not the town Луга).
Every pattern needs word boundaries on both sides. A hyphen followed by a letter counts as
part of the word, so «Усолье» does not match inside «Усолье-Сибирское».
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LETTER = "А-Яа-яЁёA-Za-z0-9"
BEFORE = rf"(?<![{LETTER}])(?<![{LETTER}]-)"
AFTER = rf"(?![{LETTER}])(?!-[{LETTER}])"
STAR = "[а-яё]{0,3}"

# Adjective endings by the gender and number of the published form, so that «Ясный» does
# not match «Ясные» and «Советский» does not match «Советская».
ADJ_FORMS = {
    "m": ("ый", "ий", "ой", "ого", "его", "ому", "ему", "ым", "им", "ом", "ем"),
    "f": ("ая", "яя", "ой", "ей", "ую", "юю", "ою", "ею"),
    "n": ("ое", "ее", "ого", "его", "ому", "ему", "ым", "им", "ом", "ем"),
    "pl": ("ые", "ие", "ых", "их", "ым", "им", "ыми", "ими"),
}
ADJ_GENDER = {
    "ый": "m", "ий": "m", "ой": "m", "ая": "f", "яя": "f", "ое": "n", "ее": "n",
    "ые": "pl", "ие": "pl",
}  # fmt: skip


def _adj(gender: str) -> str:
    return "(?:" + "|".join(sorted(set(ADJ_FORMS[gender]), key=len, reverse=True)) + ")"


_ADJ_FINAL = re.compile(r"(ый|ий|ой|ая|яя|ое|ее|ые|ие)$")


def _yo(regex: str) -> str:
    """«ё» and «е» are interchangeable in Russian print."""
    return regex.replace("ё", "[её]").replace("Ё", "[ЕЁ]")


def _first_letter_free(regex: str, literal_first: str) -> str:
    """Allow either case for the first letter of a pattern that starts with `literal_first`."""
    lower, upper = literal_first.lower(), literal_first.upper()
    if not literal_first.isalpha() or lower == upper or not regex.startswith(literal_first):
        return regex
    return f"[{upper}{lower}]" + regex[1:]


def star_pattern(alias: str, free_first_letter: bool = True) -> str:
    """Regex for a curated alias in the `*` notation (see the module docstring)."""
    text = alias.strip()
    if not text:
        raise ValueError("empty alias")
    text = re.sub(r"\s*[‐‑–—]\s*", " — ", text)  # a spaced dash: any dash, any spacing
    parts = []
    for i, piece in enumerate(text.split("*")):
        if i:
            parts.append(STAR)
        words = [_yo(re.escape(w)) for w in piece.split(" ") if w]
        joined = r"\s+".join(words).replace(r"\s+—\s+", r"\s*[-‐‑–—]\s*")
        lead = r"\s+" if piece.startswith(" ") and i else ""
        tail = r"\s+" if piece.endswith(" ") and piece.strip() else ""
        parts.append(lead + joined + tail)
    body = "".join(parts).replace(r"\-", "[-‐‑–—]")
    return _first_letter_free(body, text[0]) if free_first_letter else body


def inflect_word(word: str) -> str:
    """Regex for one word of a place name in any case form (rules by the final letters)."""
    if "-" in word:
        head, _, tail = word.partition("-")
        if tail.startswith(("на-", "в-", "де-", "ла-")) or tail[:1].islower():
            # Ростов-на-Дону, Комсомольск-на-Амуре: only the first part declines.
            return inflect_word(head) + "-" + re.escape(tail)
        return inflect_word(head) + "-" + inflect_word(tail)
    if len(word) <= 3 or not re.fullmatch(r"[А-Яа-яЁё]+", word) or word.isupper():
        return re.escape(word)
    m = _ADJ_FINAL.search(word)
    if m:
        return re.escape(word[: m.start()]) + _adj(ADJ_GENDER[m.group(1)])
    last = word[-1]
    stem = re.escape(word[:-1])
    if word.endswith("ия"):
        return re.escape(word[:-2]) + "(?:ия|ии|ию|ией)"
    if last == "а":
        return stem + "(?:а|ы|и|е|у|ой|ою)"
    if last == "я":
        return stem + "(?:я|и|е|ю|ей|ею)"
    if last == "ь":
        return stem + "(?:ь|и|ью|я|ю|ем|е)"
    if last == "й":
        return stem + "(?:й|я|ю|ем|е)"
    if word.endswith("ье"):
        return stem + "(?:е|я|ю|ем)"
    if last in "оеиыуюэ":
        return re.escape(word)
    if word.endswith("ск"):
        # «Сурском», «Красноярском» are far more often adjectives than the town in the
        # instrumental case, so -ск towns match without the -ом form.
        return re.escape(word) + "(?:а|у|е)?"
    return re.escape(word) + "(?:а|у|ом|е|ы)?"


def inflect_name(name: str) -> str:
    """Regex for a multi-word place name, every word inflected."""
    words = name.split()
    body = r"\s+".join(inflect_word(w) for w in words)
    return _yo(body)


# Region names --------------------------------------------------------------------------

_FIXED = {
    "область": "област(?:ь|и|ью)",
    "край": "кра(?:й|я|ю|ем|е)",
    "округ": "округ(?:а|у|ом|е)?",
    "Республика": "Республик(?:а|и|е|у|ой)",
    "республика": "[Рр]еспублик(?:а|и|е|у|ой)",
    "Республики": "Республик(?:а|и|е|у|ой)",
}


def region_name_pattern(name: str) -> str | None:
    """Regex for a region name as statistics or X5 write it, in every case form.

    Parenthesized parts ("(без автономных округов)", "(Якутия)") and the part after a long
    dash ("Северная Осетия — Алания") are dropped. Names that start with "Республика"
    keep the republic's own name unchanged ("Республики Татарстан"). Returns None for names
    that are not a region name (abbreviations, «Иные территории»).
    """
    base = re.sub(r"\s*\([^)]*\)", "", name)
    base = re.split(r"\s+[—–-]\s+", base)[0].strip()
    if not base or base.startswith("Иные территории") or base.isupper():
        return None
    words = base.split()
    out = []
    republic_first = words[0].lower() == "республика"
    for i, word in enumerate(words):
        if word in _FIXED:
            out.append(_FIXED[word])
        elif republic_first and i > 0:
            # "Республика Тыва", "Республика Марий Эл": the name after it does not decline.
            out.append(re.escape(word))
        elif word in ("АО",):
            out.append(r"АО")
        else:
            out.append(inflect_word(word))
    return _yo(r"\s+".join(out))


# City names ----------------------------------------------------------------------------

CITY_PREFIX = "г. "


def city_name(settlement_name: str) -> str | None:
    """'г. Тула' -> 'Тула'; None for settlements that are not towns."""
    name = settlement_name.strip()
    if not name.startswith(CITY_PREFIX):
        return None
    return name[len(CITY_PREFIX) :].strip() or None


# Compiled matchers ---------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    text: str


def compile_any(patterns: list[str]) -> re.Pattern[str]:
    """One regex that finds any of the given patterns with word boundaries."""
    ordered = sorted(set(patterns), key=len, reverse=True)
    return re.compile(BEFORE + "(?:" + "|".join(f"(?:{p})" for p in ordered) + ")" + AFTER)


def find_all(regex: re.Pattern[str], text: str) -> list[Hit]:
    return [Hit(m.start(), m.end(), m.group(0)) for m in regex.finditer(text)]


def snippet(text: str, start: int, end: int, width: int = 120) -> str:
    """The sentence-sized context around a match, on one line."""
    left = max(0, start - width)
    right = min(len(text), end + width)
    cut_left = text.rfind("\n", left, start)
    if cut_left != -1:
        left = cut_left + 1
    cut_right = text.find("\n", end, right)
    if cut_right != -1:
        right = cut_right
    piece = " ".join(text[left:right].split())
    prefix = "…" if left > 0 and cut_left == -1 else ""
    suffix = "…" if right < len(text) and cut_right == -1 else ""
    return prefix + piece + suffix
