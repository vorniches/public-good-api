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
Status: done

What is done:
- Staging database `data/staging.duckdb` (`staging.py`): `source_record` plus one typed table per record kind (`stg_x5_project`, `stg_x5_chip`, `stg_x5_shelf_item`, `stg_press_item`, `stg_fund_news`, `stg_fund_direction`, `stg_fund_project`, `stg_rc_object`, `stg_rc_observation`, `stg_settlement`, `stg_mun_demography`, `stg_grant_application`). Typed tables keep the payload of every version; `current_*` views show the latest version of each record that is not removed.
- Upsert by natural key: an unchanged hash moves `last_seen_at` and `last_snapshot_id`; a changed hash adds a version and keeps the old one; a record missing from a parse of new snapshots gets `missing_count + 1`, and `removed_at` at the second such parse in a row. Observation times are snapshot `fetched_at` values, never parse times, so re-parsing the same snapshots changes nothing.
- Derived tables rebuilt on every parse: `territory`, `territory_alias`, `indicator`, `organization`, `organization_name`, `fund_news_class`, `parse_input`. Views in the shape of master plan section 4: `program`, `presence_claim`, `grant_application`, `observation`, `document`.
- CLI: `uv run public-good parse {x5-navigator|x5-press|fund|tochno|all}` (tochno first: the others resolve region names against its spine; each target runs in one transaction and rolls back on any error, including an unresolved name) and `uv run public-good check` (golden facts, resolution summary, territory counts).
- Reference spine (`territories.py`): country, 8 federal districts and 87 region objects from `regions_collection`; 5 regions only in grants (ДНР 21000000, Запорожская 23000000, ЛНР 43000000, Иные территории, включая Байконур 55000000, Херсонская 74000000) with the grants codes; ISO 3166-2 codes and federal districts from `settlements` (most frequent value per region); 2,266 municipalities from `mun_demography`, parent region by OKTMO prefix; 4,547 named settlements with OKTMO and coordinates.
- Resolution: exact match after normalization (case, «ё»/«е», every dash and the spaces around it, runs of spaces), first `curated/territory_aliases.csv` (source-specific rows, then rows for any source), then the canonical names. Nothing fuzzy.
- Parsers (`parsers/`): X5 Navigator, X5 press center, fund, tochno.st. They read only the newest successful snapshot of each URL; tests run offline.
- Curated files: `curated/territory_aliases.csv` (20 rows, each with a note), `curated/indicators.csv` (20 indicators), `curated/golden_facts.yaml` (9 facts as SQL over the staging views).
- New dependency: PyYAML.

Acceptance:
1. Phase 1: every region name resolves to exactly one territory, zero unresolved:

   | Source | Spellings | Territories | Through the alias file |
   |---|---|---|---|
   | X5 chips | 75 | 75 | 7 |
   | `pres_grants` (winners) | 90 | 90 | 0 |
   | `regions_collection` | 96 | 96 | 0 |
   | `settlements` | 85 | 85 | 6 |
   | `mun_demography` | 80 | 80 | 3 |

   Grants also carry an OKTMO next to the region name; every resolved territory has that same OKTMO (checked on every parse).
