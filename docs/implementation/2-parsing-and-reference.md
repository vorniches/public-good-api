# Session 2 of 4: parsing and reference spine

Start a new session with: "Execute docs/implementation/2-parsing-and-reference.md".

| | |
|---|---|
| Master plan phases | 1, 2 (parse part) |
| Depends on | [1-skeleton-and-raw-data.md](1-skeleton-and-raw-data.md): session 1 marked done in `docs/progress.md` |
| Hands off to | [3-links-and-release.md](3-links-and-release.md) |
| Read first | `docs/progress.md`; [master-plan.md](../master-plan.md) sections 3, 4, 5, 6, 7; [source-research.md](../source-research.md) sections 1, 2, 3, 4, 5, 7.1 |

## Entry check

Before any work, confirm and stop if something fails:

1. `docs/progress.md`: session 1 is done; read its deviations and open items.
2. `uv run pytest` passes.
3. Local snapshots exist for all four sources (`data/state.db` has successful snapshot rows for each). If `data/` is missing (new machine), run `uv run public-good fetch all` first.

## Goal

Every snapshot turned into staging records with a natural key, and every territory name from every structured source resolved to exactly one territory. No cross-source links yet, apart from territory resolution.

## Rules for this session

- Parsers read only stored snapshots, never the network. Tests run offline on fixtures.
- Unknown region names fail the build; they are never guessed.
- Source values are kept as published, including typos (for example "Красноярский край" in the X5 foodsharing list).
- Language and commit rules as in session 1.

## Tasks

### 1. Staging

1. Staging database `data/staging.duckdb` with `source_record` (master plan section 4) plus one typed staging table per record type.
2. Upsert by natural key (master plan section 6): unchanged `record_sha256` moves only `last_seen_at`; changed hash creates a new version and keeps the old one; a record missing from a successful fetch gets `removed_at` only after it is missing in two consecutive successful fetches.
3. CLI: `uv run public-good parse {x5-navigator|x5-press|fund|tochno|all}` reads the newest successful snapshots and upserts.

### 2. Reference spine (phase 1)

1. Territories from `regions_collection` (country, federal districts, 87 region objects with OKTMO and OKATO) and `settlements` (ISO 3166-2 region codes, settlements with OKTMO and coordinates). Municipalities from `mun_demography` (OKTMO), with their parent region.
2. Composite regions: keep "Архангельская область" and "Тюменская область" with and without their autonomous okrugs as separate territories; the X5 name "Тюменская область" maps to the variant without the okrugs.
3. Territories that appear only in grants (ДНР, ЛНР, Запорожская область, Херсонская область, "Иные территории, включая Байконур") are added with the codes the grants data gives.
4. `curated/territory_aliases.csv`: `alias, oktmo, source, note`. Seed with the alias table in source-research.md section 4, then add every unresolved spelling found while parsing. Each row added by hand gets a note.
5. A resolution function used by every parser: exact alias match after normalization (case, «ё»/«е», dashes, spaces). Nothing fuzzy.

### 3. Parsers

**X5 Navigator** (natural keys: project slug; (project slug, region name))

1. Programs: 16 projects with name, description and the 2025 results text as stated on the page; the page is also a `document`.
2. Chips. Reuse the logic of the research parser (`data/research-2026-12-05/scripts/x5geo.py`): button elements whose text starts with "●"; status from `data-style='green'|'grey'`, else from the element's CSS color (`#0f5a05` present, `rgba(45,45,65,0.8)` absent).
3. Each page has 2 legend chips ("Фудшеринг действует", "Фудшеринга пока нет") that are excluded from presence; the rest are regions. Expected: 77 chips on 14 pages, 76 on `Discounts` and `buylocal` (Калининградская область missing), 1,230 total.
4. A missing chip produces no claim (neither present nor absent).
5. Output: `presence_claim` rows with `evidence_kind = chip`, `period` 2025.
6. 5 «Большая полка» items from the homepage: programs with name and outbound link, no presence.

**X5 press center** (natural key: item id)

1. Each item: id, slug, `pubDate`, `titleRu`, `contentRu` converted to plain text, `pdfRu` link, X5 `program` tag kept raw.
2. Check on a sample whether `contentRu` carries the figures that the PDF has (example in source-research.md 7.1, `080825_ru.pdf`). Record the finding in `docs/progress.md`; it decides what session 3 extracts figures from.

**Fund** (natural key: news slug)

1. Title, published date (Russian dates like "11 ноября 2026"), body text, `og:` metadata.
2. Classification by rules on slug, title and text: announcement, results, monthly report (`otchet-*`), story or feedback, contest, event, other. Rules live in one file with tests; record the counts per class.
3. Programs from `/directions`.

**tochno.st**

1. `pres_grants`: winning applications only (`winner = True`), structured fields only (master plan section 3). Expected 36,651 applications from 15,982 organizations for the 2026-09-01 file. Organizations by INN, every spelling kept in `organization_name`; never merge two INNs.
2. `regions_collection`: choose about 20 indicators (population, share below the poverty line, per-capita income, average wage, unemployment rate, older population share, children, life expectancy, births, deaths, and similar). Write the choice to `curated/indicators.csv`: our id, the exact source indicator name, unit, breakdown. Load every year available for every region.
3. `mun_demography`: population, births, deaths, migration by municipality and year.
4. `settlements`: already used for the reference spine.

### 4. Golden facts and volumes

1. `curated/golden_facts.yaml`, checked by a test against staging:
   - INN 9722063172 has application `26-1-010620`, winner, 990,000 ₽; `25-2-008417` is absent (not a winner).
   - X5 foodsharing has 7 green regions and 2 legend chips.
   - Тыва (OKTMO 93000000) has a 2024 share below the poverty line of 20.0%.
   - Fund news `vyruchaem-vmeste-28-30-maya-itogi` is dated 2026-06-16 and classified as results.
   - The press center has 944 items as of 2026-12-05.
2. Record per-source record counts in `docs/progress.md`; session 3 uses them as the first volume baseline.

## Acceptance

1. Phase 1: every region name from X5 chips (75), `pres_grants` and `regions_collection` resolves to exactly one territory; zero unresolved.
2. Phase 2 (parse): X5 green chip counts match source-research.md section 1 (foodsharing 7, certificates 6, fish 23, franchising 35, buylocal 72, Discounts 74, communities 67, the other 9 pages 75); fund news imported with dates; `pres_grants` 36,651 winners, `req_num` unique; press center 944 items with dates and program tags; the selected indicators loaded for every region.
3. Golden facts pass.
4. Running `parse all` twice with no new snapshots leaves staging identical (same content hash over all staging tables).
5. `uv run pytest` and `uv run ruff check` pass; parser tests run offline on fixtures.

## Review by the owner

Before closing the session, ask the owner to review `curated/territory_aliases.csv` (the rows added by hand) and `curated/indicators.csv`. Record the review in `docs/progress.md`.

## Hand-off

Update `docs/progress.md` (session 2 section): acceptance results with numbers, the press center figures finding, classification counts, deviations, schema amendments, open items. Commit.
