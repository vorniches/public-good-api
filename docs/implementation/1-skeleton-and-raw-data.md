# Session 1 of 4: skeleton and raw data

Start a new session with: "Execute docs/implementation/1-skeleton-and-raw-data.md".

| | |
|---|---|
| Master plan phases | 0 (network check), 2 (fetch part) |
| Depends on | Nothing. This is the first session |
| Hands off to | [2-parsing-and-reference.md](2-parsing-and-reference.md) |
| Read first | [master-plan.md](../master-plan.md) sections 3, 4, 6, 9, 11; [source-research.md](../source-research.md) sections 1, 2, 3, 7.1 |

## Goal

A repository with a working skeleton, and every v1 source downloaded into immutable local snapshots. After this session, nothing a source changes or removes can take away what was already fetched.

No parsing into tables in this session beyond what discovery needs (lists of URLs).

## Rules for this session

- Language: code, identifiers, comments, commit messages and internal docs in English. `README.md` in Russian. Source values are never translated.
- Commits: English messages, ending with the `Co-Authored-By: Claude` trailer (project rule).
- Polite fetching (master plan section 6): honest User-Agent with the repository URL; `x5region.ru` at least 5 s between requests; follow `robots.txt`. Never request `api.выручаем.рф` or `tochno.st/api/`. No query strings on the fund site (its robots rules forbid them).
- Ask the owner before anything outward-facing: creating the GitHub repository, pushing, running workflows.

## Tasks

### 1. Preserve the research files

The research downloads live in a temporary directory that a reboot can clear:
`/private/tmp/claude-501/s/672008214757/scratchpad`

1. If it exists, copy into `data/research-2026-12-05/` (gitignored): `x5/`, `vy/`, `scripts/`, `habr/`, `tochno/ds/`, `tochno/*.md`, `tochno/*.txt`, `tochno/*.xml`, `tochno/raw/`. Skip `tochno/x/` (extracted copies, several GB).
2. `tochno/raw/pres_grants.zip` matters most: the source serves it from a `/latest/` URL that is overwritten in place, so this is the only copy of the 2026-09-01 version.
3. If the directory is gone, record that in `docs/progress.md` and continue; every source can be fetched again.

### 2. Repository skeleton

1. `git init`; `.gitignore` with `data/`, virtualenv, caches.
2. `pyproject.toml` with `uv`: newest Python that `duckdb`, `selectolax` and the official `mcp` SDK support (at least 3.12). Dependencies for now: `httpx`, `selectolax`, `duckdb`, `pyarrow`, `typer` (CLI); dev: `pytest`, `ruff`.
3. Layout:

```
src/public_good/
  cli.py              # entry point: `uv run public-good ...`
  http.py             # shared polite client
  snapshots.py        # content-addressed snapshot store
  schema.sql          # full schema from master plan section 4
  sources/
    x5_navigator.py
    x5_press.py
    fund.py
    tochno.py
curated/              # reviewed mapping files (filled in sessions 2 and 3)
tests/
  fixtures/           # small stored pages for offline parser tests
docs/
data/                 # gitignored: snapshots, staging, builds
```

4. `README.md` in Russian: two paragraphs on what the project is, a note that it is under construction, a link to `docs/master-plan.md`.
5. `docs/progress.md` from the template at the end of this file.

### 3. Schema

Write `src/public_good/schema.sql` with every table from master plan section 4, including the dates section. Schema version `1.0.0`. Later sessions may amend it; each amendment is noted in `docs/progress.md`.

Tables used in this session: `source`, `snapshot`. Seed `source` with one row per source and sub-source: `x5_navigator`, `x5_press`, `fund`, `tochno_pres_grants`, `tochno_regions_collection`, `tochno_mun_demography`, `tochno_settlements`, with base URL, license and robots notes from source-research.md.

### 4. Snapshot store and HTTP client

- Content-addressed storage: `data/blobs/sha256/<ab>/<hash>`; identical content is stored once.
- A local SQLite or DuckDB file `data/state.db` holds `source` and `snapshot` rows: url, fetched_at (UTC), http_status, etag, last_modified, content_sha256, storage_path, run_id.
- One `snapshot` row per fetch attempt, including failures (status and error), so staleness can be computed later.
- Conditional requests with `If-None-Match` / `If-Modified-Since` where the source supports them.
- Per-host minimum delay (x5region.ru 5 s, others 1 s). Retries with backoff on 403, 429 and 5xx: for X5 a 403 waits 20 s, at most 3 retries. A 404 is recorded, not retried.

