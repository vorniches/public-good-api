# Public Good API — master plan

Status: agreed on 2026-12-05 (decisions in section 11). Nothing is implemented yet.
Source facts and their verification status are in [source-research.md](source-research.md). In this plan, **Verified** means checked against the live sources on 2026-12-05; everything else is a proposal.

Russian text in this document is limited to verbatim source values: names of programs, organizations and territories, page labels and short quotes that importers have to match exactly. All descriptions are in English.

---

## 1. What the service is

An updatable database of public-benefit initiatives in Russia, built from three sources (X5, the fund «Выручаем», tochno.st; X5 through two channels: the Navigator and its press center) and published three ways (REST, MCP, versioned dump).

The database stores **claims with provenance**, not a single "truth". Every fact records:

- which source states it and the exact URL;
- the period the fact describes (report year, event date, statistics year);
- when we fetched it, as a separate field;
- how the link to other entities was made (identifier, curated mapping, or name match) and how confident it is.

When sources disagree (for example, a press release or fund news names a region where the Navigator chips show a program as absent), the service shows both side by side. It does not pick a winner.

What the service does not do:

- It does not claim that a program is absent where no record exists. A missing record means "no record found".
- It does not treat a grant application as a completed project. `pres_grants` holds applications and a winner flag only.
- It does not go below the level the sources publish. The Navigator gives regions only. Towns appear only where a press release, fund news item or grant record names them, and only as mentions, not as presence.
- It does not evaluate impact. It republishes reported results with their sources.

---

## 2. Which user questions the data can answer today

Examples use real records found during research.

| User | Question | Answerable | Real example | Sources |
|---|---|---|---|---|
| Foundation comparing territories | "Compare Тыва, Курская and Рязанская: what X5 runs there, what was reported, poverty level, local grant activity" | Yes, at region level | Тыва: 11 X5 programs present, 5 absent (foodsharing, certificates, communities, franchising, fish); 20.0% below the poverty line (2024); 63 winning grant applications since 2017, 8 in 2024–2026 from 6 organizations. Курская: same 11/5 split on X5; 6.3% (2024); 229 wins, 74 in 2024–2026 from 54 organizations. Press releases and fund news add dated results where the region or its cities are named | X5 chips, press center, fund news, `regions_collection`, `pres_grants` |
| NGO looking for peers | "Who in Мурманская область has won grants for food aid, and with whom have they worked?" | Partly | A keyword rule over winners' project texts found 329 food-aid winning applications from 240 organizations during research; v1 stores no texts, so v1 topic tags come from project titles and the grant direction field and will find fewer. In Мурманская область: `22-2-002846` «Точка Роста — центр гуманитарной помощи», МРОО «Добросвет», INN 5190080018. "With whom" is answerable only where fund or X5 texts name the organization, and they rarely do | `pres_grants`, fund news |
| Municipality | "What was tried in comparable towns and what results were published?" | Limited | Comparable towns: `mun_demography` (population, births, deaths, migration by OKTMO). Initiatives at town level: only from grant `pj_geo` free text and town names in fund news. X5 and the fund publish no town-level data | `mun_demography`, `settlements`, `pres_grants`, fund news |
| Journalist or researcher | "Where does Фудшеринг run, and what results were published?" | Yes | X5 green chips: 7 regions in 2025, with the project page as the source; X5 press releases on foodsharing volumes with dates (for example `250807`: «Пятёрочка» tripled foodsharing volumes); fund news on foodsharing. Each figure links to its page or PDF | X5 Navigator, press center, fund news |
| Journalist or researcher | "Was this an announcement or a result?" | Yes | `vyruchaem-vmeste-28-30-maya` (announcement, 2026-05-27, "across the country") → `vyruchaem-vmeste-28-30-maya-itogi` (results, 2026-06-16: almost 17 t, 44 regions, 297 stores) | Fund news |
| Journalist or researcher | "Did the fund's grant win happen?" | Yes | Fund news 2026-01-16 says 990,000 ₽ for «Ясные рецепты»; `pres_grants` `26-1-010620` confirms by INN 9722063172. The fund's other application, `25-2-008417`, did not win | Fund news, `pres_grants` |
| Developer | "Give me all of it to build my own map or monitor" | Yes | REST, MCP and dump expose the same records with provenance | All |

