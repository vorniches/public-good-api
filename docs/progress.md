# Progress

Implementation sessions: docs/implementation/1-4. Each session updates its own section and commits.

## Session 1: skeleton and raw data
Status: done

What is done:
- Research files preserved in `data/research-2026-12-05/` (gitignored, 665 MB): `x5/`, `vy/`, `scripts/`, `habr/`, `tochno/ds/`, `tochno/*.md|txt|xml`, `tochno/raw/`. `tochno/raw/pres_grants.zip` (565,342,958 bytes, the 2026-09-01 CSV) is among them. `tochno/x/` was skipped as planned.
- Repository skeleton: `uv` project on Python 3.14 (newest release that `duckdb`, `selectolax` and `mcp` all install on), CLI `uv run public-good {fetch,status}`, layout as in the session document.
- `src/public_good/schema.sql`: every table from master plan section 4, schema version `1.0.0`.
- Snapshot store (`snapshots.py`): content-addressed blobs in `data/blobs/sha256/<ab>/<hash>`, state in SQLite `data/state.db` (same DDL as `schema.sql`), one `snapshot` row per request including failures, conditional requests, HEAD-first for `/latest/` URLs, resumable downloads (Range + If-Range) for interrupted bodies.
- Polite client (`http.py`): User-Agent `public-good-api/0.1 (+https://github.com/vorniches/public-good-api)`, x5region.ru 5 s and other hosts 1 s between requests, retries on 403/429/5xx (X5 403 waits 20 s, at most 3 retries), 404 not retried, robots.txt with `*` and `$` wildcards, hard block on `api.выручаем.рф`, `tochno.st/api/` and query strings on the fund site.
- Fetchers for X5 Navigator, X5 press center, fund, tochno.st.

Acceptance:
1. `uv run pytest`: 36 passed. `uv run ruff check`: clean.
2. `uv run public-good fetch all` completes. Snapshot rows per source and run (rows / failures / reused body):

   | Source | Run 1 | Run 2 | Run 3 | Run 4 |
   |---|---|---|---|---|
   | x5_navigator | 17 / 0 / 0 | 17 / 0 / 5 | 17 / 0 / 4 | 17 / 0 / 7 |
   | x5_press | 96 / 0 / 0 (crashed after page 96) | 96 / 0 / 96 | 96 / 0 / 96 | 96 / 0 / 96 |
   | fund | 296 / 1 / 0 | 296 / 1 / 0 | 296 / 1 / 9 | 296 / 1 / 42 |
   | tochno_catalog | 1 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 |
   | tochno_pres_grants | 2 / 1 / 0 (read timeout) | 2 / 0 / 0 | 2 / 0 / 1 | 2 / 0 / 1 |
   | tochno_regions_collection | 2 / 0 / 0 | 2 / 0 / 1 | 2 / 0 / 1 | 2 / 0 / 1 |
   | tochno_mun_demography | 2 / 0 / 0 | 2 / 0 / 1 | 2 / 0 / 1 | 2 / 0 / 1 |
   | tochno_settlements | 2 / 0 / 0 | 2 / 0 / 1 | 2 / 0 / 1 | 2 / 0 / 1 |
   | New blobs | 416 | 75 | 1 | 0 |

   "Reused body" means a 304, an unchanged HEAD, or the same content key; the other successful rows got byte-identical bodies (known blobs) or new ones. The one fund failure in every run is `/directions`, which returns 404 (see deviations). Run 1 failed on two bugs fixed before run 2: the press center's page 96 returns the HTML shell with status 200, and an interrupted 952 MB download was not resumed.
3. Counts (run 2 onward):
   - X5: homepage plus 16 project pages; navigation lists 16 projects (the expected set) and 75 regions.
   - Press center: 95 pages, 944 items, 944 distinct ids; the site declares 95 pages and 944 items. Page 96 is requested once per run as the end marker.
   - Fund: 290 news URLs linked from `/news`, 100 news URLs in the sitemap (all among the 290), all 290 fetched; 3 direction pages.
   - tochno.st: `datasets.md`, 4 dataset `.md` pages, 4 data files:
     - `pres_grants`: `data_pres_grants_114_parquet.zip`, 952,288,240 bytes, Last-Modified 2026-09-01 (the same version as the research CSV). The Parquet inside has 195,553 rows, `req_num` unique, winner `True` 36,651 / `False` 158,855 / empty 47, matching source-research.md.
     - `regions_collection`: `data_regions_collection_102_v20260313.parquet`, 1,969,010 rows.
     - `mun_demography`: `data_mun_demography_123_v20261126_parquet.zip` (a newer version than the research copy).
     - `settlements`: `data_settlements_115_v20240326_csv.zip`.
