"""X5 Navigator: project pages, region chips and the «Большая полка» items.

Chips follow the research parser (data/research-2026-12-05/scripts/x5geo.py): button
elements whose text starts with "●"; the style comes from data-style='green'|'grey', or,
on pages without the attribute, from the element's CSS color (#0f5a05 green,
rgba(45,45,65,0.8) grey). Two legend chips per page ("Фудшеринг действует",
"Фудшеринга пока нет") explain the colors and are not regions.

A green chip is a 'present' claim for 2025, a grey chip an 'absent' claim; a region without
a chip gets no claim at all.
"""

from __future__ import annotations

import html as htmllib
import re
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser, LexborNode

from ..sources.x5_navigator import BASE_URL, SOURCE_ID, parse_navigation
from ..text import clean_space, one_line
from . import ParseContext, ParseResult

KINDS = ("x5_chip", "x5_project", "x5_shelf_item")
PERIOD = ("2025-01-01", "2025-12-31")

_CHIP = re.compile(
    r"<div class='t396__elem([^']*)'\s+data-elem-id='(\d+)'([^>]*)>\s*<div class='tn-atom'>"
    r"\s*<div class='tn-atom__button-content'>.*?tn-atom__button-text\">([^<]+)</span>",
    re.S,
)
_CSS = re.compile(r'\.tn-elem\[data-elem-id="(\d+)"\]\s*\{([^}]*)\}')
_COLOR = re.compile(r"(?<![-\w])color:([^;]+);")
_STYLE = re.compile(r"data-style='(\w+)'")
_LEGEND = re.compile(r"(действу(ет|ют)|пока нет)$")

GREEN_COLORS = ("#0f5a05",)
GREY_COLORS = ("rgba(45,45,65,0.8)",)


@dataclass(frozen=True)
class Chip:
    label: str
    style: str  # 'green' or 'grey', as the page shows it
    style_basis: str  # 'data-style' or 'css-color'
    css_color: str | None
    is_legend: bool


def parse_chips(html: str) -> list[Chip]:
    """Every distinct chip on a project page, in page order."""
    css: dict[str, str] = {}
    for elem_id, body in _CSS.findall(html):
        match = _COLOR.search(body)
        if match and elem_id not in css:
            css[elem_id] = match.group(1).strip()
    chips: dict[str, Chip] = {}
    for _cls, elem_id, attrs, text in _CHIP.findall(html):
        text = htmllib.unescape(text).strip()
        if not text.startswith("●"):
            continue
        label = one_line(text.lstrip("●• "))
        color = css.get(elem_id)
        attr = _STYLE.search(attrs)
        if attr:
            style, basis = attr.group(1), "data-style"
        else:
            compact = (color or "").replace(" ", "").lower()
            fallback = re.fullmatch(r"var\(--[\w-]+,(.+)\)", compact)
            if fallback:  # a CSS variable with the color as its fallback
                compact = fallback.group(1)
            if compact in GREEN_COLORS:
                style = "green"
            elif compact in GREY_COLORS:
                style = "grey"
            else:
                raise ValueError(f"chip {label!r}: unknown color {color!r}")
            basis = "css-color"
        if style not in ("green", "grey"):
            raise ValueError(f"chip {label!r}: unknown data-style {style!r}")
        chip = Chip(label, style, basis, color, bool(_LEGEND.search(label)))
        previous = chips.setdefault(label, chip)
        if previous.style != chip.style:
            raise ValueError(f"chip {label!r} appears twice with different styles")
    return list(chips.values())


@dataclass(frozen=True)
class Element:
    top: float
    left: float
    kind: str
    text: str
    node: LexborNode


def _elements(artboard: LexborNode) -> list[Element]:
    out = []
    for node in artboard.css("div.t396__elem"):
        attrs = node.attributes
        text = one_line(node.text(separator=" "))
        if not text:
            continue
        out.append(
            Element(
                float(attrs.get("data-field-top-value") or 0),
                float(attrs.get("data-field-left-value") or 0),
                attrs.get("data-elem-type") or "",
                text,
                node,
            )
        )
    return sorted(out, key=lambda e: (e.top, e.left))


_HEADINGS = {
    "Что за проект?": "description",
    "В чем его ценность?": "value_text",
    "Как он реализовывается?": "how_text",
    "Результаты": "results_text",
}


@dataclass(frozen=True)
class ProjectPage:
    name: str
    page_title: str
    description: str
    value_text: str
    how_text: str
    results_text: str
    chips: list[Chip]


def _column_text(elements: list[Element], heading: Element, headings: list[Element]) -> str:
    """Text below a heading in its column, up to the next heading of that column.

    Tilda places every label and number as a separate positioned element, so the text is
    read in (top, left) order. Figures and their units can be separate elements.
    """
    same_row = [h for h in headings if h is not heading and abs(h.top - heading.top) < 60]
    right = min((h.left for h in same_row if h.left > heading.left), default=float("inf"))
    below = [
        h.top for h in headings if h.top > heading.top + 60 and heading.left - 60 <= h.left < right
    ]
    bottom = min(below, default=float("inf"))
    parts = [
        e.text
        for e in elements
        if heading.top < e.top < bottom - 60
        and heading.left - 60 <= e.left < right - 10
        and e.kind == "text"
        and e not in headings
        and not re.fullmatch(r"0\d", e.text)
    ]
    return clean_space("\n".join(parts))


