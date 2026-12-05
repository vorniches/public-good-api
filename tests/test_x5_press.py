from public_good.sources.x5_press import parse_news_page


def test_news_page_items_and_totals(fixture_text):
    page = parse_news_page(fixture_text("x5_press/page-1.json").encode())
    assert page.page == 1
    assert page.pages_count == 95
    assert page.total_count == 944
    assert len(page.items) == 10
    first = page.items[0]
    assert {"id", "slug", "pubDate", "titleRu", "contentRu", "program"} <= first.keys()


def test_html_shell_past_the_last_page_is_not_page_data():
    assert parse_news_page(b"<!DOCTYPE html><html><body></body></html>") is None
    assert parse_news_page(b"{}") is None
