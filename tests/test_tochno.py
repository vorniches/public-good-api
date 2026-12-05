import pytest

from public_good.sources.tochno import choose_file, file_links

BASE = "https://storage.yandexcloud.net/tochno-st-catalog/"


@pytest.mark.parametrize(
    ("dataset", "expected"),
    [
        (
            "pres_grants",
            "PresGrantFund/data_pres_grants_114_auto/latest/data_pres_grants_114_parquet.zip",
        ),
        (
            "regions_collection",
            "Rosstat/data_regions_collection_102_v20260313/"
            "data_regions_collection_102_v20260313.parquet",
        ),
        (
            "mun_demography",
            "Rosstat/data_mun_demography_123_v20261126/"
            "data_mun_demography_123_v20261126_parquet.zip",
        ),
        (
            "settlements",
            "Rosstat/data_settlements_115_v20240326/data_settlements_115_v20240326_csv.zip",
        ),
    ],
)
def test_dataset_page_gives_the_preferred_file(fixture_text, dataset, expected):
    links = file_links(fixture_text(f"tochno/{dataset}.md"))
    assert links, "no file links found"
    assert all(link.startswith(BASE) for link in links)
    assert choose_file(links) == BASE + expected


def test_pres_grants_lists_every_format(fixture_text):
    names = {link.rsplit("/", 1)[-1] for link in file_links(fixture_text("tochno/pres_grants.md"))}
    assert {
        "data_pres_grants_114_csv.zip",
        "data_pres_grants_114_parquet.zip",
        "data_pres_grants_114_xlsx.zip",
    } <= names


def test_csv_zip_is_the_fallback():
    links = [BASE + "x/data_pres_grants_114_xlsx.zip", BASE + "x/data_pres_grants_114_csv.zip"]
    assert choose_file(links) == links[1]
    assert choose_file([BASE + "x/description.pdf"]) is None