2. Phase 2 (parse):
   - X5 Navigator: 16 projects, 1,230 chips (77 on 14 pages, 76 on `Discounts` and `buylocal`, Калининградская область missing there), 2 legend chips per page. Green region chips: foodsharing 7, certificates 6, fish 23, franchising 35, buylocal 72, Discounts 74, communities 67, the other 9 pages 75, as in source-research.md section 1. Presence claims: 959 present, 239 absent; no claim for the 2 missing chips. 5 «Большая полка» items (Фермерские островки, Академия фермеров, Агроагрегатор, Агроконтракт, ОКОЛО) with the link https://bolshayapolka.ru/.
   - Fund: 290 news, all with a date (2024-05-27 to 2026-12-04); 3 directions with 8 project cards.
   - `pres_grants`: 36,651 winners of 195,553 rows (False 158,855, empty 47), `req_num` unique, 15,982 organizations by INN, 18,855 name spellings; 2 INNs have two OGRNs (the newest application's OGRN is kept, `ogrn_variants` records the count).
   - Press center: 944 items, 944 distinct ids, all with a date (2019-03-25 to 2026-12-01) and an X5 program tag (21 distinct tags); 940 with a PDF link.
   - Indicators: all 20 loaded for all 96 objects (country, 8 federal districts, 87 regions), every year in the file (37,152 observations).
3. Golden facts: 9 of 9 hold (`uv run public-good check`).
4. `parse all` on a fresh staging database and again with no new snapshots: the same content hash over all staging tables, `4de3e43bc7abf875fc3cd3af8214433017f370d85c102acff9ddf9533ca20c35`.
5. `uv run pytest`: 78 passed (offline; `tests/test_pipeline.py` runs `parse all` on stored fixtures and small generated tochno.st files). `uv run ruff check`: clean.

Volume baseline (current records per source, first baseline for session 3):

| Source | Kind | Records |
|---|---|---|
| x5_navigator | x5_project | 16 |
| x5_navigator | x5_chip | 1,230 |
| x5_navigator | x5_shelf_item | 5 |
| x5_press | press_item | 944 |
| fund | fund_news | 290 |
| fund | fund_direction | 3 |
| fund | fund_project | 8 |
| tochno_pres_grants | grant_application | 36,651 |
| tochno_regions_collection | rc_object | 96 |
| tochno_regions_collection | rc_observation | 37,152 |
| tochno_mun_demography | mun_year | 33,896 (2,266 municipalities, 2000-2024) |
| tochno_settlements | settlement_row | 21,507 |

Press center figures finding (decides what session 3 extracts figures from): `contentRu` carries the figures of the PDF. Sample: 9 food-aid items, one per year 2019-2026 plus `080825`; PDFs downloaded once for the check, not stored. In 8 items every number in the PDF text is also in `contentRu` (differences are only in writing, for example "20 тыс." against "20 000"). In `101126` (2026-11-10) the web text is newer than the PDF: 15 and 8.6 million rubles against 14 and 7.6 million in the PDF. Session 3 should extract figures from `contentRu` (stored for every item) and keep the PDF as a link.

Fund news classification (rules in `parsers/fund_classes.py`, first match wins, the rule name is stored in `fund_news_class.rule`):

| Class | Count |
|---|---|
| other | 96 |
| results | 74 |
| announcement | 59 |
| story | 25 |
| monthly_report | 20 |
| contest | 10 |
| event | 6 |

"other" is mostly appointments, research, partnerships, awards and recipes. The text rules (opening 300 characters) are the weakest; a reviewer should look at `text_invitation` and `text_outcome` items before session 3 relies on the classes.

Deviations from the session document:
- Statistics natural key is (indicator code, object name, year, breakdown) instead of (indicator code, OKTMO, year, breakdown): the composite regions share the OKTMO of the region without the okrugs (Архангельская 11000000, Тюменская 71000000).
- `curated/territory_aliases.csv` has a fifth column, `variant` (`with_okrugs` or empty): OKTMO alone cannot name the composite regions. The same spelling can map differently per source: «Тюменская область» is the region without the okrugs in X5 and `settlements`, and the composite in `mun_demography` (its municipalities include OKTMO 718 and 719).
- Territory ids: `ru`, `fd-<slug>`, `r-<OKTMO>` (composites `r-<OKTMO>-with-okrugs`), `m-<OKTMO>`, `s-<OKTMO>` (`s-<OKTMO>-<slug>` when one OKTMO has several named settlements).
- Removal counts parses of new snapshots: two fetches parsed together count once.
- `curated/indicators.csv` has the source code next to the source name (names are not unique: Y477110463 and Y477130060 share one). The source placeholders are kept as published: breakdown `CD` (no breakdown) and unit `ND` for three indicators.
- Schema 1.1.0 (`schema.sql`): `territory` gained `lat`, `lon`, `origin_source_id`; `source_record` gained `last_snapshot_id` and `missing_count`. The unused copies of these tables in `data/state.db` keep the 1.0.0 shape (`CREATE TABLE IF NOT EXISTS`).
- Staging-only columns: `organization.ogrn_variants`; `territory_alias.basis`.
- Federal districts: ДНР, ЛНР, Запорожская, Херсонская and Байконур get the country as parent (no source gives their district). Крым and Севастополь have no ISO code (the `settlements` file has the placeholder `ISO`); the other 83 regions have unique codes.
- 665 of 4,547 settlements get their region as parent: their district OKTMO is not among the `mun_demography` municipalities.
- X5 results text is read from positioned Tilda elements in (top, left) order; a figure and its unit can be separate lines ("629" ... "тонн"). `buylocal` has no results block.
- Fund pages have two layouts for the date (next to the share buttons when there is a header image, otherwise in the info block). Event pages also give a place and a date range, stored raw.
- `monthly_report` includes the one quarterly report (`otchet-za-pervyj-kvartal`).
- Press items: `programs` holds X5 program ids, stored as a JSON list (`program_ids`); `formats` titles are stored too. X5 program tags are kept as published, including zero-width spaces in two tags.
- Zip archives are extracted once into `data/extracted/<blob sha256>/` (the `pres_grants` Parquet is 1 GB).

Open items for the next session:
- Use `contentRu` for press figures (finding above).
- Program crosswalk: the `program` view gives the ids to map (`x5-<slug>`, `x5-shelf-<name>`, `fund-<direction>`, `fund-<direction>-<card>`).
- Foodsharing chip «Красноярский край» is kept as X5 publishes it (r-04000000); the Ministry of Justice report has Краснодарский край.
- Fund classes: review the text-rule items; 96 items are "other".
- Local `data/extracted/` (1 GB) is a cache and can be deleted at any time.

Review by the owner (2026-12-05):
- `curated/territory_aliases.csv`: accepted as is, including X5 «Архангельская область» read as the region without Ненецкий АО (r-11000000).
- `curated/indicators.csv`: the 20 indicators accepted as is.

## Session 3: links and release
Status: not started

## Session 4: interfaces and schedule
Status: not started
