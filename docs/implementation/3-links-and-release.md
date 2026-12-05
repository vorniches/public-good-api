# Session 3 of 4: links and release

Start a new session with: "Execute docs/implementation/3-links-and-release.md".

| | |
|---|---|
| Master plan phases | 3, 4 |
| Depends on | [2-parsing-and-reference.md](2-parsing-and-reference.md): session 2 marked done in `docs/progress.md`, owner review of the alias and indicator files recorded |
| Hands off to | [4-interfaces-and-schedule.md](4-interfaces-and-schedule.md) |
| Read first | `docs/progress.md`; [master-plan.md](../master-plan.md) sections 4, 5, 7, 8 (versioned dump); [source-research.md](../source-research.md) sections 4, 5 |

## Entry check

Stop if something fails:

1. `docs/progress.md`: session 2 is done; read the press center figures finding, deviations and open items.
2. `uv run pytest` passes, golden facts included.
3. Staging exists (`data/staging.duckdb`). If not, run `fetch all` and `parse all`.
4. The GitHub repository exists (from session 1). If it does not, this session builds everything locally and publishes the release once the owner creates it.

## Goal

Cross-source links with their basis and confidence, and the first published release: a versioned dump on GitHub Releases that passes validation. After this session the project has a usable result even without the API.

## Rules for this session

- Organizations are never merged across different INNs.
- Text mentions become `mention` rows, never `presence_claim` rows.
- Every link stores method, basis, confidence (`identifier`, `curated`, `unique_name`, `candidate`) and evidence (snippet or file row).
- Publishing a release is outward-facing: the owner confirms the first one.
- Language and commit rules as in session 1. `ATTRIBUTION.md` and `CHANGES.md` are in Russian; data values stay as published.

## Tasks

### 1. Program crosswalk (phase 3)

1. `curated/program_crosswalk.csv`: one canonical program per row with its aliases per source: the 16 X5 projects and 5 «Большая полка» items, the fund's `/directions` programs and campaigns, and the press center `program` tags that correspond to programs.
2. `curated/program_relations.csv`: hierarchy, for example «Сборы продуктовой помощи в магазинах» includes «Корзина доброты» and «Выручаем вместе».
3. Programs that exist in only one source stay single; nothing is matched by similarity.

### 2. Mentions

1. Documents (fund news, press releases, X5 project pages) → programs: dictionary of names and aliases from the crosswalk, word boundaries, inflected forms. Method and snippet stored.
2. Documents → territories: inflection-aware patterns per region ("Тверская область", "в Тверской области", "Тверь"), a stop-list for known collisions ("Саха" vs "сахар") in `curated/mention_stoplist.txt`. Cities from `settlements` only inside a region the same document already names, or when the name is unique in Russia. Ambiguous names ("Усолье") stay unresolved.
3. Documents → organizations: names matched against `organization_name`. One candidate INN gives `unique_name`, several give `candidate`. The fund itself (INN 9722063172) is linked by `identifier`.

### 3. Reported figures from press releases

1. Extract figures with a unit (tonnes, kilograms, people, stores, regions) and the sentence they came from, from the text that session 2 found to carry them.
2. Stored as `observation` rows with a "reported" indicator, the document as source, method `regex`, the snippet.
3. Review on first import: a random sample of 50 extracted figures with snippets. The agent labels each as correct or not; the owner checks the labels. Rules are fixed until the sample has no systematic error.

### 4. Precision check

1. A random sample of 100 automatic mentions at `unique_name` or higher, written to `curated/review/mentions_sample_<date>.csv` with snippets.
2. The agent labels them; the owner checks the labels. At least 95 must be correct. If fewer, fix the rules and draw a new sample.

### 5. Build (phase 4)

CLI: `uv run public-good build` and `uv run public-good validate`.

1. Candidate SQLite `public-good.sqlite`: all tables of master plan section 4 from staging plus curated files; FTS5 indexes over document titles and texts, program names and aliases, organization names.
2. Parquet: one file per table (`parquet/<table>.parquet`), written by DuckDB.
3. `manifest.json`: dataset version (`YYYY.MM.DD`, suffix for a second build on one day), schema version, build time, per-source last successful fetch and staleness, row counts, SHA-256 of every file, and a content hash over table data that excludes build times.
4. `CHANGES.md`: added, changed and removed records per source against the previous release (the first release lists totals).
5. `ATTRIBUTION.md`: sources, licenses, required attribution (CC BY 4.0 for tochno.st).
6. Deterministic output: rows sorted by key, no timestamps inside table data except source-derived ones, so the same inputs give the same content hash.
7. `openapi.json` is added to releases in session 4.

### 6. Validation (master plan section 7)

1. Schema and integrity: required fields, foreign keys, unique natural keys.
2. Volume guards against the previous release, or against the session 2 baseline for the first release: a drop of more than 20% in any source's record count blocks publication.
3. Reference resolution: zero unresolved territory names.
4. Golden facts, extended with the link cases from source-research.md section 4 that use v1 sources (1, 4, 5, 6, 7): the fund's grant by `identifier`; «Прекрасное далёко» only as `candidate`; «Добрый город Петербург» and «Хорошие истории» as `unique_name`; the Тыва poverty value; the announcement and results pair.
5. Diff report written to `CHANGES.md`.

### 7. Release and state

1. CLI: `uv run public-good release`. Creates a GitHub Release tagged `data-<dataset version>` with fixed asset names: `public-good.sqlite.gz`, `parquet.zip` (or one asset per table), `manifest.json`, `CHANGES.md`, `ATTRIBUTION.md`.
2. One more asset, `state.tar.gz`: the staging database, `data/state.db` and the newest successful snapshot blobs per source, except the large tochno.st data files. Session 4 restores it at the start of every scheduled run, so a run on a fresh machine continues from the last good state. (Addition to master plan section 8.)
3. For `pres_grants`, the state keeps the winners extract and the ETag, because the source overwrites its `/latest/` file.
4. Source failure: a source whose fetch failed keeps its last good records; the manifest marks it stale with its last successful fetch time.

## Acceptance

1. Phase 3: the link cases (1, 4, 5, 6, 7) come out with the expected basis and confidence; mention sample at least 95 of 100 correct; no organization merged across different INNs.
2. Phase 4:
   - A simulated source failure (X5 fetch returning 403, a fund page missing) produces a build that keeps the last good data and marks the source stale.
   - A simulated large drop blocks publication.
   - Building twice from the same staging gives the same content hash.
   - After publishing, `https://github.com/<owner>/public-good-api/releases/latest/download/public-good.sqlite.gz` downloads the newest file and its SHA-256 matches `manifest.json`.
3. `uv run pytest` and `uv run ruff check` pass.

## Review by the owner

`curated/program_crosswalk.csv`, `curated/program_relations.csv`, the labeled figure and mention samples, and the first release before it is published. Record each review in `docs/progress.md`.

## Hand-off

Update `docs/progress.md` (session 3 section): release tag and URL, row counts, sample results, deviations, schema amendments, open items. Commit and push.
