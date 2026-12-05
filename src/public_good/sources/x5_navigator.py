"""X5 Navigator (https://x5region.ru/): homepage and the project pages.

Region pages are not part of v1 and are not fetched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import FetchContext

SOURCE_ID = "x5_navigator"
BASE_URL = "https://x5region.ru"

EXPECTED_PROJECTS = (
    "foodsharing",
    "certificates",
    "kidsclub",
    "collectingfoodaid",
    "volunteering",
    "Helpingout",
    "safety",
    "communities",
    "Adventure",
    "franchising",
    "Discounts",
    "buylocal",
    "fish",
    "farmers",
    "schoolofnutrition",
    "techplatform",
)

_ENTRY = re.compile(r"\{\s*name:\s*'((?:[^'\\]|\\.)*)'\s*,\s*url:\s*'([^']*)'\s*\}")


@dataclass(frozen=True)
class NavEntry:
    name: str
    slug: str

    @property
    def url(self) -> str:
        return f"{BASE_URL}/{self.slug}"


@dataclass(frozen=True)
class Navigation:
    projects: list[NavEntry]
    regions: list[NavEntry]


def _block(js: str, key: str) -> str:
    match = re.search(rf"\b{key}\s*:\s*\[", js)
    if match is None:
        raise ValueError(f"navigation list '{key}' not found")
    end = js.find("]", match.end())
    return js[match.end() : end]


def parse_navigation(html: str) -> Navigation:
    """Read the project and region lists from the navigation script on the homepage."""

    def entries(key: str) -> list[NavEntry]:
        return [
            NavEntry(name=name.replace("\\'", "'"), slug=url.strip("/"))
            for name, url in _ENTRY.findall(_block(html, key))
        ]

    return Navigation(projects=entries("projects"), regions=entries("regions"))


def fetch(ctx: FetchContext) -> dict[str, object]:
    ctx.log("x5-navigator: homepage")
    home = ctx.fetch(SOURCE_ID, BASE_URL + "/")
    body = ctx.body(home)
    if body is None:
        ctx.note("x5_navigator: homepage unavailable and no earlier snapshot; nothing fetched")
        return {"projects": 0, "regions": 0}

    nav = parse_navigation(body.decode("utf-8"))
    slugs = [p.slug for p in nav.projects]
    missing = sorted(set(EXPECTED_PROJECTS) - set(slugs))
    extra = sorted(set(slugs) - set(EXPECTED_PROJECTS))
    if missing or extra:
        ctx.note(
            f"x5_navigator: project list differs from the expected 16: "
            f"missing {missing}, new {extra}"
        )
    ctx.log(
        f"x5-navigator: {len(nav.projects)} projects, {len(nav.regions)} regions "
        "in navigation; fetching project pages"
    )

    failed = 0
    for project in nav.projects:
        snap = ctx.fetch(SOURCE_ID, project.url)
        failed += snap.error is not None
    return {"projects": len(nav.projects), "regions": len(nav.regions), "failed": failed}
