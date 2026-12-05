from public_good.sources.fund import links_in_html, links_in_sitemap, sitemap_content_key


def test_news_listing_links(fixture_text):
    links = links_in_html(fixture_text("fund/news.html"), "news")
    assert len(links) == 290
    assert all(link.startswith("/news/") for link in links)
    assert "/news/vyruchaem-vmeste-28-30-maya-itogi" in links
    assert "/news/komanda-x5-group-stala-samoj-bol'shoj-na-zabege-radi-zhizni" in links


def test_sitemap_news_and_directions(fixture_text):
    sitemap = fixture_text("fund/sitemap.xml")
    # 101 sitemap entries under /news, one of them the listing page itself
    assert len(links_in_sitemap(sitemap, "news")) == 100
    assert links_in_sitemap(sitemap, "directions") == [
        "/directions/product-help",
        "/directions/comfortable-and-safe-environment",
        "/directions/health-and-proper-food",
    ]


def test_links_with_query_strings_or_other_hosts_are_ignored():
    html = (
        '<a href="/news/a">a</a>'
        '<a href="/news/b?utm_source=x">b</a>'
        '<a href="https://example.org/news/c">c</a>'
        '<a href="https://xn--80adk2ars2a3a.xn--p1ai/news/d/">d</a>'
        '<a href="/news">listing</a>'
    )
    assert links_in_html(html, "news") == ["/news/a", "/news/d"]


def test_sitemap_key_ignores_render_time_lastmod():
    def sitemap(render_time: str, news_time: str) -> bytes:
        return (
            f"<urlset><url><loc>https://x/about</loc><lastmod>{render_time}</lastmod></url>"
            f"<url><loc>https://x/news/a</loc><lastmod>{news_time}</lastmod></url></urlset>"
        ).encode()

    a = sitemap("2026-12-05T15:17:21.726Z", "2026-11-11T10:00:00.000Z")
    b = sitemap("2026-12-05T15:52:53.659Z", "2026-11-11T10:00:00.000Z")
    c = sitemap("2026-12-05T15:52:53.659Z", "2026-12-01T09:00:00.000Z")
    assert sitemap_content_key(a) == sitemap_content_key(b)
    assert sitemap_content_key(b) != sitemap_content_key(c)


def test_sitemap_key_on_fixture(fixture_text):
    key = sitemap_content_key(fixture_text("fund/sitemap.xml").encode())
    assert len(key) == 217
    assert sum(1 for _, lastmod in key if lastmod == "") == 10
