"""SQL DDL definitions for the Postgres/TimescaleDB schema.

Raw SQL only — no ORM. Statements are executed directly via asyncpg.
"""

from __future__ import annotations

CREATE_ANALYSIS_RUNS_TABLE: str = """
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id          TEXT PRIMARY KEY,
    status          TEXT NOT NULL DEFAULT 'running'
                    CHECK (status IN ('running', 'completed', 'failed')),
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    completed_at    TIMESTAMPTZ,
    total_listings  INTEGER DEFAULT 0,
    summary         TEXT
);
"""

CREATE_RAW_LISTINGS_TABLE: str = """
CREATE TABLE IF NOT EXISTS raw_listings (
    id                  SERIAL PRIMARY KEY,
    run_id              TEXT REFERENCES analysis_runs(run_id),
    listing_id          TEXT,
    source_url          TEXT,
    raw_title           TEXT,
    raw_price           TEXT,
    raw_area            TEXT,
    raw_location        TEXT,
    raw_property_type   TEXT,
    raw_description     TEXT,
    rera_number         TEXT,
    is_waqf             BOOLEAN DEFAULT FALSE,
    scraped_at          TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (run_id, listing_id)
);
"""

CREATE_CLEANED_LISTINGS_TABLE: str = """
CREATE TABLE IF NOT EXISTS cleaned_listings (
    id                              SERIAL PRIMARY KEY,
    run_id                          TEXT REFERENCES analysis_runs(run_id),
    listing_id                      TEXT NOT NULL,
    source_url                      TEXT,
    title_en                        TEXT,
    price_sar                       NUMERIC(15, 2),
    area_sqm                        NUMERIC(10, 2),
    price_per_sqm                   NUMERIC(12, 2),
    district                        TEXT,
    property_type                   TEXT,
    rera_number                     TEXT,
    is_waqf                         BOOLEAN DEFAULT FALSE,
    is_foreign_ownership_restricted BOOLEAN DEFAULT FALSE,
    normalized_at                   TIMESTAMPTZ,
    created_at                      TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (run_id, listing_id)
);
"""

CREATE_COMPLIANCE_FLAGS_TABLE: str = """
CREATE TABLE IF NOT EXISTS compliance_flags (
    id              SERIAL PRIMARY KEY,
    listing_id      TEXT NOT NULL,
    run_id          TEXT REFERENCES analysis_runs(run_id),
    flag_type       TEXT NOT NULL,
    severity        TEXT NOT NULL
                    CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    description     TEXT,
    flagged_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
"""

CREATE_PRICE_HISTORY_TABLE: str = """
CREATE TABLE IF NOT EXISTS price_history (
    id              SERIAL,
    listing_id      TEXT NOT NULL,
    district        TEXT,
    price_sar       NUMERIC(15, 2),
    price_per_sqm   NUMERIC(12, 2),
    recorded_at     TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (id, recorded_at)
);
"""

CONVERT_PRICE_HISTORY_TO_HYPERTABLE: str = (
    "SELECT create_hypertable('price_history', 'recorded_at', "
    "if_not_exists => TRUE);"
)

CREATE_DISTRICT_INDEX: str = (
    "CREATE INDEX IF NOT EXISTS idx_cleaned_listings_district "
    "ON cleaned_listings(district);"
)

CREATE_RUN_ID_INDEX: str = (
    "CREATE INDEX IF NOT EXISTS idx_cleaned_listings_run_id "
    "ON cleaned_listings(run_id);"
)

# Phase 6E: runs are created as 'queued' by the API before the worker picks
# them up, and keep their request params and full report (summary is 500 chars).
ALTER_ANALYSIS_RUNS_FOR_RUN_API: str = """
ALTER TABLE analysis_runs DROP CONSTRAINT IF EXISTS analysis_runs_status_check;
ALTER TABLE analysis_runs ADD CONSTRAINT analysis_runs_status_check
    CHECK (status IN ('queued', 'running', 'completed', 'completed_no_data', 'failed'));
ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS params JSONB;
ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS report TEXT;
"""