def parse_project_page(html: str) -> ProjectPage:
    tree = LexborHTMLParser(html)
    title_node = tree.css_first("title")
    page_title = one_line(title_node.text()) if title_node else ""
    artboards = [a for a in tree.css("div.t396__artboard") if _elements(a)]
    if not artboards:
        raise ValueError("no Tilda artboards on the page")
    first = [e for e in _elements(artboards[0]) if e.kind == "text"]
    if not first:
        raise ValueError("no heading element in the first artboard")
    name = first[0].text

    texts = dict.fromkeys(_HEADINGS.values(), "")
    for artboard in artboards:
        elements = _elements(artboard)
        headings = [e for e in elements if e.text in _HEADINGS and e.kind == "text"]
        for heading in headings:
            texts[_HEADINGS[heading.text]] = _column_text(elements, heading, headings)
    if not texts["description"]:
        raise ValueError(f"{name}: no «Что за проект?» text")
    return ProjectPage(name=name, page_title=page_title, chips=parse_chips(html), **texts)


@dataclass(frozen=True)
class ShelfItem:
    name: str
    url: str


SHELF_HEADING = "Большая полка"


def parse_shelf(html: str) -> list[ShelfItem]:
    """The project names in the «Большая полка» card of the homepage, with its link."""
    tree = LexborHTMLParser(html)
    for artboard in tree.css("div.t396__artboard"):
        elements = _elements(artboard)
        heading = next((e for e in elements if e.kind == "text" and e.text == SHELF_HEADING), None)
        if heading is None:
            continue
        counter = next(
            (
                e
                for e in elements
                if e.kind == "button"
                and e.top > heading.top
                and abs(e.left - heading.left) < 20
                and re.fullmatch(r"\d+ проект\w*", e.text)
            ),
            None,
        )
        if counter is None:
            raise ValueError("«Большая полка»: project counter not found")
        # The card ends where the text column of the next card in the same row starts.
        right = min(
            (
                e.left
                for e in elements
                if e.kind == "text"
                and e.left > heading.left + 300
                and heading.top <= e.top <= counter.top
            ),
            default=float("inf"),
        )
        card = [
            e
            for e in elements
            if heading.left - 10 <= e.left < right and heading.top <= e.top <= counter.top
        ]
        links = [
            a.attributes.get("href") or ""
            for e in card
            for a in e.node.css("a[href]")
            if "bolshayapolka" in (a.attributes.get("href") or "")
        ]
        items = [
            e.text
            for e in card
            if e.kind == "button"
            and heading.top < e.top < counter.top
            and e.text != "Подробнее о проекте"
        ]
        expected = int(counter.text.split()[0])
        if len(items) != expected:
            raise ValueError(f"«Большая полка»: {len(items)} items, the card says {expected}")
        if not links:
            raise ValueError("«Большая полка»: no outbound link in the card")
        return [ShelfItem(name, links[0]) for name in items]
    raise ValueError("«Большая полка» card not found on the homepage")


def parse(ctx: ParseContext) -> ParseResult:
    result = ParseResult(SOURCE_ID, KINDS)
    home = result.used(ctx.require(BASE_URL + "/"))
    home_html = ctx.text(home)
    nav = parse_navigation(home_html)

    for item in parse_shelf(home_html):
        result.add(
            "x5_shelf_item",
            item.name,
            {"name": item.name, "group_name": SHELF_HEADING, "url": item.url},
            home,
        )

    chip_counts: dict[str, int] = {}
    for project in nav.projects:
        snap = ctx.newest(project.url)
        if snap is None:
            ctx.note(f"x5_navigator: no snapshot of {project.url}; page skipped")
            continue
        result.used(snap)
        page = parse_project_page(ctx.text(snap))
        legend = [c for c in page.chips if c.is_legend]
        if sorted(c.style for c in legend) != ["green", "grey"]:
            raise ValueError(f"{project.slug}: expected one green and one grey legend chip")
        chip_counts[project.slug] = len(page.chips)
        result.add(
            "x5_project",
            project.slug,
            {
                "slug": project.slug,
                "url": project.url,
                "name": page.name,
                "page_title": page.page_title,
                "description": page.description,
                "value_text": page.value_text,
                "how_text": page.how_text,
                "results_text": page.results_text,
            },
            snap,
        )
        for chip in page.chips:
            result.add(
                "x5_chip",
                f"{project.slug}|{chip.label}",
                {
                    "project_slug": project.slug,
                    "label": chip.label,
                    "is_legend": chip.is_legend,
                    "style": chip.style,
                    "style_basis": chip.style_basis,
                    "css_color": chip.css_color,
                },
                snap,
            )
    result.info = {
        "projects": len(chip_counts),
        "chips": sum(chip_counts.values()),
        "chips_per_page": chip_counts,
        "navigation_regions": len(nav.regions),
    }
    return result


def region_names(records: list) -> set[str]:
    return {r.data["label"] for r in records if r.kind == "x5_chip" and not r.data["is_legend"]}
