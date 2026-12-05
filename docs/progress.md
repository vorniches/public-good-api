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
Status: done. First release `data-2026.12.05` published on 2026-12-05 from commit `075dc5f`: https://github.com/vorniches/public-good-api/releases/tag/data-2026.12.05

What is done:
- Program crosswalk (`programs.py`): `curated/program_crosswalk.csv`, 62 canonical programs (29 programs, 9 campaigns, 1 contest, the fund itself, 3 fund directions, 19 X5 ESG programs from the press center tags). Each row lists its source records as `<kind>:<natural key>` (16 X5 projects, 5 «Большая полка» items, 3 fund directions, 8 fund cards, 20 press center tags) and its text aliases. Every source program must be in the file: a new X5 project, fund card or press tag fails the build. A crosswalk row whose source record disappeared is kept, with a build note. The press tag «Общая новость» is not a program.
- `curated/program_relations.csv`: 22 `includes` relations; 18 stated by a source page (X5 collectingfoodaid page, fund direction pages, «Большая полка» card, X5 volunteering and communities pages), 4 marked `judgement` (press center ESG programs over Navigator projects, based on how the press center tags those releases).
- Mentions (`mentions.py`, `patterns.py`): documents (944 press releases, 290 fund news, 16 X5 project pages) to programs, territories and organizations; method, confidence and snippet stored; never presence claims.
  - Programs: curated aliases in a `*` notation (a stem plus up to three letters, first letter of either case), the press center's own tag (`identifier`), an X5 project page to its own program (`identifier`).
  - Territories: region names and spellings from the spine inflected by rules (adjective endings by gender, noun endings by final letter), plus `curated/territory_patterns.csv` (short forms such as Удмуртия, Югра, ХМАО, Подмосковье, Петербург; explicit forms where a stem would hit a town: Крым/Крымск, Адыгея/Адыгейск, Кузбасс/Кузбасская). Towns: 1,118 settlements named «г. …», case-sensitive, accepted when the name is unique in Russia or when its region is named in the same document; ambiguous names stay unresolved (10 hits, for example Киров). A town hit inside a region name or followed by «край», «район», «округ», «область» is skipped. `curated/mention_stoplist.txt`: 37 towns that are also people, streets or common words (Владимир, Остров, Ясный, Пушкин, ...), 5 brand names (Пятёрочка, Перекрёсток, Чижик, X5 Клуб) and the bare name «Русь».
  - Organizations: the fund by its name «Выручаем» in quotes (`identifier`, INN 9722063172). Other names only in quotes after an organization word (фонд, БФ, АНО, НКО, организация, ассоциация, движение, союз, отряд, банк еды), matched against the quoted part of the registered names in `pres_grants`; up to 10 INNs per name. Names never merge INNs.
