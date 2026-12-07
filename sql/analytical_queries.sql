-- 1. Volume Spike Detection using CTE + Window Functions
WITH market_windows AS (
    SELECT
        a.symbol,
        f.trade_date,
        f.close_price,
        f.volume,
        LAG(f.close_price) OVER (PARTITION BY a.symbol ORDER BY f.trade_date) AS prev_close,
        AVG(f.volume) OVER (
            PARTITION BY a.symbol
            ORDER BY f.trade_date
            ROWS BETWEEN 29 PRECEDING AND CURRENT ROW
        ) AS avg_vol_30d
    FROM fact_daily_market_data f
    JOIN dim_assets a ON f.asset_id = a.asset_id
),
volume_spikes AS (
    SELECT
        symbol,
        trade_date,
        close_price,
        ROUND(((close_price - prev_close) / NULLIF(prev_close, 0)) * 100, 2) AS daily_return_pct,
        volume,
        ROUND(avg_vol_30d, 0) AS avg_vol_30d,
        ROUND((volume / NULLIF(avg_vol_30d, 0))::NUMERIC, 2) AS volume_spike_ratio
    FROM market_windows
)
SELECT *
FROM volume_spikes
WHERE volume_spike_ratio >= 1.30
ORDER BY trade_date DESC, volume_spike_ratio DESC;

-- 2. Golden Cross / Death Cross Detection
WITH ma_signals AS (
    SELECT
        a.symbol,
        f.trade_date,
        f.close_price,
        f.ma_7d,
        f.ma_30d,
        LAG(f.ma_7d) OVER (PARTITION BY a.symbol ORDER BY f.trade_date) AS prev_ma_7d,
        LAG(f.ma_30d) OVER (PARTITION BY a.symbol ORDER BY f.trade_date) AS prev_ma_30d
    FROM fact_daily_market_data f
    JOIN dim_assets a ON f.asset_id = a.asset_id
)
SELECT
    symbol,
    trade_date,
    close_price,
    ROUND(ma_7d, 2) AS ma_7d,
    ROUND(ma_30d, 2) AS ma_30d,
    CASE
        WHEN prev_ma_7d <= prev_ma_30d AND ma_7d > ma_30d THEN 'BULLISH_CROSSOVER'
        WHEN prev_ma_7d >= prev_ma_30d AND ma_7d < ma_30d THEN 'BEARISH_CROSSOVER'
        ELSE 'HOLD'
    END AS trend_signal
FROM ma_signals
WHERE (prev_ma_7d <= prev_ma_30d AND ma_7d > ma_30d)
   OR (prev_ma_7d >= prev_ma_30d AND ma_7d < ma_30d)
ORDER BY trade_date DESC;

-- 3. Top 3 Best & Worst Days per Asset
WITH ranked_performance AS (
    SELECT
        a.symbol,
        f.trade_date,
        f.close_price,
        ROUND(f.daily_return * 100, 2) AS daily_return_pct,
        RANK() OVER (PARTITION BY a.symbol ORDER BY f.daily_return DESC NULLS LAST) AS best_rank,
        RANK() OVER (PARTITION BY a.symbol ORDER BY f.daily_return ASC NULLS LAST) AS worst_rank
    FROM fact_daily_market_data f
    JOIN dim_assets a ON f.asset_id = a.asset_id
)
SELECT
    symbol,
    trade_date,
    close_price,
    daily_return_pct,
    CASE WHEN best_rank <= 3 THEN 'TOP_GAIN' ELSE 'TOP_LOSS' END AS category
FROM ranked_performance
WHERE best_rank <= 3 OR worst_rank <= 3
ORDER BY symbol, daily_return_pct DESC;