# Per-run agent progress timeline. UNIQUE (run_id, seq) doubles as the
# (run_id, seq) index used by "events after seq" reads.
CREATE_RUN_EVENTS_TABLE: str = """
CREATE TABLE IF NOT EXISTS run_events (
    id          BIGSERIAL PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    seq         INTEGER NOT NULL,
    node        TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('started', 'completed', 'failed')),
    message     TEXT,
    payload     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT run_events_run_seq_key UNIQUE (run_id, seq)
);
"""

# Phase 6E.1: demo (mock) vs live data separation. NOT NULL DEFAULT TRUE
# backfills every pre-existing row as demo in the same statement; new rows
# are written with the run's explicit mode.
ADD_DATA_MODE_COLUMNS: str = """
ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS use_mock_data BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE raw_listings ADD COLUMN IF NOT EXISTS is_mock BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE cleaned_listings ADD COLUMN IF NOT EXISTS is_mock BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE price_history ADD COLUMN IF NOT EXISTS is_mock BOOLEAN NOT NULL DEFAULT TRUE;
CREATE INDEX IF NOT EXISTS idx_cleaned_listings_is_mock ON cleaned_listings(is_mock, district);
CREATE INDEX IF NOT EXISTS idx_price_history_is_mock ON price_history(is_mock, recorded_at DESC);
"""

# Phase 6E.2: per-run data funnel (found → valid → dropped by reason).
ADD_RUN_DATA_FUNNEL: str = """
ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS data_funnel JSONB;
"""

# Phase 6E.3b: where a live listing's values came from (search-result snippets).
ADD_RAW_LISTING_PROVENANCE: str = """
ALTER TABLE raw_listings ADD COLUMN IF NOT EXISTS portal TEXT;
ALTER TABLE raw_listings ADD COLUMN IF NOT EXISTS price_source TEXT;
ALTER TABLE raw_listings ADD COLUMN IF NOT EXISTS area_source TEXT;
ALTER TABLE raw_listings ADD COLUMN IF NOT EXISTS area_issue TEXT;
"""

# Phase 6E.3c: price/m² outlier flag (kept, never an "undervalued" pick) and
# per-step durations of a run (node → seconds).
ADD_OUTLIER_AND_STEP_DURATIONS: str = """
ALTER TABLE cleaned_listings ADD COLUMN IF NOT EXISTS is_price_outlier BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE cleaned_listings ADD COLUMN IF NOT EXISTS outlier_reason TEXT;
ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS step_durations JSONB;
"""

# Phase 6E.3d: advertisement licence number as shown in the listing text
# (unverified). The legacy rera_number / is_foreign_ownership_restricted
# columns are kept for old rows but no longer written or served.
ADD_AD_LICENCE_NUMBER: str = """
ALTER TABLE raw_listings ADD COLUMN IF NOT EXISTS ad_licence_number TEXT;
ALTER TABLE cleaned_listings ADD COLUMN IF NOT EXISTS ad_licence_number TEXT;
"""

CREATE_ANALYSIS_RUNS_CREATED_INDEX: str = (
    "CREATE INDEX IF NOT EXISTS idx_analysis_runs_created_at "
    "ON analysis_runs(created_at DESC);"
)

ALL_SCHEMAS: list[str] = [
    CREATE_ANALYSIS_RUNS_TABLE,
    CREATE_RAW_LISTINGS_TABLE,
    CREATE_CLEANED_LISTINGS_TABLE,
    CREATE_COMPLIANCE_FLAGS_TABLE,
    CREATE_PRICE_HISTORY_TABLE,
    CONVERT_PRICE_HISTORY_TO_HYPERTABLE,
    CREATE_DISTRICT_INDEX,
    CREATE_RUN_ID_INDEX,
    ALTER_ANALYSIS_RUNS_FOR_RUN_API,
    CREATE_RUN_EVENTS_TABLE,
    CREATE_ANALYSIS_RUNS_CREATED_INDEX,
    ADD_DATA_MODE_COLUMNS,
    ADD_RUN_DATA_FUNNEL,
    ADD_RAW_LISTING_PROVENANCE,
    ADD_OUTLIER_AND_STEP_DURATIONS,
    ADD_AD_LICENCE_NUMBER,
]
