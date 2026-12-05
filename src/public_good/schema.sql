-- Public Good API schema, version 1.2.0 (1.0.0 plus the session 2 and session 3
-- amendments noted in docs/progress.md).
-- One relational schema for the local state database, the API database and the dump
-- (master plan, section 4). SQLite dialect; DuckDB reads it through its SQLite extension.
--
-- Dates (master plan, section 4, "Dates"):
--   period_start / period_end  what the fact describes;
--   published_at               when the source published it;
--   fetched_at                 when we fetched it (snapshot);
--   first_seen_at / last_seen_at / removed_at  our observation history (source_record).
-- All timestamps are ISO 8601 strings in UTC; dates are ISO 8601 'YYYY-MM-DD'.
--
-- Confidence levels used by mention and link: identifier, curated, unique_name, candidate.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', '1.2.0');

-- Provenance -----------------------------------------------------------------

CREATE TABLE IF NOT EXISTS source (
    id          TEXT PRIMARY KEY,          -- 'x5_navigator', 'tochno_pres_grants', ...
    name        TEXT NOT NULL,
    base_url    TEXT NOT NULL,
    license     TEXT,
    terms_note  TEXT,
    robots_note TEXT
);

-- One row per fetch command run.
CREATE TABLE IF NOT EXISTS fetch_run (
    id          TEXT PRIMARY KEY,
    target      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT                       -- 'ok', 'partial', 'failed'
);

-- One row per fetch attempt, including failures and unchanged responses.
CREATE TABLE IF NOT EXISTS snapshot (
    id             INTEGER PRIMARY KEY,
    source_id      TEXT NOT NULL REFERENCES source (id),
    run_id         TEXT REFERENCES fetch_run (id),
    url            TEXT NOT NULL,
    method         TEXT NOT NULL DEFAULT 'GET',
    fetched_at     TEXT NOT NULL,
    http_status    INTEGER,                -- NULL when no response was received
    error          TEXT,                   -- NULL on success
    etag           TEXT,
    last_modified  TEXT,
    content_type   TEXT,
    content_length INTEGER,
    content_sha256 TEXT,                   -- NULL when there is no body
    storage_path   TEXT,                   -- relative to the data directory
    -- NULL: the body is this response. Otherwise the body is an earlier snapshot's blob:
    --   'not_modified'   HTTP 304 to a conditional GET;
    --   'head_unchanged' HEAD returned the same ETag or Last-Modified, no GET was sent;
    --   'same_content'   200 with bytes that differ only in rendering (same content key).
    reuse_basis    TEXT CHECK (reuse_basis IN ('not_modified', 'head_unchanged', 'same_content'))
);
CREATE INDEX IF NOT EXISTS snapshot_url ON snapshot (url, fetched_at);
CREATE INDEX IF NOT EXISTS snapshot_source ON snapshot (source_id, run_id);

CREATE TABLE IF NOT EXISTS source_record (
    id               INTEGER PRIMARY KEY,
    snapshot_id      INTEGER NOT NULL REFERENCES snapshot (id),  -- where this version was first seen
    last_snapshot_id INTEGER NOT NULL REFERENCES snapshot (id),  -- newest snapshot that had it
    source_id     TEXT NOT NULL REFERENCES source (id),
    record_kind   TEXT NOT NULL,           -- 'x5_project', 'x5_chip', 'press_item', 'fund_news', ...
    natural_key   TEXT NOT NULL,
    record_sha256 TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    removed_at    TEXT,
    missing_count INTEGER NOT NULL DEFAULT 0,  -- successful fetches in a row without it
    UNIQUE (source_id, record_kind, natural_key, record_sha256)
);

-- Reference and core entities --------------------------------------------------

CREATE TABLE IF NOT EXISTS territory (
    id         TEXT PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN
                 ('country', 'federal_district', 'region', 'municipality', 'settlement')),
    name       TEXT NOT NULL,
    oktmo      TEXT,
    okato      TEXT,
    iso_3166_2 TEXT,
    parent_id  TEXT REFERENCES territory (id),
    lat        REAL,                       -- settlements: coordinates from tochno.st settlements
    lon        REAL,
    valid_from TEXT,
    valid_to   TEXT,
    origin_source_id TEXT REFERENCES source (id)  -- the source the territory was built from
);
CREATE INDEX IF NOT EXISTS territory_oktmo ON territory (oktmo);

CREATE TABLE IF NOT EXISTS territory_alias (
    territory_id TEXT NOT NULL REFERENCES territory (id),
    alias        TEXT NOT NULL,
    source_id    TEXT REFERENCES source (id),
    curated      INTEGER NOT NULL DEFAULT 0,
    basis        TEXT,                     -- 'name' (exact normalized name) or 'alias_file'
    PRIMARY KEY (territory_id, alias, source_id)
);

