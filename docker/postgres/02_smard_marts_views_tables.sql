-- Exact Project 1 (smard-elt-monitor) tables, staging views, mart tables,
-- plus Project 3 agent_ops observability tables.

-- =============================================================================
-- 1. RAW & QUARANTINE TABLES (Project 1 parity)
-- =============================================================================
CREATE TABLE IF NOT EXISTS raw.ingestion_runs (
    run_id UUID PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL,
    series_requested INTEGER NOT NULL,
    records_extracted INTEGER NOT NULL DEFAULT 0,
    records_valid INTEGER NOT NULL DEFAULT 0,
    records_quarantined INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS raw.smard_measurements (
    timestamp_utc TIMESTAMPTZ NOT NULL,
    filter_id INTEGER NOT NULL,
    series_name TEXT NOT NULL,
    category TEXT NOT NULL,
    region TEXT NOT NULL,
    resolution TEXT NOT NULL,
    unit TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    run_id UUID NOT NULL REFERENCES raw.ingestion_runs(run_id),
    PRIMARY KEY (timestamp_utc, filter_id, region, resolution)
);

CREATE INDEX IF NOT EXISTS idx_smard_measurements_filter_ts
    ON raw.smard_measurements (filter_id, timestamp_utc DESC);

CREATE INDEX IF NOT EXISTS idx_smard_measurements_ingested_at
    ON raw.smard_measurements (ingested_at DESC);

CREATE TABLE IF NOT EXISTS quarantine.smard_rejected_records (
    id BIGSERIAL PRIMARY KEY,
    record_hash TEXT NOT NULL UNIQUE,
    run_id UUID NOT NULL REFERENCES raw.ingestion_runs(run_id),
    quarantined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    filter_id INTEGER,
    series_name TEXT,
    region TEXT,
    resolution TEXT,
    raw_timestamp_ms BIGINT,
    raw_value DOUBLE PRECISION,
    failure_reason TEXT NOT NULL,
    raw_payload JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_quarantine_run_id
    ON quarantine.smard_rejected_records (run_id);

CREATE INDEX IF NOT EXISTS idx_quarantine_at
    ON quarantine.smard_rejected_records (quarantined_at DESC);

-- =============================================================================
-- 2. STAGING VIEWS (Project 1 dbt parity)
-- =============================================================================
CREATE OR REPLACE VIEW staging.stg_smard_measurements AS
SELECT
    md5(
        timestamp_utc::text
        || '|' || filter_id::text
        || '|' || region
        || '|' || resolution
    ) AS measurement_key,
    timestamp_utc,
    timestamp_utc AT TIME ZONE 'Europe/Berlin' AS timestamp_berlin,
    (timestamp_utc AT TIME ZONE 'UTC')::date AS date_utc,
    EXTRACT(HOUR FROM (timestamp_utc AT TIME ZONE 'UTC'))::integer AS hour_utc,
    filter_id,
    series_name,
    category,
    CASE
        WHEN series_name IN ('biomass', 'hydropower', 'wind_offshore', 'wind_onshore', 'photovoltaics')
            THEN 'renewable'
        WHEN series_name IN ('brown_coal', 'hard_coal', 'natural_gas')
            THEN 'conventional'
        WHEN series_name = 'total_grid_load'
            THEN 'load'
        WHEN series_name = 'day_ahead_price'
            THEN 'market'
        ELSE 'other'
    END AS energy_group,
    (
        series_name IN ('biomass', 'hydropower', 'wind_offshore', 'wind_onshore', 'photovoltaics')
    ) AS is_renewable,
    region,
    resolution,
    unit,
    value,
    ingested_at,
    run_id
FROM raw.smard_measurements;

CREATE OR REPLACE VIEW staging.stg_ingestion_runs AS
SELECT
    run_id,
    started_at,
    finished_at,
    (started_at AT TIME ZONE 'UTC')::date AS run_date_utc,
    EXTRACT(EPOCH FROM (finished_at - started_at))::double precision AS duration_seconds,
    status,
    series_requested,
    records_extracted,
    records_valid,
    records_quarantined,
    CASE
        WHEN records_extracted > 0
            THEN ROUND((records_quarantined::numeric / records_extracted) * 100, 2)
        ELSE 0::numeric
    END AS quarantine_rate_pct,
    error_message
FROM raw.ingestion_runs;

CREATE OR REPLACE VIEW staging.stg_quarantine_records AS
SELECT
    id AS quarantine_id,
    record_hash,
    run_id,
    quarantined_at,
    (quarantined_at AT TIME ZONE 'UTC')::date AS quarantine_date_utc,
    filter_id,
    series_name,
    region,
    resolution,
    raw_timestamp_ms,
    raw_value,
    failure_reason,
    CASE
        WHEN failure_reason ILIKE '%not_nullable%' THEN 'null_value'
        WHEN failure_reason ILIKE '%is_finite%' THEN 'non_finite'
        WHEN failure_reason ILIKE '%in_range%'
            OR failure_reason ILIKE '%greater_than%'
            OR failure_reason ILIKE '%less_than%'
            THEN 'out_of_range'
        WHEN failure_reason ILIKE '%isin%' THEN 'invalid_metadata'
        ELSE 'other'
    END AS failure_type,
    raw_payload
FROM quarantine.smard_rejected_records;

-- =============================================================================
-- 3. MART TABLES (Project 1 dbt parity)
-- =============================================================================
CREATE TABLE IF NOT EXISTS marts.mart_hourly_energy_mix (
    timestamp_utc TIMESTAMPTZ PRIMARY KEY,
    timestamp_berlin TIMESTAMP NOT NULL,
    date_utc DATE NOT NULL,
    hour_utc INTEGER NOT NULL,
    biomass_mwh DOUBLE PRECISION NOT NULL,
    hydropower_mwh DOUBLE PRECISION NOT NULL,
    wind_offshore_mwh DOUBLE PRECISION NOT NULL,
    wind_onshore_mwh DOUBLE PRECISION NOT NULL,
    photovoltaics_mwh DOUBLE PRECISION NOT NULL,
    brown_coal_mwh DOUBLE PRECISION NOT NULL,
    hard_coal_mwh DOUBLE PRECISION NOT NULL,
    natural_gas_mwh DOUBLE PRECISION NOT NULL,
    total_renewable_mwh DOUBLE PRECISION NOT NULL,
    total_conventional_mwh DOUBLE PRECISION NOT NULL,
    total_generation_mwh DOUBLE PRECISION NOT NULL,
    total_grid_load_mwh DOUBLE PRECISION,
    day_ahead_price_eur_mwh DOUBLE PRECISION,
    renewable_share_pct NUMERIC(6, 2) NOT NULL,
    net_generation_balance_mwh DOUBLE PRECISION,
    is_negative_price BOOLEAN NOT NULL,
    rolling_24h_avg_price_eur_mwh NUMERIC(10, 2),
    rolling_24h_renewable_share_pct NUMERIC(6, 2),
    price_change_1h_eur_mwh NUMERIC(10, 2)
);

CREATE INDEX IF NOT EXISTS idx_mart_hourly_date_utc
    ON marts.mart_hourly_energy_mix (date_utc DESC);

CREATE TABLE IF NOT EXISTS marts.mart_daily_energy_summary (
    date_utc DATE PRIMARY KEY,
    hours_observed INTEGER NOT NULL,
    total_generation_mwh NUMERIC(14, 2) NOT NULL,
    total_renewable_mwh NUMERIC(14, 2) NOT NULL,
    total_conventional_mwh NUMERIC(14, 2) NOT NULL,
    wind_total_mwh NUMERIC(14, 2) NOT NULL,
    solar_total_mwh NUMERIC(14, 2) NOT NULL,
    total_grid_load_mwh NUMERIC(14, 2),
    renewable_share_pct NUMERIC(6, 2) NOT NULL,
    avg_price_eur_mwh NUMERIC(10, 2),
    min_price_eur_mwh NUMERIC(10, 2),
    max_price_eur_mwh NUMERIC(10, 2),
    negative_price_hours INTEGER NOT NULL,
    rolling_7d_renewable_share_pct NUMERIC(6, 2),
    wow_price_delta_eur_mwh NUMERIC(10, 2)
);

CREATE TABLE IF NOT EXISTS marts.mart_data_quality_daily (
    run_date_utc DATE PRIMARY KEY,
    total_runs INTEGER NOT NULL,
    successful_runs INTEGER NOT NULL,
    failed_runs INTEGER NOT NULL,
    records_extracted BIGINT NOT NULL,
    records_valid BIGINT NOT NULL,
    records_quarantined BIGINT NOT NULL,
    quarantine_rate_pct NUMERIC(6, 2) NOT NULL,
    avg_run_duration_seconds NUMERIC(10, 2),
    null_value_errors INTEGER NOT NULL,
    out_of_range_errors INTEGER NOT NULL,
    other_errors INTEGER NOT NULL
);

-- =============================================================================
-- 4. AGENT OBSERVABILITY TABLES (isolated in agent_ops schema)
-- =============================================================================
CREATE TABLE IF NOT EXISTS agent_ops.agent_traces (
    trace_id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    question TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'auto',
    status TEXT NOT NULL,
    llm_provider TEXT NOT NULL,
    model_name TEXT NOT NULL,
    generated_sql TEXT,
    validated_sql TEXT,
    guardrail_passed BOOLEAN NOT NULL DEFAULT FALSE,
    blocked_reason TEXT,
    row_count INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    total_latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    answer_summary TEXT,
    chart_spec JSONB,
    langfuse_trace_url TEXT
);

CREATE INDEX IF NOT EXISTS idx_agent_traces_created_at
    ON agent_ops.agent_traces (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_agent_traces_status
    ON agent_ops.agent_traces (status);

CREATE TABLE IF NOT EXISTS agent_ops.trace_spans (
    span_id UUID PRIMARY KEY,
    trace_id UUID NOT NULL REFERENCES agent_ops.agent_traces(trace_id) ON DELETE CASCADE,
    step_order INTEGER NOT NULL,
    node_name TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_trace_spans_trace_id
    ON agent_ops.trace_spans (trace_id, step_order ASC);

CREATE TABLE IF NOT EXISTS agent_ops.trace_feedback (
    feedback_id UUID PRIMARY KEY,
    trace_id UUID NOT NULL REFERENCES agent_ops.agent_traces(trace_id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK (rating IN (-1, 1)),
    comment TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_trace_feedback_trace_id
    ON agent_ops.trace_feedback (trace_id);

-- =============================================================================
-- 5. EXPLICIT LEAST-PRIVILEGE GRANTS
-- =============================================================================
GRANT SELECT ON raw.ingestion_runs, raw.smard_measurements TO smard_ro;
GRANT SELECT ON quarantine.smard_rejected_records TO smard_ro;
GRANT SELECT ON staging.stg_smard_measurements, staging.stg_ingestion_runs, staging.stg_quarantine_records TO smard_ro;
GRANT SELECT ON marts.mart_hourly_energy_mix, marts.mart_daily_energy_summary, marts.mart_data_quality_daily TO smard_ro;

GRANT SELECT, INSERT, UPDATE, DELETE ON agent_ops.agent_traces, agent_ops.trace_spans, agent_ops.trace_feedback TO agent_ops_app;
