"""X5 press center: one record per news item from the page-data JSON of the news list."""

from __future__ import annotations

import json
from datetime import datetime

from ..sources.x5_press import MAX_PAGES, PAGE_URL, SOURCE_ID, parse_news_page
from ..text import html_to_text, one_line
from . import ParseContext, ParseResult, StoredSnapshot

KINDS = ("press_item",)
ITEM_URL = "https://esg.x5.ru/ru/news/{slug}/"


def item_record(item: dict) -> dict[str, object]:
    program = item.get("program") or {}
    program_ids = item.get("programs") or []
    formats = [f.get("titleRu") for f in item.get("formats") or [] if f.get("titleRu")]
    pdf = item.get("pdfRu") or {}
    pub_date = item.get("pubDate") or ""
    published = datetime.fromisoformat(pub_date).date().isoformat() if pub_date else None
    return {
        "item_id": int(item["id"]),
        "slug": item.get("slug"),
        "url": ITEM_URL.format(slug=item["slug"]) if item.get("slug") else None,
        "pub_date": pub_date,
        "published_at": published,
        "title": one_line(item.get("titleRu")),
        "content_text": html_to_text(item.get("contentRu")),
        "pdf_url": pdf.get("url"),
        "program_tag": program.get("titleRu"),
        "program_tag_slug": program.get("slug"),
        "program_ids": json.dumps(program_ids) if program_ids else None,
        "formats": json.dumps(formats, ensure_ascii=False) if formats else None,
        "meta_keywords": item.get("metaKeywordsRu") or None,
    }


def parse(ctx: ParseContext) -> ParseResult:
    result = ParseResult(SOURCE_ID, KINDS)
    items: dict[int, tuple[dict, StoredSnapshot]] = {}
    declared = None
    for n in range(1, MAX_PAGES + 1):
        snap = ctx.newest(PAGE_URL.format(n=n))
        if snap is None:
            break
        page = parse_news_page(ctx.read(snap))
        if page is None or not page.items:
            break  # the end marker: past the last page the site returns its HTML shell
        result.used(snap)
        if n == 1:
            declared = page.total_count
        for item in page.items:
            item_id = int(item["id"])
            previous = items.get(item_id)
            # An item can shift to the next page between fetches; the newest snapshot wins.
            if previous is None or snap.fetched_at > previous[1].fetched_at:
                items[item_id] = (item, snap)
    if not items:
        raise ValueError("x5_press: no news list pages in the snapshot store")
    for item_id, (item, snap) in sorted(items.items()):
        result.add("press_item", str(item_id), item_record(item), snap)
    if declared is not None and declared != len(items):
        ctx.note(f"x5_press: the site declares {declared} items, {len(items)} distinct ids parsed")
    result.info = {"pages": len(result.snapshots), "items": len(items), "declared": declared}
    return result
