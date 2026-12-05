"""Если быть точным (https://tochno.st/): dataset pages and their data files.

File links are read from each dataset's .md page, never guessed. One format per dataset,
Parquet where offered. /latest/ URLs are checked with HEAD before downloading.
"""

from __future__ import annotations

import re

from . import FetchContext

CATALOG_URL = "https://tochno.st/datasets.md"
DATASET_URL = "https://tochno.st/datasets/{name}.md"
STORAGE_PREFIX = "https://storage.yandexcloud.net/"

DATASETS = {
    "pres_grants": "tochno_pres_grants",
    "regions_collection": "tochno_regions_collection",
    "mun_demography": "tochno_mun_demography",
    "settlements": "tochno_settlements",
}

# Preferred file per dataset, most preferred first: a bare .parquet file, a Parquet zip,
# then a CSV zip. Section archives of regions_collection (data_01_...zip) match none.
PREFERENCE = (
    re.compile(r"/data_[a-z_]+_\d+(?:_v\d+)?\.parquet$"),
    re.compile(r"/data_[a-z_]+_\d+(?:_v\d+)?_parquet\.zip$"),
    re.compile(r"/data_[a-z_]+_\d+(?:_v\d+)?_csv\.zip$"),
)

_URL = re.compile(r"https://storage\.yandexcloud\.net/[^\s)\]\"'<>]+")


def file_links(markdown: str) -> list[str]:
    """Every distinct storage file URL on a dataset .md page, in page order."""
    return list(dict.fromkeys(_URL.findall(markdown)))


def choose_file(links: list[str]) -> str | None:
    for pattern in PREFERENCE:
        matches = [url for url in links if pattern.search(url)]
        if matches:
            return matches[0]
    return None


def fetch(ctx: FetchContext) -> dict[str, object]:
    ctx.log("tochno: catalog and dataset pages")
    catalog = ctx.fetch("tochno_catalog", CATALOG_URL)
    catalog_md = (ctx.body(catalog) or b"").decode("utf-8")
    result: dict[str, object] = {"failed": int(catalog.error is not None)}

    for name, source_id in DATASETS.items():
        if catalog_md and f"/datasets/{name}" not in catalog_md:
            ctx.note(f"tochno: dataset {name} is not listed in datasets.md")
        page = ctx.fetch(source_id, DATASET_URL.format(name=name))
        result["failed"] += page.error is not None
        markdown = (ctx.body(page) or b"").decode("utf-8")
        url = choose_file(file_links(markdown))
        if url is None:
            ctx.note(f"tochno: no data file link found for {name}")
            result[name] = None
            continue
        ctx.log(f"tochno: {name} -> {url}")
        snap = ctx.fetch(source_id, url, head_first="/latest/" in url)
        result["failed"] += snap.error is not None
        result[name] = url.rsplit("/", 1)[-1]
    return result