- Links (`link` table): 5 announcement/results pairs of fund news (`results_of`, basis `slug`: `X` and `X-itogi` or `itogi-X`), and `26-1-010620` → «Ясные рецепты» (`grant_for`, basis `inn_and_title`).
- Reported figures (`figures.py`): amounts with tonnes, kilograms, people, stores or regions from the press release text (title and `contentRu`), as `observation` rows of 5 `reported_*` indicators with the document as subject, `figure-NNN` as breakdown, the publication date as period, method `regex` and the sentence. Numbers after «на» (a difference) or «по» (a size per unit) are skipped.
- Municipal demography: 8 indicators from `mun_demography` (population, average population, births, deaths, migration and the three rates) are now published as observations of municipalities; session 2 staged them but had no view for them.
- Build (`build.py`, `reports.py`): `uv run public-good build` writes `data/build/<version>/` with `public-good.sqlite` (all section 4 tables, FTS5 `document_fts`, `program_fts`, `organization_fts`), `public-good.sqlite.gz`, `parquet/<table>.parquet` and `parquet.zip` (DuckDB, zstd), `manifest.json`, `CHANGES.md` and `ATTRIBUTION.md` (Russian). Rows are written in key order, gzip and zip carry fixed times: two builds from the same staging are byte-identical.
- Validation (`validate.py`): `uv run public-good validate` writes `validation.json`. Checks: SQLite integrity, foreign keys, references in mention, link and observation subjects, one organization per INN, no empty core table; resolution (presence claims, grants and statistics rows equal their staged rows, every alias resolves); volume guard (no source/kind below 80% of the previous release, or of `curated/volume_baseline.csv`, the session 2 table, before the first release); golden facts `curated/golden_release.yaml` (9 facts); content hash equal to the manifest; `CHANGES.md` present.
- Release (`release.py`): `uv run public-good release --yes` refuses a build that is not validated, failed, or changed since validation; writes `state.tar.gz`; creates the GitHub Release `data-<version>` with the fixed asset names and `--latest`; then downloads `/releases/latest/download/public-good.sqlite.gz` and compares its SHA-256 with the manifest. GitHub is reached through `gh api` (the local `gh` 2.34 has no `--json` on `release list`).
- Source state in the manifest: per source the last fetch, the last successful fetch and `stale`. A run fails for a source when a URL that has worked before fails in it; URLs that never worked (the fund's `/directions` index) do not count.
- CLI: `build`, `validate`, `release`, `sample {mentions|figures}`.

Build `2026.12.05` (published as `data-2026.12.05`):

| Table | Rows |
|---|---|
| source_record | 131,798 |
| territory | 6,914 |
| territory_alias | 426 |
| organization | 15,982 |
| organization_name | 18,855 |
| program | 62 |
| program_alias | 52 |
| program_relation | 22 |
| document | 1,250 |
| grant_application | 36,651 |
| indicator | 33 (20 statistics, 8 municipal, 5 reported) |
| observation | 285,161 (37,152 statistics, 246,439 municipal, 1,570 reported figures) |
| presence_claim | 1,198 |
| mention | 5,733 |
| link | 6 |
| snapshot / fetch_run | 409 / 1 (the snapshots the records point to) |

- Content hash `f0d8861e5de6cb02e934b59f40b493420980a330cfcb7575cae62783b04cf374`. Files: `public-good.sqlite` 161 MB (largest: source_record 31 MB, grant_application 28 MB, observation 24 MB, their key indexes 24 and 20 MB), `public-good.sqlite.gz` 35.1 MB, `parquet.zip` 14.4 MB. `state.tar.gz` 45.8 MB (418 files: staging, state.db and 416 newest blobs; the 952 MB `pres_grants` archive left out).
- Mentions by method: programs: dictionary 866 (`unique_name`), press tag 769 and own page 16 (`identifier`); territories: regions 1,444, towns 1,655 (`unique_name`), in 739 documents; organizations: the fund 309 (`identifier`), quoted names 142 `unique_name` and 532 `candidate` (465 of them are «Банк еды «Русь»»: 155 documents × the 3 INNs of that name in Moscow, St Petersburg and Chelyabinsk).
- Reported figures: tonnes 671, people 330, stores 244, regions 180, kilograms 145 (1,570).
- Stale sources: none.

Acceptance:
1. Phase 3 link cases, as golden facts on the built database (all hold):
   - 1: `26-1-010620` belongs to INN 9722063172 (`grant_application.organization_id`); the fund news on the win mentions the fund as `identifier`; the application is linked to «Ясные рецепты».
   - 4: X5 «Республика Тыва» → `r-93000000` (OKTMO 93000000) → poverty share 2024 = 20.0.
   - 5: «Прекрасное далёко» (6 mentions, fund news only) → INN 2315208800 only as `candidate`.
   - 6: «Добрый город Петербург» (INN 7802237399) and «Хорошие истории» (INN 6315015957) only as `unique_name`.
   - 7: `vyruchaem-vmeste-28-30-maya-itogi` `results_of` `vyruchaem-vmeste-28-30-maya`.
   - Mention sample: 99 of 100 correct (`curated/review/mentions_sample_2026-12-05.csv`, labeled by the agent). The one error, «на Сурском водохранилище» read as the town Сурск, led to a rule change after the sample: towns ending in «-ск» no longer match the «-ском» form (7 mentions fewer). The sample was drawn from the build before that change (content hash `ef85d4027fce…`). After both samples, the bare name «Русь» went to the stop-list: it matched 9 unrelated organizations as `candidate` (1,122 rows); candidates are not part of the precision sample.
   - No organization merged across INNs: `organization.inn` is unique, and a name with several INNs gives one `candidate` row per INN.
2. Phase 4:
   - Simulated source failure (`tests/test_build.py`): an X5 page returning 403 and a fund news page returning 404 in a later run; the parse keeps the last good records, the build has the same record counts and content hash, the manifest marks `x5_navigator` and `fund` stale with the earlier `last_success_at`. A URL that never worked does not make a source stale.
   - Simulated large drop: validation against a previous release with more records fails `volume_guard`, and `release` refuses the build.
   - Building twice from the same staging gives the same content hash (and byte-identical files), on the fixtures in tests and on the real data.
   - Download of https://github.com/vorniches/public-good-api/releases/latest/download/public-good.sqlite.gz after publication: SHA-256 `a2f749ef7a5266a3781fe46cb8e12c18c4ac14f46fc6839294d8c32e728df5c8`, equal to `manifest.json`.
3. `uv run pytest`: 103 passed. `uv run ruff check`: clean.

Figures review (task 3):
- Round 1 (`curated/review/figures_sample_2026-12-05_round1.csv`, 50 figures): 46 correct. Systematic errors: differences («почти на 100 тонн превышает», «на 27 тысяч тонн больше») and sizes per unit («команды по 2 человека») taken as amounts. Rule fixed.
- Round 2 (`curated/review/figures_sample_2026-12-05.csv`, 50 figures, new seed, build `6845bb50…`): 50 correct. Every number, unit and multiplier is read as written; 4 of them are amounts that are not program results (a quote about washing powder, Lake Baikal visitors, an employer size category), which is what "reported" means here: the figure is what the release says, with its sentence.

Deviations from the session document:
- Organization confidence for a single INN: `unique_name` needs the quoted name to appear in texts of both X5 (press center or Navigator) and the fund; a name seen in one of them only is `candidate` (weak evidence, master plan section 4). This is the rule that separates case 5 from case 6, since both names map to exactly one INN in all of `pres_grants`, winners and not. Kept for the first release; the owner may revisit it.
- Figures come from the press release title and `contentRu`, not from fund news (the session document limits task 3 to press releases).
- Press center program tags became canonical programs of kind `x5_esg_program`: the JSON field is the X5 ESG program, and mentions by tag are `identifier` (the source's own field). Only «Корпоративное волонтёрство» merges with a Navigator project of the same name.
- The content hash leaves out our own observation times (the `snapshot` and `fetch_run` tables, `source_record.last_seen_at`, `last_snapshot_id`, `missing_count`), so a fetch that finds nothing new keeps the hash (phase 7). The manifest lists the exclusions.
- Dataset version suffix for a second build on one day: `YYYY.MM.DD-2`.
- `CHANGES.md` compares current records by (source, kind, natural key) with the previous release's `source_record` table, downloaded with the previous database.
- `state.tar.gz` keeps every newest blob up to 50 MB, so the small tochno.st files (regions_collection 9 MB, mun_demography and settlements 1 MB each) are included; only the `pres_grants` archive is left out.

Schema amendments (schema 1.2.0):
- `observation`: `method`, `snippet`; subject type `document` for reported figures.
- `program_alias`: `source_ref`, `url`, `source_record_id`; `source_id` is required.
- `program_relation`: `basis` (`source_page` or `judgement`).
- `indicator`: `source_indicator_code`.
- `territory_alias.basis` and `organization.ogrn_variants` are now published (they were staging-only).
- Program kinds are the crosswalk kinds (`program`, `campaign`, `contest`, `fund`, `fund_direction`, `x5_esg_program`).

Open items:
- Owner review: the owner confirmed the first release on 2026-12-05. The crosswalk, the relations (including the 4 `judgement` rows), the sample labels and the corroboration rule went out as built; corrections go into later releases.
- Organizations whose registered names differ under one INN stay as separate names of one organization (owner, 2026-12-05: kept as material for investigation). Keeping both OGRNs of the 2 INNs that have two is deferred.
- Session 4: a fresh machine restores `state.tar.gz` without the `pres_grants` archive, and `parse tochno` reads all four tochno.st files. The scheduled run must skip parsing a source whose input snapshots are unchanged (`parse_input`), or fetch the archive again when its ETag changed.
- `candidate` organization rows are mostly «Банк еды «Русь»» (3 INNs); the API should show candidates only on request, as the master plan says.
- 10 unresolved town hits (Киров ×7, Зеленогорск, Гурьевск, Благовещенск) stay unresolved by design.

## Session 4: interfaces and schedule
Status: done, except a scheduled run with a real source change (none happened on 2026-12-05; see acceptance 3). API at https://api.grm.sh.

What is done:
- Query layer (`queries.py`): territory profile, program coverage, organizations, grants, documents, indicators and observations, territory comparison, FTS5 search, sources and freshness. Read-only (`mode=ro&immutable=1`), a small connection pool. REST and MCP call these functions with the same arguments.
- Provenance on every record: `source_id`, `source_name`, `source_url`, `period` (`{start, end}` or null), `fetched_at`; mentions and links also `basis` and `confidence`. Every response carries the two caveats; an empty result carries the note «Запись не найдена. Это не означает, что деятельности нет.»; an unknown id is a 404 with the same wording. `candidate` mentions only with `include_candidates=true` (an organization reports how many were hidden).
- REST (`api.py`, `models.py`): FastAPI, read-only, `/v1`, the endpoints of the session document plus `GET /v1/documents/{id}` and `GET /v1/search`; cursor pagination; OpenAPI 3.1 with Russian descriptions and examples. `openapi.json` is now a release asset and is listed in the manifest. `uv run public-good openapi` writes it.
- MCP (`mcp_server.py`): MCP Python SDK 2.3 (`MCPServer`), eight tools `search`, `get_territory_profile`, `get_program_coverage`, `find_organizations`, `list_grants`, `compare_territories`, `get_document`, `get_sources_and_freshness`, all read-only; every description ends with both caveats. Mounted in the REST app at `/mcp` (streamable HTTP, stateless, JSON responses) and runnable over stdio: `uv run public-good mcp --db path/to/public-good.sqlite`.
- Serving (`serve.py`, `Dockerfile`): `uv run public-good serve` asks GitHub which release is latest (the redirect of `/releases/latest`, no token), downloads `manifest.json` and `public-good.sqlite.gz` of that tag, checks the SHA-256 of both the archive and the unpacked file against the manifest, then serves it; every `PG_CHECK_INTERVAL` seconds (default 3600) it repeats the check and switches only after a verified download. A failed download keeps the current database; at start without network it falls back to the newest verified local copy. One container, data in the `/data` volume.
- Scheduled operation (`update.py`, `.github/workflows/update.yml`, `uv run public-good update`): restore the state, fetch, parse the fetched sources, build, validate against the latest release, publish only when the content hash changed and validation passed, then save the state. Step summary and an artifact with manifest, validation, CHANGES.md and `update.json` per run.
- README in Russian (what the service answers and what it cannot, dump and stable URLs, `curl` examples, MCP connection, the caveats, sources and attribution, schedule).

Acceptance:
1. Phase 5:
   - The OpenAPI document validates (`openapi-spec-validator`), version 3.1.0, 14 paths, GET only.
   - Contract tests (`tests/test_api.py`): 26 requests covering every list route and every detail route on a release built from the fixtures; every record has the five provenance fields and a `source_url`; pagination by cursor; a cursor of another dataset version is refused; 404 and empty results say "no record found".
   - Examples on the real release `data-2026.12.05`, REST and MCP:
     - Фудшеринг: 7 Navigator regions (Красноярский край, Москва, Мурманская, Ростовская, Рязанская, Свердловская, Челябинская области), each with `source_url` https://x5region.ru/foodsharing and period 2025; alongside 84 press releases, 14 fund news and the project page; 100 reported figures; 39 regions where the chip says absent but a document names the program and the region (`disagreements`).
     - INN 9722063172: `26-1-010620` («Ясные рецепты», 990,000 ₽, winner), source https://tochno.st/datasets/pres_grants; the losing `25-2-008417` is not returned; the organization shows the `grant_for` link to «Ясные рецепты».
     - Тыва (by id or by name): poverty share 20.0 for 2024; 11 programs present, 5 absent; 63 winning applications, 8 in 2024-2026 from 6 organizations (as in master plan section 2).
     - Comparison Тыва / Курская / Рязанская: Курская 11 present, 5 absent, 229 wins, 6.3%; Рязанская 15 and 1, 174 wins, 9.3%.
     - Мурманская область, topic «гуманитарной помощи»: МРОО «Добросвет» (the master plan example).
2. Phase 6: an MCP client lists the eight tools over HTTP, in process and over stdio; for eight questions the tool's structured output equals the REST JSON (`test_mcp_over_http_gives_the_same_answer_as_rest`); outputs carry provenance and both caveats; "no record" reaches the agent as a tool error with the same wording.
3. Phase 7, on GitHub Actions (workflow `update`, both started by hand with `sources=auto`, `publish=true`, all four sources):

   | Run | State restored from | Duration | New bodies | Content hash | Result |
   |---|---|---|---|---|---|
   | [47558938384](https://github.com/vorniches/public-good-api/actions/runs/47558938384) | `data-2026.12.05` (first run) | 9 m 45 s | 0 | `f0d8861e…` = latest release | unchanged, nothing published, state saved to `pipeline-state` |
   | [47559960373](https://github.com/vorniches/public-good-api/actions/runs/47559960373) | `pipeline-state` | 9 m 35 s | 0 | `f0d8861e…` = latest release | unchanged, nothing published, state saved |

   Both runs: no crash, no stale source, no failed check; `pres_grants` answered the HEAD as unchanged and was not downloaded (the state archive leaves it out). The sources did not change on 2026-12-05 between the release and these runs, so the case "a run with a change publishes a release with a correct diff" has run only in `tests/test_update.py`: two consecutive runs on fixtures, the first unchanged (nothing published), the second with one changed press release publishes `2026.12.06` whose CHANGES.md shows exactly that record as changed. The first real change will be published by a weekly run.

   A local run from an empty data directory (`update --sources all`, no publication) restored the state from `data-2026.12.05`, fetched all four sources, built `2026.12.05-2` and found the same content hash.
4. `uv run pytest`: 160 passed. `uv run ruff check`: clean.

Serving and connection details:
- API URL: https://api.grm.sh (docs `/docs`, OpenAPI `/openapi.json`), deployed on 2026-12-05 with the owner's confirmation on the owner's Hetzner machine (89.167.63.48, Ubuntu 24.04), next to the other services there:
  - code in `/srv/services/public-good-api` (a clone of this repository), container from `deploy/compose.yaml`: `127.0.0.1:8030`, volume `public-good-api_releases` for the downloaded releases, memory limit 768 MB (about 126 MB in use after start), `restart: unless-stopped`;
  - nginx: its own site file `/etc/nginx/sites-available/public-good-api` (copy of `deploy/nginx-api.grm.sh.conf`), like `demo.grm.sh`; the shared `gramini` file is untouched. TLS by Cloudflare, origin certificate `/etc/ssl/grm` (`*.grm.sh`), DNS by the `*.grm.sh` record on Cloudflare;
  - checked from outside: `/healthz`, the Фудшеринг, INN and Тыва examples, MCP `tools/list` (8 tools), `/docs`, HTTP to HTTPS redirect; grm.sh, demo.grm.sh, gk.grm.sh, gramini.app, rndtv.me, vorniches.com still answer 200 after the reload;
  - update: `cd /srv/services/public-good-api && git pull && docker compose -f deploy/compose.yaml up -d --build`. New data releases need no redeploy: the container switches by itself.
  - Before this, the container was also run locally: the first start downloaded and verified `data-2026.12.05` (SHA-256 `a2f749ef…`, equal to the manifest); a restart reused the verified copy.
- MCP: `https://api.grm.sh/mcp` (streamable HTTP), or stdio `uv run public-good mcp --db public-good.sqlite`. Client examples in the README.

Schedule status: enabled. `.github/workflows/update.yml` runs every Monday at 03:17 UTC and fetches every source; manual runs through `workflow_dispatch`. The pipeline state lives in the pre-release `pipeline-state` (asset `state.tar.gz`, replaced after every successful run).

Deviations from the session document:
- Schedule: one weekly run of every source instead of daily checks of the press center and fund news (owner, 2026-12-05). Master plan section 6 still lists daily checks.
- Pipeline state in a separate pre-release `pipeline-state`. A run that finds no change publishes nothing, but its ETags, snapshot rows and missing counters must reach the next run (otherwise a record missing twice would never be removed). A failed run saves no state, so the next run starts from the last good one.
- A scheduled run parses only the sources it fetched; a source whose fetch crashed is not parsed and keeps its staged records (the manifest marks it stale).
- A HEAD-first fetch compares with the recorded headers even when the body is not on disk, and the parse keeps staged records for an unchanged file it cannot read (`BlobNotLocal`, `keep_unchanged_missing`). Without this, every weekly run on a fresh runner downloaded the 952 MB `pres_grants` archive (seen in the local run before the change).
- REST additions: `GET /v1/documents/{id}` and `GET /v1/search` (the counterparts of `get_document` and `search`); parameters `parent` (territories), `topic` and `territory` (organizations, the counterpart of `find_organizations`), `direction` and `q` (grants), `q` (documents), `subject_type` (observations), `include_candidates`.
- `source_url` is the record's own page where the source has one (news, project page, press release); for tochno.st data files it is the dataset page, not the archive; otherwise the fetched URL. `fetched_at` is the newest fetch that still had the record. 15 programs named only in source texts (for example «Выручаем вместе», «Ясные рецепты») have the curated crosswalk file as their source (`source_id` `curated`, URL of `curated/program_crosswalk.csv`).
- Territory filters include nested territories (a region includes its municipalities and settlements; documents naming a town count for its region). Grants of a town or district are not shown: their territory is the applicant's region.
- Cursors are offsets bound to the dataset content hash; a cursor from another release is refused with 400.
- The build adds six lookup indexes for the API (`API_INDEXES` in `build.py`); they change the file, not the content hash, so they reach users with the next published release. The API works on `data-2026.12.05` without them.
- The MCP endpoint has DNS rebinding protection off: it is a public read-only service without credentials.
- `public-good fetch` now shares `update.fetch_targets` with the scheduled run.

Open items after v1:
- The server shares 3.7 GB of memory with about fifteen other containers; watch memory if the dataset grows.
- Owner review of the Russian texts (README, OpenAPI descriptions, MCP tool descriptions): pending.
- First real change through the schedule: check that the weekly run publishes a release with a correct CHANGES.md.
- `find_organizations` / `topic` matches words in project titles and grant directions, all words required; «продовольственная помощь» in Мурманская область finds nothing, «гуманитарной помощи» finds «Добросвет». Application texts are not in v1.
- `/v1/meta` staleness comes from the published manifest: a run that finds a source failing but no content change publishes nothing, so that staleness shows only in the run summary and artifact.
- GitHub warns that `actions/checkout@v4`, `actions/upload-artifact@v4` and `astral-sh/setup-uv@v6` target Node.js 20; move to their Node 24 versions.
- The Docker image is not published to a registry.
