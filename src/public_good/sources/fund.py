"""The fund «Выручаем» (https://выручаем.рф/): news and direction pages from the main site.

Not fetched: /help (personal fundraisers), /report2025, PDFs, and the API host.
The site has no /directions index page (404 on 2026-12-05); direction pages are taken
from the sitemap and from links on the fetched pages.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

from ..http import FUND_HOST
from . import FetchContext

SOURCE_ID = "fund"
BASE_URL = f"https://{FUND_HOST}"

_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")


def _section_path(href: str, section: str) -> str | None:
    """Return '/<section>/<slug>' for links into a site section, else None."""
    parts = urlsplit(urljoin(BASE_URL + "/", href))
    if parts.hostname not in (FUND_HOST, "выручаем.рф") or parts.query:
        return None
    path = parts.path.rstrip("/")
    if re.fullmatch(rf"/{section}/[^/]+", path):
        return path
    return None


def links_in_html(html: str, section: str) -> list[str]:
    """Distinct '/<section>/<slug>' paths linked from a page, in page order."""
    seen: dict[str, None] = {}
    for node in LexborHTMLParser(html).css("a[href]"):
        path = _section_path(node.attributes.get("href") or "", section)
        if path:
            seen.setdefault(path, None)
    return list(seen)


_COMMENT = re.compile(r"<!--.*?-->", re.S)


def main_content_key(raw: bytes) -> str:
    """The page's <main> element without scripts, templates and comments.

    The site streams its HTML (Next.js), so identical content comes back with metadata in
    different places and renumbered payload ids. <main> holds the title, date and text.
    """
    tree = LexborHTMLParser(raw.decode("utf-8", errors="replace"))
    main = tree.css_first("main")
    if main is None:
        return raw.decode("utf-8", errors="replace")
    for node in main.css("script, template, style, noscript"):
        node.decompose()
    return _COMMENT.sub("", main.html or "")


_ENTRY = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>\s*(?:<lastmod>\s*([^<\s]+)\s*</lastmod>)?")


def sitemap_content_key(raw: bytes) -> list[tuple[str, str]]:
    """Sitemap entries with the render-time lastmod values removed.

    Static pages carry the time the sitemap was generated as their lastmod, so every
    request returns new bytes. CMS items (news, help) carry their real update times.
    Values within 2 s of the newest lastmod in the file are treated as render time.
    """
    entries = _ENTRY.findall(raw.decode("utf-8", errors="replace"))
    stamps = [_parse_time(lastmod) for _, lastmod in entries if lastmod]
    newest = max((t for t in stamps if t is not None), default=None)
    key = []
    for loc, lastmod in entries:
        stamp = _parse_time(lastmod) if lastmod else None
        if stamp is not None and newest is not None and (newest - stamp).total_seconds() <= 2:
            lastmod = ""
        key.append((loc, lastmod))
    return key


def _parse_time(value: str) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def links_in_sitemap(xml: str, section: str) -> list[str]:
    seen: dict[str, None] = {}
    for loc in _LOC.findall(xml):
        path = _section_path(loc, section)
        if path:
            seen.setdefault(path, None)
    return list(seen)


def fetch(ctx: FetchContext) -> dict[str, object]:
    ctx.log("fund: sitemap and /news listing")
    sitemap = ctx.body(
        ctx.fetch(SOURCE_ID, BASE_URL + "/sitemap.xml", content_key=sitemap_content_key)
    )
    listing = ctx.body(ctx.fetch(SOURCE_ID, BASE_URL + "/news", content_key=main_content_key))
    sitemap_xml = sitemap.decode("utf-8") if sitemap else ""
    listing_html = listing.decode("utf-8") if listing else ""

    from_listing = links_in_html(listing_html, "news")
    from_sitemap = links_in_sitemap(sitemap_xml, "news")
    news = list(dict.fromkeys(from_listing + from_sitemap))
    only_sitemap = sorted(set(from_sitemap) - set(from_listing))
    if only_sitemap:
        ctx.note(f"fund: {len(only_sitemap)} news URLs in the sitemap but not in /news")
    ctx.log(
        f"fund: {len(from_listing)} news linked from /news, {len(from_sitemap)} in the "
        f"sitemap, {len(news)} in the union; fetching news pages"
    )

    failed = 0
    for path in news:
        snap = ctx.fetch(SOURCE_ID, BASE_URL + path, content_key=main_content_key)
        failed += snap.error is not None

    ctx.log("fund: direction pages")
    index = ctx.fetch(SOURCE_ID, BASE_URL + "/directions")
    index_html = ctx.store.read(index).decode("utf-8") if index.ok else ""
    directions = list(
        dict.fromkeys(
            links_in_html(index_html, "directions")
            + links_in_sitemap(sitemap_xml, "directions")
            + links_in_html(listing_html, "directions")
        )
    )
    for path in directions:
        snap = ctx.fetch(SOURCE_ID, BASE_URL + path, content_key=main_content_key)
        failed += snap.error is not None

    return {
        "news_listing": len(from_listing),
        "news_sitemap": len(from_sitemap),
        "news_union": len(news),
        "directions": len(directions),
        "directions_index_status": index.http_status,
        "failed": failed,
    }