4. A repeated `fetch all` adds snapshot rows and no new blobs for unchanged content: run 4 added 418 rows and 0 new blobs. Runs 2 and 3 still produced new blobs for the fund site, which led to the content keys described below; those blobs remain in the store.
5. Research files preserved (see above).
6. Network check: done on 2026-12-05 from a GitHub-hosted runner ([run 47544309100](https://github.com/vorniches/public-good-api/actions/runs/47544309100)); every host answered 200.

Network check (per host), GitHub-hosted runner `ubuntu-latest`, 2026-12-05:

| Host | Request | Status |
|---|---|---|
| x5region.ru | GET `/` | 200 |
| esg.x5.ru | GET `/page-data/ru/news/page/1/page-data.json` | 200 |
| выручаем.рф | GET `/sitemap.xml` | 200 |
| tochno.st | GET `/datasets.md` | 200 |
| storage.yandexcloud.net | HEAD on the `settlements` CSV zip | 200 |

All sources can be fetched from GitHub Actions; no import has to move to the serving VM or a local machine. One request per host does not show how a host reacts to a full run (for example X5 rate limiting), so the first scheduled run in session 4 is the real test.

Deviations from the session document:
- Python 3.14 instead of 3.12 (the document asks for the newest supported version).
- The fund has no `/directions` index page (404). Direction pages come from the sitemap and the site navigation (3 pages). The 404 is requested and recorded each run so that an index page appearing later is noticed; it makes every run's status `partial`.
- The fund site streams its HTML (Next.js): identical articles come back with different bytes (metadata position, renumbered payload ids). Fund pages are therefore compared by their `<main>` element (scripts, templates and comments removed); the sitemap is compared without the render-time `lastmod` that its 10 static pages carry. When the content key matches, the row reuses the earlier blob with `reuse_basis = 'same_content'`. Raw bytes are still what is stored.
- `snapshot` gained columns beyond master plan section 4: `run_id`, `method`, `error`, `content_type`, `content_length`, `reuse_basis` (`not_modified`, `head_unchanged`, `same_content`). New table `fetch_run`. `source_record` gained `source_id` and `record_kind`; `document` gained `pdf_url`, `source_tag`, `text`; `grant_application` gained `project_title` and `source_record_id`; `observation` gained `breakdown` and `value_text`; `program` gained `source_record_id`. All part of schema `1.0.0` as first written.
- An eighth `source` row, `tochno_catalog`, owns the `datasets.md` snapshots.
- The `pres_grants` Parquet zip (952 MB) is larger than the CSV zip in the research copy (565 MB). It has the same 29 columns, including the application texts (`description`, `goal`, `tasks`, `soc_signif`, ...), in 8 row groups. Session 2 reads only the structured columns.
- Region pages are not fetched (as planned); the research copy keeps them.

Open items for the next session:
- Repository: https://github.com/vorniches/public-good-api (public, branch `main`).
- A `fetch all` run sends about 300 fund requests at 1 s spacing and 18 X5 requests at 5 s spacing. A run with an unchanged `pres_grants` sends only a HEAD for it.
- Fixtures for session 2 parsers are in `tests/fixtures/`: X5 homepage, `foodsharing`, `safety`, `communities`; fund `/news`, one news page, sitemap; press center page 1 JSON; four tochno.st `.md` pages.
- Local `data/state.db.bak-before-reuse-basis` is the state database before the `reused` column was replaced by `reuse_basis`; it can be deleted.

## Session 2: parsing and reference spine
Status: not started

## Session 3: links and release
Status: not started

## Session 4: interfaces and schedule
Status: not started