Not answerable with these sources:

- Whether a grant-funded project was carried out or what it achieved: `pres_grants` has no project reports.
- The fund's full partner list with INN: not published (7 logos out of 120 partners).
- Winners of «Отличные соседи»: published only as an image PDF; v1 stores the link without OCR.
- Store-level or town-level presence of X5 programs.

---

## 3. v1 scope (agreed 2026-12-05)

### X5 Navigator

- 16 project pages → programs, with description, 2025 results stated on the page, and 2025 region presence from the chips (1,230 chips, parser verified on all 16 pages).
- 5 «Большая полка» items → programs without presence data (names and an outbound link).
- Not in v1: region pages (2025 figures per region, business presence) and homepage counters.

### X5 press center (esg.x5.ru)

- All 944 press releases (2019-03 to 2026-12) from the site's static JSON, with date, text, PDF link and X5's own program tag.
- Links to programs (X5 tag plus the curated name dictionary) and to territories (regions and cities named in the text).
- Reported figures (tonnes, people, stores) extracted with the text they came from; reviewed before publication.

### Fund «Выручаем»

- All published news via the main site HTML (290 linked from `/news`), classified as announcement, results, monthly report, story or feedback, contest, event, other.
- Links from news to programs (curated name dictionary) and to territories (inflection-aware patterns), each with a confidence level.
- Programs from `/directions`.
- Not in v1: the Ministry of Justice report, monthly report PDFs, `/report2025` figures, `/help` personal fundraisers.

### Если быть точным

- `pres_grants`: winning applications only (36,651 projects from 15,982 organizations), structured fields only: organization, INN, OGRN, region, OKTMO, contest, dates, amounts, link. No application texts, no losing applications.
- `regions_collection`: about 20 key regional indicators (population, poverty share, income, older population share, children, unemployment, and similar).
- `mun_demography`: municipal population and demography, for finding comparable towns.
- `settlements`: reference for place names, OKTMO and coordinates (CC BY 4.0).

### Image PDFs

No OCR. PDFs without a text layer are stored as documents with link and date only.

### Later candidates

Navigator region pages; the fund's Ministry of Justice report; thematic tochno.st datasets (`eldery_report`, `orphans`); `bdmo` sections; `rfsd` (NGO financial statements by INN); Корзина доброты store tables; X5 stores from OpenStreetMap; the fund's Telegram channel; OCR.

---

## 4. Data model

One relational schema, identical in the API database and the dump.

### Reference and core entities

| Table | Purpose | Key fields |
|---|---|---|
| `source` | One row per source and sub-source | id, name, base_url, license, terms_note, robots_note |
| `snapshot` | One row per fetched resource | id, source_id, url, fetched_at, http_status, etag, last_modified, content_sha256, storage_path |
| `source_record` | One row per parsed record from a snapshot | id, snapshot_id, natural_key, record_sha256, first_seen_at, last_seen_at, removed_at |
| `territory` | Country, federal district, region, municipality, settlement | id, kind, name, oktmo, okato, iso_3166_2, parent_id, valid_from, valid_to |
| `territory_alias` | Every spelling seen in any source | territory_id, alias, source_id, curated |
| `organization` | Legal entity | id, inn, ogrn, name_canonical |
| `organization_name` | Name spellings seen | organization_id, name, source_id |
| `program` | A program or project (X5 project, fund project, campaign, contest) | id, owner_organization_id, name, kind, url, description_short |
| `program_alias` | Names used across sources | program_id, alias, source_id |
| `program_relation` | Hierarchy: «Сборы продуктовой помощи» includes «Корзина доброты» and «Выручаем вместе» | parent_id, child_id, relation |
| `document` | News item, report, PDF, page | id, source_record_id, url, title, published_at, doc_kind, period_start, period_end |
| `grant_application` | `pres_grants` row | req_num, contest, year, organization_id, territory_id, direction, date_req, implem_start, implem_end, money_req_grant, cofunding, total_money, winner, pj_geo_raw, link |
| `indicator` | Statistical or reported metric definition | id, name, unit, source_id, methodology_url |
| `observation` | One value | indicator_id, subject_type, subject_id, period_start, period_end, value, source_record_id |

