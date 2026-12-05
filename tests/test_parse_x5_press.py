import json

from public_good.parsers.x5_press import item_record


def test_item_record(fixture_text):
    data = json.loads(fixture_text("x5_press/page-1.json"))
    item = data["result"]["pageContext"]["articles"]["results"][0]
    rec = item_record(item)
    assert rec["item_id"] == 1068
    assert rec["slug"] == "011226"
    assert rec["url"] == "https://esg.x5.ru/ru/news/011226/"
    assert rec["pub_date"] == "2026-12-01T13:00:00+03:00"
    assert rec["published_at"] == "2026-12-01"
    assert rec["title"] == "X5 стала лидером корпоративной благотворительности"
    assert rec["pdf_url"] == "https://esg.x5.ru/media/pdfs/011226_ru.pdf"
    assert rec["program_tag"] == "Общая новость"
    assert rec["program_tag_slug"] == "common-news"
    assert rec["content_text"].startswith("Х5 получила наивысшую оценку (А+)")
    assert "&laquo;" not in rec["content_text"] and "<p>" not in rec["content_text"]


def test_every_item_on_page_has_id_date_and_tag(fixture_text):
    data = json.loads(fixture_text("x5_press/page-1.json"))
    records = [item_record(i) for i in data["result"]["pageContext"]["articles"]["results"]]
    assert len(records) == 10
    assert all(r["item_id"] and r["published_at"] and r["program_tag"] for r in records)
