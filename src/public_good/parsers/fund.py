"""The fund «Выручаем»: news pages and direction pages from the main site HTML.

The site has two news layouts: with a header image the date sits next to the share
buttons, without one it sits in the info block above the text. Event pages ('Событие')
carry a place and a date range in the info block.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser, LexborNode

from ..sources.fund import BASE_URL, SOURCE_ID, links_in_html, links_in_sitemap
from ..text import node_text, one_line, parse_ru_date
from . import ParseContext, ParseResult
from .fund_classes import NewsFacts, classify

KINDS = ("fund_direction", "fund_news", "fund_project")


def _meta(tree: LexborHTMLParser, key: str) -> str | None:
    for node in tree.css("meta"):
        attrs = node.attributes
        if attrs.get("property") == key or attrs.get("name") == key:
            return attrs.get("content")
    return None


def _first(root: LexborNode, selector: str) -> LexborNode | None:
    return root.css_first(selector)


@dataclass(frozen=True)
class NewsPage:
    title: str
    og_title: str | None
    description: str | None
    date_text: str
    published_at: str
    page_type: str
    event_location: str | None
    event_period_text: str | None
    text: str


def parse_news_page(html: str) -> NewsPage:
    tree = LexborHTMLParser(html)
    main = tree.css_first("main")
    if main is None:
        raise ValueError("no <main> element")
    h1 = _first(main, "h1")
    info = _first(main, '[class*="page_event__info__wrapper"]')
    if h1 is None or info is None:
        raise ValueError("title or info block not found")
    page_type = one_line(_first(info, "h3").text()) if _first(info, "h3") else ""

    # The publication date: next to the share buttons, or a bare date in the info block.
    candidates = [one_line(s.text()) for s in main.css('[class*="page_dateShareWrapper"] span')]
    location = period = None
    for block in info.css('[class*="page_event__info__"]'):
        icon = block.css_first("img")
        label = icon.attributes.get("alt") if icon else None
        value = one_line(block.text())
        if label == "Место":
            location = value
        elif label == "Время":
            period = value
    candidates += [one_line(s.text()) for s in info.iter() if s.tag == "span"]
    dates = [(c, parse_ru_date(c)) for c in candidates]
    dates = [(c, d) for c, d in dates if d is not None]
    if len({d for _, d in dates}) != 1:
        raise ValueError(f"expected one publication date, found {[c for c, _ in dates]}")
    date_text, published = dates[0]

    body = _first(main, '[class*="page_event__text"]')
    return NewsPage(
        title=one_line(h1.text()),
        og_title=_meta(tree, "og:title"),
        description=_meta(tree, "description"),
        date_text=date_text,
        published_at=published.isoformat(),
        page_type=page_type,
        event_location=location,
        event_period_text=period,
        text=node_text(body) if body is not None else "",
    )


@dataclass(frozen=True)
class DirectionPage:
    name: str
    description: str
    about_text: str
    og_title: str | None
    projects: list[dict[str, object]]


def parse_direction_page(html: str) -> DirectionPage:
    tree = LexborHTMLParser(html)
    main = tree.css_first("main")
    if main is None:
        raise ValueError("no <main> element")
    name = _first(main, 'h1[class*="Hero_title__"]')
    if name is None:
        raise ValueError("direction title not found")
    description = _first(main, '[class*="Hero_description"]')
    about = _first(main, '[class*="About_description"]')
    projects = []
    for card in main.css('[class*="ProjectCard_card"]'):
        title = _first(card, 'h2[class*="ProjectCard_title__"]')
        text = _first(card, '[class*="ProjectCard_description"]')
        links = [
            {"text": one_line(a.text()), "url": a.attributes.get("href")}
            for a in card.css("a[href]")
        ]
        projects.append(
            {
                "name": one_line(title.text()) if title else "",
                "description": node_text(text) if text else "",
                "links": json.dumps(links, ensure_ascii=False) if links else None,
            }
        )
    return DirectionPage(
        name=one_line(name.text()),
        description=node_text(description) if description else "",
        about_text=node_text(about) if about else "",
        og_title=_meta(tree, "og:title"),
        projects=projects,
    )


def parse(ctx: ParseContext) -> ParseResult:
    result = ParseResult(SOURCE_ID, KINDS)
    sitemap = result.used(ctx.require(BASE_URL + "/sitemap.xml"))
    listing = result.used(ctx.require(BASE_URL + "/news"))
    sitemap_xml, listing_html = ctx.text(sitemap), ctx.text(listing)
    paths = list(
        dict.fromkeys(links_in_html(listing_html, "news") + links_in_sitemap(sitemap_xml, "news"))
    )
    classes: dict[str, tuple[str, str]] = {}
    for path in paths:
        snap = ctx.newest(BASE_URL + path)
        if snap is None:
            ctx.note(f"fund: no snapshot of {path}; skipped")
            continue
        result.used(snap)
        slug = path.rsplit("/", 1)[1]
        try:
            page = parse_news_page(ctx.text(snap))
        except ValueError as exc:
            raise ValueError(f"fund {path}: {exc}") from exc
        result.add(
            "fund_news",
            slug,
            {
                "slug": slug,
                "url": BASE_URL + path,
                "title": page.title,
                "og_title": page.og_title,
                "description": page.description,
                "date_text": page.date_text,
                "published_at": page.published_at,
                "page_type": page.page_type,
                "event_location": page.event_location,
                "event_period_text": page.event_period_text,
                "text": page.text,
            },
            snap,
        )
        classes[slug] = classify(NewsFacts(slug, page.title, page.page_type, page.text))

    directions = list(
        dict.fromkeys(
            links_in_sitemap(sitemap_xml, "directions") + links_in_html(listing_html, "directions")
        )
    )
    for path in directions:
        snap = ctx.newest(BASE_URL + path)
        if snap is None:
            ctx.note(f"fund: no snapshot of {path}; skipped")
            continue
        result.used(snap)
        slug = path.rsplit("/", 1)[1]
        page = parse_direction_page(ctx.text(snap))
        result.add(
            "fund_direction",
            slug,
            {
                "slug": slug,
                "url": BASE_URL + path,
                "name": page.name,
                "description": page.description,
                "about_text": page.about_text,
                "og_title": page.og_title,
            },
            snap,
        )
        for project in page.projects:
            result.add(
                "fund_project",
                f"{slug}|{project['name']}",
                {"direction_slug": slug, **project},
                snap,
            )
    result.info = {
        "news": sum(r.kind == "fund_news" for r in result.records),
        "directions": sum(r.kind == "fund_direction" for r in result.records),
        "projects": sum(r.kind == "fund_project" for r in result.records),
        "classes": classes,
    }
    return result