### Claims and links

| Table | Purpose | Key fields |
|---|---|---|
| `presence_claim` | "Program P is / is not active in territory T in period X, according to source S" | program_id, territory_id, status (`present`, `absent`), period, evidence_kind (`chip` in v1; other kinds reserved for later sources), source_record_id |
| `mention` | A document mentions a program, territory or organization | document_id, entity_type, entity_id, method, confidence, snippet |
| `link` | Any cross-source identity or relation | entity_a, entity_b, link_type, basis, confidence, evidence, reviewed_by |

Confidence levels, used everywhere:

- `identifier`: same INN, OGRN, OKTMO or source URL.
- `curated`: listed in a reviewed mapping file in the repository.
- `unique_name`: exact normalized name with exactly one candidate.
- `candidate`: name similarity with several candidates or weak evidence. Shown only on request and flagged.

### Dates

- `period_start` / `period_end`: what the fact describes.
- `published_at`: when the source published it.
- `fetched_at` (snapshot), `first_seen_at` / `last_seen_at` / `removed_at` (source_record): our observation history.

---

## 5. Matching rules

### Territories

1. Build the region list from `regions_collection` and `settlements` (OKTMO, OKATO, ISO 3166-2).
2. Keep a curated alias file in the repository for every spelling seen (X5, press center, fund, grants, statistics). Examples: "Республика Удмуртия" → Удмуртская Республика; "ХМАО" → Ханты-Мансийский автономный округ — Югра; X5 "Тюменская область" → Тюменская область (без автономных округов).
3. An unknown spelling fails the build until someone adds it to the alias file.
4. Places below region level: match only within a known region, by OKTMO where given, otherwise by exact name plus type. Ambiguous names ("Усолье") stay unresolved.

### Organizations

1. INN is the identity. OGRN confirms it.
2. Names never merge two INNs. "Банк еды РУСЬ" in Moscow, St Petersburg and Chelyabinsk stay three organizations.
3. A name from fund or X5 text links to an INN only as `unique_name` (one candidate) or `candidate` (several). The fund itself is linked by `identifier` because its INN is published in its report.

### Programs

1. The set is small (about 21 X5 items and about 15 fund projects and campaigns), so the crosswalk between X5 projects, fund projects and campaign names is a reviewed mapping file, not an algorithm.
2. News → program: dictionary of program names and aliases from that file; method and snippet stored.

### Documents → territories

Inflection-aware patterns per region ("Тверская область", "в Тверской области", "Тверь"), word boundaries, and a stop-list for known collisions ("Саха" vs "сахар"). Stored as `mention`, never as `presence_claim`.

### Grants → territories

`grant_application.territory_id` is the organization's region (from OKTMO). `pj_geo` stays raw text in v1.

---

## 6. Collection and updates

### Pipeline per source

1. **Fetch.** Download pages or files. Save each response as an immutable snapshot with its content hash, ETag and Last-Modified.
2. **Parse.** Turn snapshots into records with a natural key per source:
   - X5 Navigator: project slug; (project slug, region name) for chips.
   - Fund: news slug.
   - X5 press center: item id.
   - `pres_grants`: `req_num`.
   - Statistics: (indicator code, OKTMO, year, breakdown).
