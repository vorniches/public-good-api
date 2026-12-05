from public_good.sources.x5_navigator import EXPECTED_PROJECTS, parse_navigation


def test_homepage_navigation_has_16_projects_and_75_regions(fixture_text):
    nav = parse_navigation(fixture_text("x5/index.html"))
    assert len(nav.projects) == 16
    assert len(nav.regions) == 75
    assert [p.slug for p in nav.projects] == list(EXPECTED_PROJECTS)


def test_navigation_entries_keep_source_names(fixture_text):
    nav = parse_navigation(fixture_text("x5/index.html"))
    assert nav.projects[0].name == "Фудшеринг"
    assert nav.projects[0].url == "https://x5region.ru/foodsharing"
    regions = {r.name: r.slug for r in nav.regions}
    assert regions["Алтайский край"] == "altay-kray"
    assert len(set(regions.values())) == 75
