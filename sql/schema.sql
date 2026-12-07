CREATE TABLE IF NOT EXISTS dim_assets (
    asset_id SERIAL PRIMARY KEY,
    symbol VARCHAR(16) UNIQUE NOT NULL,
    asset_type VARCHAR(30) DEFAULT 'EQUITY',
    currency VARCHAR(10) DEFAULT 'USD',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS raw_market_quotes (
    raw_id BIGSERIAL PRIMARY KEY,
    symbol VARCHAR(16) NOT NULL,
    raw_trade_date VARCHAR(50) NOT NULL,
    raw_payload JSONB NOT NULL,
    ingested_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_raw_symbol_date UNIQUE (symbol, raw_trade_date)
);

CREATE TABLE IF NOT EXISTS fact_daily_market_data (
    record_id BIGSERIAL PRIMARY KEY,
    asset_id INT NOT NULL REFERENCES dim_assets(asset_id) ON DELETE CASCADE,
    trade_date DATE NOT NULL,
    open_price NUMERIC(14, 4) NOT NULL,
    high_price NUMERIC(14, 4) NOT NULL,
    low_price NUMERIC(14, 4) NOT NULL,
    close_price NUMERIC(14, 4) NOT NULL,
    volume BIGINT NOT NULL,
    daily_return NUMERIC(12, 6),
    cumulative_return NUMERIC(12, 6),
    ma_7d NUMERIC(14, 4),
    ma_30d NUMERIC(14, 4),
    volatility_7d NUMERIC(12, 6),
    volume_ma_7d NUMERIC(18, 2),
    volume_ratio_7d NUMERIC(10, 4),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_fact_asset_date UNIQUE (asset_id, trade_date)
);

CREATE TABLE IF NOT EXISTS etl_pipeline_runs (
    run_id SERIAL PRIMARY KEY,
    pipeline_step VARCHAR(50) NOT NULL,
    symbol VARCHAR(16),
    last_extracted_date DATE,
    rows_processed INT DEFAULT 0,
    status VARCHAR(20) NOT NULL CHECK (status IN ('SUCCESS', 'FAILED')),
    error_message TEXT,
    started_at TIMESTAMPTZ DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_fact_asset_date
    ON fact_daily_market_data (asset_id, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_raw_symbol_ingested
    ON raw_market_quotes (symbol, ingested_at DESC);

CREATE INDEX IF NOT EXISTS idx_runs_symbol_status
    ON etl_pipeline_runs (symbol, status, last_extracted_date DESC);