3. **Stage.** Upsert records by natural key into a staging database. Unchanged hash → only `last_seen_at` moves. Changed hash → new version, old one kept. Missing → `removed_at` set only after the record is missing in two consecutive successful fetches.
4. **Validate** (section 7).
5. **Build.** Produce a new candidate database from staging plus curated files.
6. **Publish.** Only when validation passes: new release, then switch the API to it.

Running the same import twice with no source change produces an identical candidate database (same content hash). This is the duplicate-free re-import test.

### Source failures

- A source that fails (403, 404, timeout, parse error) keeps its last good snapshot. The build continues with it, and the release manifest marks that source as stale with its last successful fetch time.
- A failed run never deletes records.
- The previous release stays published and served until a new one passes validation.

### Polite fetching

- X5: at least 5 s between requests (403 observed at about 0.3 s).
- Honest User-Agent naming the project with a contact URL.
- Follow each site's `robots.txt`: the fund's main site is allowed; the fund's API host (`Disallow: /`) and tochno.st `/api/` are not used.

### Schedule

| Source | Check | Detection |
|---|---|---|
| X5 Navigator | Weekly | Navigation JS list, Tilda `?t=` timestamp, page hash |
| X5 press center | Daily | First page of the JSON news list: new ids |
| Fund news | Daily | `sitemap.xml` lastmod, `/news` listing |
| tochno.st catalog | Weekly | `datasets.md`, dataset `.md` pages, new versioned URLs, ETag for `/latest/` |

---

## 7. Validation before publication

Automatic checks on every candidate build:

1. **Schema and integrity.** Required fields, types, foreign keys, unique natural keys.
2. **Volume guards.** A source's record count may not drop by more than a set threshold against the previous release (for example, X5 chips per project, fund news total, `pres_grants` rows). A larger drop blocks publication and needs a person to confirm.
3. **Reference resolution.** Every region name from every source resolves through the alias table. Unresolved names block the build.
4. **Golden facts.** A list of known facts in the repository that must hold, for example:
   - INN 9722063172 has application `26-1-010620`, winner, 990,000 ₽.
   - X5 foodsharing has the legend chips and 7 green regions (until the source changes; a change produces a diff for review, not a silent pass).
   - Тыва (OKTMO 93000000) has a 2024 poverty share of 20.0%.
5. **Diff report.** Added, changed and removed records per source, attached to the release.

Manual review (pull request in the repository) is required for curated files: territory aliases and the program crosswalk, and for figures extracted from press releases on first import or when their structure changes.

---

## 8. Interfaces

Language: the README, API documentation (OpenAPI descriptions and examples), MCP tool descriptions and dump documentation (`ATTRIBUTION.md`, `CHANGES.md`) are in Russian. Data values stay in the source language. Field names, table names, endpoints and other infrastructure identifiers are in English.

All three read the same published database. Every record returned carries `source_url`, `source_name`, `period`, `fetched_at` and, for links, `basis` and `confidence`.

### REST with OpenAPI

Read-only, versioned path `/v1`.

- `GET /v1/territories?kind=&q=` and `GET /v1/territories/{id}`: profile with programs (presence claims by source), documents, grant summary, selected indicators.
- `GET /v1/programs` and `GET /v1/programs/{id}`: description, presence by region and source, related documents, reported metrics.
- `GET /v1/organizations?inn=&q=` and `GET /v1/organizations/{id}`: grants, mentions, links.
- `GET /v1/grants?territory=&inn=&year=&contest=&q=` (winning applications only)
- `GET /v1/documents?program=&territory=&kind=&from=&to=`
- `GET /v1/indicators` and `GET /v1/observations?indicator=&territory=&year=`
- `GET /v1/compare/territories?ids=&indicators=`
- `GET /v1/meta`: dataset version, per-source last fetch and staleness, links to the dump.

Pagination by cursor; JSON; OpenAPI 3.1 document generated from the code and published with each release.

