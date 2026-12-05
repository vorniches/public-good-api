"""X5 press center (https://esg.x5.ru/): the Gatsby page-data JSON of the news list.

PDFs are not downloaded; v1 stores their links.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import FetchContext

SOURCE_ID = "x5_press"
PAGE_URL = "https://esg.x5.ru/page-data/ru/news/page/{n}/page-data.json"
MAX_PAGES = 1000  # safety stop; the list had 95 pages on 2026-12-05


@dataclass(frozen=True)
class NewsPage:
    page: int
    pages_count: int | None
    total_count: int | None
    items: list[dict]


def parse_news_page(raw: bytes) -> NewsPage | None:
    """Parse one page of the news list; None when the body is not page data.

    A page past the end returns HTTP 200 with the site's HTML shell, not a 404.
    """
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or "result" not in data:
        return None
    context = data["result"]["pageContext"]
    articles = context.get("articles") or {}
    return NewsPage(
        page=context.get("page") or articles.get("page"),
        pages_count=articles.get("pagesCount"),
        total_count=articles.get("count"),
        items=list(articles.get("results") or []),
    )


def fetch(ctx: FetchContext) -> dict[str, object]:
    ctx.log("x5-press: news list pages")
    pages = items = 0
    declared_pages = declared_items = None
    ids: set[int] = set()
    for n in range(1, MAX_PAGES + 1):
        snap = ctx.fetch(SOURCE_ID, PAGE_URL.format(n=n))
        if snap.http_status == 404:
            break
        if snap.error:
            ctx.note(f"x5_press: page {n} failed ({snap.error}); stopping the walk")
            break
        page = parse_news_page(ctx.store.read(snap))
        if page is None or not page.items:
            break
        pages += 1
        items += len(page.items)
        ids.update(item["id"] for item in page.items)
        if n == 1:
            declared_pages, declared_items = page.pages_count, page.total_count
    if declared_items is not None and declared_items != len(ids):
        ctx.note(f"x5_press: site declares {declared_items} items, {len(ids)} distinct ids fetched")
    return {
        "pages": pages,
        "items": items,
        "distinct_ids": len(ids),
        "declared_pages": declared_pages,
        "declared_items": declared_items,
    }
