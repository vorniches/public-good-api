# Session 4 of 4: interfaces and schedule

Start a new session with: "Execute docs/implementation/4-interfaces-and-schedule.md".

| | |
|---|---|
| Master plan phases | 5, 6, 7 |
| Depends on | [3-links-and-release.md](3-links-and-release.md): session 3 marked done in `docs/progress.md`, a published release with `public-good.sqlite.gz` and `state.tar.gz` |
| Hands off to | Nothing. v1 is complete after this session |
| Read first | `docs/progress.md`; [master-plan.md](../master-plan.md) sections 1, 2, 6 (schedule), 8, 11 |

## Entry check

Stop if something fails:

1. `docs/progress.md`: session 3 is done; read the release tag, deviations and open items.
2. `/releases/latest/download/public-good.sqlite.gz` downloads and matches its manifest checksum.
3. `uv run pytest` passes.
4. The network check result from session 1 is known. If it is still pending, run it first: it decides where scheduled fetches run.

## Goal

REST and MCP over the published database, giving the same answers with provenance, and scheduled runs that publish a new release only when a source changed.

## Rules for this session

- Read-only access to the published SQLite; no writes from the API.
- REST and MCP call one shared query layer, so their answers match.
- OpenAPI descriptions and examples, MCP tool descriptions and `README.md` are in Russian. Field names, endpoints and tool names are in English. Data values as published.
- Every returned record carries `source_url`, `source_name`, `period`, `fetched_at`; links also carry `basis` and `confidence`.
- Deploying to a server and enabling the schedule are outward-facing: the owner confirms each.
- Language and commit rules as in session 1.

## Tasks

### 1. Query layer

`src/public_good/queries.py`: functions for territory profile, program coverage, organization lookup, grants list, documents list, indicators and observations, territory comparison, search over FTS5, sources and freshness. Each returns records with provenance. Absence is reported as "no record found", never as "not active".

### 2. REST (phase 5)

FastAPI app, read-only, prefix `/v1`, endpoints as in master plan section 8:

- `GET /v1/territories?kind=&q=`, `GET /v1/territories/{id}`
- `GET /v1/programs`, `GET /v1/programs/{id}`
- `GET /v1/organizations?inn=&q=`, `GET /v1/organizations/{id}`
- `GET /v1/grants?territory=&inn=&year=&contest=&q=` (winning applications only)
- `GET /v1/documents?program=&territory=&kind=&from=&to=`
- `GET /v1/indicators`, `GET /v1/observations?indicator=&territory=&year=`
- `GET /v1/compare/territories?ids=&indicators=`
- `GET /v1/meta`

Cursor pagination, JSON, OpenAPI 3.1 generated from the code and saved as `openapi.json`. Add `openapi.json` to the release assets from now on.

### 3. MCP (phase 6)

Official MCP Python SDK, mounted in the same app over streamable HTTP, plus a stdio mode against a local file: `uv run public-good mcp --db path/to/public-good.sqlite`.

Tools: `search`, `get_territory_profile`, `get_program_coverage`, `find_organizations`, `list_grants`, `compare_territories`, `get_document`, `get_sources_and_freshness`. Every tool description states the two caveats: no record does not mean no activity; a grant application is not a completed project.

### 4. Serving

1. The app downloads the latest release database at start, checks its SHA-256 against `manifest.json`, and swaps to a new release when one appears.
2. `Dockerfile` for one container.
3. Deployment target: master plan section 11 lists the VM provider as open. If the owner has chosen one, deploy with their confirmation. If not, run the container locally, check it, and record deployment as pending.

### 5. Scheduled operation (phase 7)

1. `.github/workflows/update.yml` with cron triggers: daily for the press center and fund news, weekly for the X5 Navigator and tochno.st (master plan section 6).
2. Each run: restore `state.tar.gz` from the latest release; fetch the sources due that day; parse; build; validate; publish a new release only if the content hash changed and validation passed; otherwise publish nothing.
3. A host that failed the network check is fetched elsewhere (the serving VM or a local cron) as recorded in `docs/progress.md`; that job uploads its snapshots for the workflow to use. Pick the simplest mechanism that works and record it.
4. A failed run never deletes records and never replaces the latest release.

### 6. README

`README.md` in Russian: what the service is; what it answers and what it cannot (master plan section 2); how to download the dump and the stable URL; REST examples with `curl`; how to connect the MCP server; the two caveats; sources and attribution; update schedule.

## Acceptance

1. Phase 5: the OpenAPI document validates; contract tests pass; the example questions of master plan section 2 return the expected records with provenance. At least: Фудшеринг coverage shows the 7 Navigator regions with press releases and fund news alongside; `26-1-010620` appears for INN 9722063172; the Тыва profile shows 20.0% for 2024.
2. Phase 6: an MCP client lists the tools and gets the same answers as REST for the same questions; outputs include sources and both caveats.
3. Phase 7: two consecutive scheduled runs complete; a run with no source change publishes nothing; a run with a change publishes a release with a correct diff in `CHANGES.md`.
4. `uv run pytest` and `uv run ruff check` pass.

## Review by the owner

Deployment target and enabling the schedule; the Russian texts of the README, OpenAPI descriptions and MCP tool descriptions. Record in `docs/progress.md`.

## Hand-off

Update `docs/progress.md` (session 4 section): API URL or the reason it is pending, MCP connection details, schedule status, results of the two scheduled runs, open items for after v1. Commit and push.