### MCP

A server exposing the same queries as tools for agents, over streamable HTTP, with a stdio mode for local use against a downloaded dump.

- `search(query, entity_types)`
- `get_territory_profile(territory)`
- `get_program_coverage(program)`: all presence claims with sources, disagreements made explicit.
- `find_organizations(topic, territory)`
- `list_grants(filters)`
- `compare_territories(territories, indicators)`
- `get_document(id)`
- `get_sources_and_freshness()`

Tool descriptions state the two rules agents most often break: no record does not mean no activity, and an application is not a completed project.

### Versioned dump

Contents of one release:

| File | Content |
|---|---|
| `public-good.sqlite.gz` | The full published database (the same file the API serves) |
| `parquet/<table>.parquet` | One file per table, for analytics tools |
| `manifest.json` | Dataset version, schema version, build time, per-source snapshot times and staleness, row counts, SHA-256 of every file |
| `CHANGES.md` | Diff report against the previous release |
| `ATTRIBUTION.md` | Sources, licenses and required attribution (CC BY 4.0 for tochno.st datasets) |
| `openapi.json` | API contract for this version |

Versioning: data version is the build date (`2026.12.05`, with a suffix for a second build on one day); schema version is semantic (`1.0.0`) and changes only when tables or fields change.

Estimated size of v1: winning grant applications without texts are a fraction of the 58 MB measured for all 195,553 applications; statistics, X5 and fund data together are under 30 MB; the press center adds a few megabytes of text. The v1 dump is expected to stay well under 100 MB per format (to be measured on the first build).

#### Where to host the dump

| | GitHub Releases in the same repository | Separate object storage (S3-compatible) |
|---|---|---|
| Fit for v1 size (under 100 MB) and weekly cadence | Good: each asset can be up to 2 GiB (GitHub limit, to be rechecked at implementation) | Good |
| Finding the latest | Stable URL `/releases/latest/download/<asset>` plus the Releases API | Needs our own `latest.json` pointer |
| Versioning and history | Built in: tag per release, notes, immutable assets | Our own naming and retention rules |
| Cost and operations | Free for a public repository, nothing extra to run | Storage and egress bills, credentials to manage |
| When it stops fitting | A single file over 2 GiB (for example, all application texts uncompressed), or very frequent builds | Scales without those limits |

Recommendation: GitHub Releases for v1, with fixed asset names so `/releases/latest/download/public-good.sqlite.gz` always works. Move to object storage only if a single asset approaches the size limit or the cadence becomes daily with large files.

---

## 9. Stack

| Part | Choice | Why |
|---|---|---|
| Language and packaging | Python 3.12, `uv` | One language for scraping, transforms, API and MCP; the official MCP SDK is available in Python |
| Fetching | `httpx` | Plain HTTP is enough: every source serves server-rendered HTML or files. No headless browser needed |
| HTML parsing | `selectolax` | Fast and simple for Tilda and Next.js markup |
| Transforms and validation | DuckDB | Reads the 2.35 GB grants CSV and Parquet directly; SQL for checks and diffs |
| Published database | SQLite with FTS5 | One file that is both the API backend and the dump; full-text search built in; read-only serving |
| REST | FastAPI | OpenAPI 3.1 generated from typed endpoints |
| MCP | Official MCP Python SDK, mounted in the same app | Shares the query layer with REST, so answers match |
| Tests | `pytest`, saved snapshots as fixtures | Parsers tested offline against stored pages |
| Scheduling and release | GitHub Actions (cron) | Runs import, validation, build and release with no extra infrastructure |
| Serving | One container on one small VM | Downloads the latest release database at start and on each new release |

Rejected for v1: PostgreSQL (a server to run for read-only data that fits in one file), Airflow or similar (four sources do not need an orchestrator), Elasticsearch (FTS5 covers search at this size), Scrapy or Playwright (no JavaScript rendering is needed).

---