### 5. Fetchers

CLI: `uv run public-good fetch {x5-navigator|x5-press|fund|tochno|all}`.

**X5 Navigator** (`https://x5region.ru/`)

1. Homepage. Discover the project list and the region list from the navigation JS (`regions: [{ name, url }]`).
2. The 16 project pages: foodsharing, certificates, kidsclub, collectingfoodaid, volunteering, Helpingout, safety, communities, Adventure, franchising, Discounts, buylocal, fish, farmers, schoolofnutrition, techplatform. If discovery finds a different set, fetch what is discovered and record the difference.
3. Region pages are not in v1 and are not fetched; the research copy keeps them.

**X5 press center** (`https://esg.x5.ru/`)

1. `https://esg.x5.ru/page-data/ru/news/page/{n}/page-data.json` from `n = 1` until a page is missing or empty. Expected: 95 pages, 944 items as of 2026-12-05.
2. PDFs are not downloaded (v1 stores their links).

**Fund** (`https://выручаем.рф/`, punycode `xn--80adk2ars2a3a.xn--p1ai`)

1. `sitemap.xml` and the `/news` listing page; the union of news URLs (290 linked from `/news` as of 2026-12-05).
2. Every news page HTML.
3. `/directions` and the pages it links to.
4. Not fetched: `/help`, `/report2025`, PDFs, the API host.

**tochno.st**

1. `https://tochno.st/datasets.md` and `https://tochno.st/datasets/<name>.md` for `pres_grants`, `regions_collection`, `mun_demography`, `settlements`.
2. Read the file links from each `.md` page (never guess them). Download one format per dataset, Parquet where offered: `regions_collection` (the single `.parquet` file), `mun_demography` (parquet zip), `settlements` (csv zip), `pres_grants` (parquet zip if present, else csv zip).
3. For `/latest/` URLs (`pres_grants`), use a HEAD request first and download only when the ETag or Last-Modified changed.

### 6. Network check (phase 0)

1. With the owner's confirmation: create the public GitHub repository `public-good-api` with `gh repo create`, push.
2. Add `.github/workflows/network-check.yml` (manual trigger): from a GitHub-hosted runner, request one URL per host (x5region.ru homepage, one esg.x5.ru page-data JSON, the fund `sitemap.xml`, `tochno.st/datasets.md`, a HEAD on one `storage.yandexcloud.net` file) and print the status codes.
3. Record the result per host in `docs/progress.md`. A host that fails from the runner is fetched from the serving VM or a local machine in session 4; nothing else changes.
4. If the owner postpones creating the repository, record the check as pending; session 4 depends on it, sessions 2 and 3 do not.

### 7. Tests

- `tests/fixtures/`: copy from the research files the X5 homepage, `foodsharing.html` (chips with `data-style`), `safety.html` (chips by CSS color only), `communities.html`; the fund `/news` listing and one news page; the four tochno.st `.md` pages. If the research copy is gone, take them from this session's snapshots.
- Tests: discovery on the X5 homepage gives 16 projects and 75 regions; the fund `/news` listing gives the expected link count; tochno.st `.md` parsing finds the file URLs; the HTTP client respects delays and retries (with `httpx.MockTransport`, no network).

## Acceptance

1. `uv run pytest` and `uv run ruff check` pass.
2. `uv run public-good fetch all` completes; `docs/progress.md` lists, per source, the number of snapshots and failures.
3. Counts: X5 homepage plus 16 project pages; 95 press center pages (944 items); every fund news URL from the listing; 4 tochno.st `.md` pages plus their data files.
4. Running `fetch all` a second time adds snapshot rows but no new blobs for unchanged content.
5. The research files are preserved in `data/research-2026-12-05/`, or their loss is recorded.
6. Network check result recorded, or recorded as pending with the reason.

## Hand-off

Update `docs/progress.md` (session 1 section) with: what is done, acceptance results with numbers, deviations from this document, open items. Commit. Session 2 starts from that file.

## Template for docs/progress.md

```markdown
# Progress

Implementation sessions: docs/implementation/1-4. Each session updates its own section and commits.

## Session 1: skeleton and raw data
Status: not started | in progress | done
Acceptance:
- ...
Network check (per host): ...
Deviations from the session document: ...
Open items for the next session: ...

## Session 2: parsing and reference spine
Status: not started

## Session 3: links and release
Status: not started

## Session 4: interfaces and schedule
Status: not started
```