CREATE TABLE IF NOT EXISTS organization (
    id             TEXT PRIMARY KEY,
    inn            TEXT UNIQUE,
    ogrn           TEXT,
    ogrn_variants  INTEGER,                -- distinct OGRNs seen with this INN
    name_canonical TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organization_name (
    organization_id TEXT NOT NULL REFERENCES organization (id),
    name            TEXT NOT NULL,
    source_id       TEXT REFERENCES source (id),
    PRIMARY KEY (organization_id, name, source_id)
);

CREATE TABLE IF NOT EXISTS program (
    id                    TEXT PRIMARY KEY,
    owner_organization_id TEXT REFERENCES organization (id),
    name                  TEXT NOT NULL,
    kind                  TEXT NOT NULL,   -- 'program', 'campaign', 'contest', 'fund', 'fund_direction',
                                           -- 'x5_esg_program' (curated/program_crosswalk.csv)
    url                   TEXT,
    description_short     TEXT,
    source_record_id      INTEGER REFERENCES source_record (id)
);

-- The name each source publishes for a program, with the source record it comes from.
CREATE TABLE IF NOT EXISTS program_alias (
    program_id       TEXT NOT NULL REFERENCES program (id),
    alias            TEXT NOT NULL,
    source_id        TEXT NOT NULL REFERENCES source (id),
    source_ref       TEXT,                 -- '<record kind>:<natural key>', as in the crosswalk
    url              TEXT,
    source_record_id INTEGER REFERENCES source_record (id),
    PRIMARY KEY (program_id, alias, source_id)
);

CREATE TABLE IF NOT EXISTS program_relation (
    parent_id TEXT NOT NULL REFERENCES program (id),
    child_id  TEXT NOT NULL REFERENCES program (id),
    relation  TEXT NOT NULL,               -- 'includes', ...
    basis     TEXT,                        -- 'source_page' (a source states it) or 'judgement'
    PRIMARY KEY (parent_id, child_id, relation)
);

CREATE TABLE IF NOT EXISTS document (
    id               TEXT PRIMARY KEY,
    source_record_id INTEGER REFERENCES source_record (id),
    url              TEXT NOT NULL,
    title            TEXT,
    published_at     TEXT,
    doc_kind         TEXT NOT NULL,        -- 'press_release', 'announcement', 'results', 'monthly_report', ...
    period_start     TEXT,
    period_end       TEXT,
    pdf_url          TEXT,
    source_tag       TEXT,                 -- the source's own program tag, for example the X5 ESG program
    text             TEXT
);

CREATE TABLE IF NOT EXISTS grant_application (
    req_num          TEXT PRIMARY KEY,
    contest          TEXT,
    year             INTEGER,
    organization_id  TEXT REFERENCES organization (id),
    territory_id     TEXT REFERENCES territory (id),
    direction        TEXT,
    project_title    TEXT,
    date_req         TEXT,
    implem_start     TEXT,
    implem_end       TEXT,
    money_req_grant  REAL,
    cofunding        REAL,
    total_money      REAL,
    winner           INTEGER,
    pj_geo_raw       TEXT,
    link             TEXT,
    source_record_id INTEGER REFERENCES source_record (id)
);

CREATE TABLE IF NOT EXISTS indicator (
    id                    TEXT PRIMARY KEY,
    name                  TEXT NOT NULL,
    unit                  TEXT,
    source_id             TEXT REFERENCES source (id),
    methodology_url       TEXT,
    source_indicator_code TEXT              -- the source's own code or column name
);

-- Statistics and reported figures. Reported figures (indicators 'reported_*') have the
-- document as subject, 'figure-NNN' as breakdown, the publication date as period, method
-- 'regex' and the sentence they came from; the period they describe is in the snippet.
CREATE TABLE IF NOT EXISTS observation (
    indicator_id     TEXT NOT NULL REFERENCES indicator (id),
    subject_type     TEXT NOT NULL,        -- 'territory', 'program', 'organization', 'document'
    subject_id       TEXT NOT NULL,
    breakdown        TEXT NOT NULL DEFAULT '',
    period_start     TEXT NOT NULL,
    period_end       TEXT NOT NULL,
    value            REAL,
    value_text       TEXT,
    source_record_id INTEGER REFERENCES source_record (id),
    method           TEXT,                 -- NULL for source tables, 'regex' for extracted figures
    snippet          TEXT,
    PRIMARY KEY (indicator_id, subject_type, subject_id, breakdown, period_start, period_end)
);

-- Claims and links -------------------------------------------------------------

CREATE TABLE IF NOT EXISTS presence_claim (
    program_id       TEXT NOT NULL REFERENCES program (id),
    territory_id     TEXT NOT NULL REFERENCES territory (id),
    status           TEXT NOT NULL CHECK (status IN ('present', 'absent')),
    period_start     TEXT NOT NULL,
    period_end       TEXT NOT NULL,
    evidence_kind    TEXT NOT NULL DEFAULT 'chip',
    source_record_id INTEGER NOT NULL REFERENCES source_record (id),
    PRIMARY KEY (program_id, territory_id, period_start, period_end, source_record_id)
);

CREATE TABLE IF NOT EXISTS mention (
    document_id TEXT NOT NULL REFERENCES document (id),
    entity_type TEXT NOT NULL CHECK (entity_type IN ('program', 'territory', 'organization')),
    entity_id   TEXT NOT NULL,
    method      TEXT NOT NULL,             -- 'dictionary', 'source_tag', 'source_page',
                                           -- 'region_pattern', 'town_pattern', 'fund_name',
                                           -- 'quoted_name' (mentions.py)
    confidence  TEXT NOT NULL CHECK (confidence IN
                  ('identifier', 'curated', 'unique_name', 'candidate')),
    snippet     TEXT,
    PRIMARY KEY (document_id, entity_type, entity_id, method)
);

CREATE TABLE IF NOT EXISTS link (
    entity_a_type TEXT NOT NULL,
    entity_a_id   TEXT NOT NULL,
    entity_b_type TEXT NOT NULL,
    entity_b_id   TEXT NOT NULL,
    link_type     TEXT NOT NULL,           -- 'results_of', 'grant_for', ...
    basis         TEXT NOT NULL,           -- 'inn', 'oktmo', 'url', 'mapping_file', 'name',
                                           -- 'slug', 'inn_and_title'
    confidence    TEXT NOT NULL CHECK (confidence IN
                    ('identifier', 'curated', 'unique_name', 'candidate')),
    evidence      TEXT,
    reviewed_by   TEXT,
    PRIMARY KEY (entity_a_type, entity_a_id, entity_b_type, entity_b_id, link_type)
);
