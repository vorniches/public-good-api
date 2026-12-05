"""Source registry and shared fetch context."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ..http import PoliteClient
from ..snapshots import Snapshot, SnapshotStore

TOCHNO_LICENSE = "CC BY 4.0"
TOCHNO_ROBOTS = (
    "robots.txt disallows /api/, /map/, /indicators for all clients and the whole site for "
    "named AI crawlers; only dataset .md pages and their published file links are used. "
    "Content-Signal: search=yes, ai-input=yes, ai-train=no"
)
TOCHNO_TERMS = "Citation block: 'Условия использования: Creative Commons BY 4.0'"

SOURCES: list[dict[str, str]] = [
    {
        "id": "x5_navigator",
        "name": "Навигатор Х5",
        "base_url": "https://x5region.ru/",
        "license": "",
        "terms_note": "Footer: '© ПАО «Корпоративный центр ИКС 5» Все права защищены'. "
        "Republication agreed by the project (master plan, decision 2)",
        "robots_note": "robots.txt allows content pages; sitemap.xml returns 403. "
        "403 observed at about 0.3 s between requests; 5 s spacing used",
    },
    {
        "id": "x5_press",
        "name": "Пресс-центр X5 (esg.x5.ru)",
        "base_url": "https://esg.x5.ru/ru/news/",
        "license": "",
        "terms_note": "No reuse terms stated on the pages checked. "
        "Republication agreed by the project (master plan, decision 2)",
        "robots_note": "/robots.txt returns the site's HTML shell; no rules published",
    },
    {
        "id": "fund",
        "name": "Благотворительный фонд «Выручаем»",
        "base_url": "https://выручаем.рф/",
        "license": "",
        "terms_note": "'© 2026 Благотворительный фонд «Выручаем». Все права защищены'. "
        "Republication agreed by the project (master plan, decision 2)",
        "robots_note": "Main site allows all except URLs with a query string and /404/. "
        "The API host api.выручаем.рф is Disallow: / and is not used",
    },
    {
        "id": "tochno_catalog",
        "name": "Если быть точным: каталог наборов данных",
        "base_url": "https://tochno.st/datasets",
        "license": "",
        "terms_note": "Catalog page only; licenses are stated per dataset",
        "robots_note": TOCHNO_ROBOTS,
    },
    {
        "id": "tochno_pres_grants",
        "name": "Если быть точным: pres_grants",
        "base_url": "https://tochno.st/datasets/pres_grants",
        "license": TOCHNO_LICENSE,
        "terms_note": TOCHNO_TERMS + ". File served from a /latest/ URL overwritten in place",
        "robots_note": TOCHNO_ROBOTS,
    },
    {
        "id": "tochno_regions_collection",
        "name": "Если быть точным: regions_collection",
        "base_url": "https://tochno.st/datasets/regions_collection",
        "license": TOCHNO_LICENSE,
        "terms_note": TOCHNO_TERMS,
        "robots_note": TOCHNO_ROBOTS,
    },
    {
        "id": "tochno_mun_demography",
        "name": "Если быть точным: mun_demography",
        "base_url": "https://tochno.st/datasets/mun_demography",
        "license": TOCHNO_LICENSE,
        "terms_note": TOCHNO_TERMS,
        "robots_note": TOCHNO_ROBOTS,
    },
    {
        "id": "tochno_settlements",
        "name": "Если быть точным: settlements",
        "base_url": "https://tochno.st/datasets/settlements",
        "license": TOCHNO_LICENSE,
        "terms_note": TOCHNO_TERMS,
        "robots_note": TOCHNO_ROBOTS,
    },
]


@dataclass
class FetchContext:
    client: PoliteClient
    store: SnapshotStore
    log: Callable[[str], None] = print
    notes: list[str] = field(default_factory=list)

    def fetch(self, source_id: str, url: str, **kwargs: object) -> Snapshot:
        snap = self.store.fetch(self.client, source_id, url, **kwargs)
        if snap.error:
            state = f"FAILED ({snap.error})"
        elif snap.reused:
            state = f"unchanged ({snap.reuse_basis})"
        else:
            state = "new blob" if snap.new_blob else "known blob"
        self.log(f"  {url} -> {state}")
        return snap

    def body(self, snap: Snapshot) -> bytes | None:
        """Body of this snapshot, or of the last good one if this attempt failed."""
        if snap.ok:
            return self.store.read(snap)
        previous = self.store.last_good(snap.url)
        if previous is None:
            return None
        self.note(
            f"{snap.url}: fetch failed, using snapshot {previous.id} from {previous.fetched_at}"
        )
        return self.store.read(previous)

    def note(self, text: str) -> None:
        self.notes.append(text)
        self.log(f"  note: {text}")
