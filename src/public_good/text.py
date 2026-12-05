"""Text helpers shared by the parsers: whitespace, HTML to plain text, Russian dates, ids."""

from __future__ import annotations

import re
from datetime import date

from selectolax.lexbor import LexborHTMLParser, LexborNode

_SPACE = re.compile(r"[ \t\r\f\v       ]+")
_ZERO_WIDTH = re.compile(r"[​‌‍⁠﻿]")


def clean_space(value: str | None) -> str:
    """Collapse runs of spaces (including no-break spaces) and trim; keeps line breaks."""
    if value is None:
        return ""
    value = _ZERO_WIDTH.sub("", value)
    lines = [_SPACE.sub(" ", line).strip() for line in value.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def one_line(value: str | None) -> str:
    """Collapse all whitespace, including line breaks, into single spaces."""
    return " ".join(clean_space(value).split())


_BLOCK_TAGS = {
    "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote",
    "table", "tr", "section", "article", "figure", "figcaption", "pre",
}  # fmt: skip


def node_text(node: LexborNode) -> str:
    """Plain text of an element: blocks become paragraphs, <br> becomes a line break."""
    parts: list[str] = []

    def walk(current: LexborNode) -> None:
        for child in current.iter(include_text=True):
            tag = child.tag
            if tag == "-text":
                parts.append(child.text_content or "")
            elif tag == "br":
                parts.append("\n")
            elif tag in ("script", "style", "template", "noscript", "-comment"):
                continue
            elif tag in _BLOCK_TAGS:
                parts.append("\n\n")
                walk(child)
                parts.append("\n\n")
            else:
                if tag in ("td", "th"):
                    parts.append(" ")
                walk(child)

    walk(node)
    return clean_space("".join(parts))


def html_to_text(html: str | None) -> str:
    """Plain text of an HTML fragment."""
    if not html:
        return ""
    tree = LexborHTMLParser(f"<div id='__root'>{html}</div>")
    root = tree.css_first("#__root")
    return node_text(root) if root is not None else ""


RU_MONTHS = {
    "января": 1,
    "февраля": 2,
    "марта": 3,
    "апреля": 4,
    "мая": 5,
    "июня": 6,
    "июля": 7,
    "августа": 8,
    "сентября": 9,
    "октября": 10,
    "ноября": 11,
    "декабря": 12,
}

_RU_DATE = re.compile(r"(\d{1,2})\s+([а-яё]+)\s+(\d{4})(?:\s*г\.?)?", re.IGNORECASE)


def parse_ru_date(value: str) -> date | None:
    """'11 ноября 2026' or '20 мая 2025 г.' -> date; None when the text is not such a date."""
    match = _RU_DATE.fullmatch(one_line(value))
    if match is None:
        return None
    month = RU_MONTHS.get(match.group(2).lower())
    if month is None:
        return None
    return date(int(match.group(3)), month, int(match.group(1)))


def find_ru_dates(value: str) -> list[date]:
    """Every Russian date ('1 мая 2025 г.') in a text, in order."""
    found = []
    for match in _RU_DATE.finditer(value):
        month = RU_MONTHS.get(match.group(2).lower())
        if month is not None:
            found.append(date(int(match.group(3)), month, int(match.group(1))))
    return found


_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}  # fmt: skip


def slugify(value: str) -> str:
    """Latin slug for ids: transliterated, lowercase, words joined by '-'."""
    out = "".join(_TRANSLIT.get(ch, ch) for ch in value.lower())
    out = re.sub(r"[^a-z0-9]+", "-", out)
    return out.strip("-")