## 10. Phases and acceptance

Each phase ends with a check that someone else can rerun.

### Phase 0. Decisions

- Done on 2026-12-05: section 3 (scope) and section 11 (decisions).
- Acceptance: decisions recorded in the repository; v1 scope frozen.
- Check before Phase 2: all four sources answer from a GitHub-hosted runner (non-Russian IP). If one does not, its import runs from the serving VM instead.

### Phase 1. Reference spine

- Territories from `regions_collection` and `settlements`; curated alias file.
- Acceptance: every region name from X5 (75), `pres_grants` and `regions_collection` resolves to exactly one territory; zero unresolved names.

### Phase 2. Source importers

- Importers for the X5 Navigator, X5 press center, fund and tochno.st, writing snapshots and staging records.
- Acceptance:
  - Running each importer twice with no source change yields identical staging content (no duplicates).
  - Parsers pass on stored snapshots offline.
  - X5 Navigator: 16 project pages parsed; chip counts match the table in source-research.md.
  - Fund: all news linked from `/news` imported with dates.
  - `pres_grants`: 36,651 winning applications as of the 2026-09-01 file; `req_num` unique.
  - X5 press center: 944 items (as of 2026-12-05) with dates and program tags.
  - Statistics: the selected `regions_collection` indicators for every region; Тыва (OKTMO 93000000) 2024 poverty share 20.0%.

### Phase 3. Links

- Program crosswalk, news → program and territory mentions, organization links.
- Acceptance: the reference cases in source-research.md section 4 that use v1 sources (1, 4, 5, 6, 7) come out with the expected basis and confidence (for example, the fund's grant by `identifier`, «Прекрасное далёко» only as `candidate`); in a reviewed random sample of 100 automatic mentions at `unique_name` or higher, at least 95 are correct; no organization merged across different INNs.

### Phase 4. Build, validation and release

- Candidate build, checks, diff report, manifest, GitHub Release.
- Acceptance:
  - A simulated source failure (blocked X5, missing fund page) produces a release that keeps the last good data and marks the source stale.
  - A simulated large drop blocks publication.
  - `/releases/latest/download/public-good.sqlite.gz` returns the newest file and its checksum matches the manifest.

### Phase 5. REST

- Acceptance: the OpenAPI document validates; contract tests pass; the example questions in section 2 return the expected records with provenance (Фудшеринг coverage shows the 7 Navigator regions with press releases and fund news alongside; `26-1-010620` appears for INN 9722063172; the Тыва profile shows 20.0% for 2024).

### Phase 6. MCP

- Acceptance: an MCP client lists the tools and gets the same answers as REST for the same example questions; tool outputs include sources and the absence and application caveats.

### Phase 7. Scheduled operation

- Acceptance: two consecutive scheduled runs complete; a run with no source change publishes nothing new (or a release with an identical content hash); a run with a change publishes a release with a correct diff.

---

## 11. Decisions

All agreed on 2026-12-05.

1. **Sources.** X5 (Navigator and press center), the fund «Выручаем», tochno.st. Scope as in section 3.
2. **Reuse.** Everything collected may be republished; no reuse restrictions apply to this project.
3. **Fund import channel.** Main site HTML.
4. **Grants.** Winning applications only, without texts.
5. **OCR.** Not done; image PDFs are kept as links.
6. **Dump hosting.** GitHub Releases.
7. **Repository.** Public GitHub repository `public-good-api`, to be created later.
8. **Excluded from v1.** Корзина доброты store tables and the other later candidates in section 3.
9. **Language.** README, API documentation, MCP tool descriptions and dump documentation in Russian; data values in the source language; internal plans and infrastructure identifiers in English.

### Open, not blocking v1

- **API serving host.** Provider and region of the VM. Needed only from Phase 5; the dump on GitHub Releases does not depend on it.
- **Press center map of initiatives** (esg.x5.ru). The data endpoint is not identified yet; a later candidate.
