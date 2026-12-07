from datetime import datetime, timezone
import pandas as pd
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL, SYMBOLS, get_logger

logger = get_logger("transform")
engine = create_engine(DATABASE_URL)


def transform_symbol(symbol: str):
    started_at = datetime.now(timezone.utc)
    logger.info(f"[{symbol}] Starting Pandas transformation...")

    try:
        query = text("""
            SELECT a.asset_id, r.raw_trade_date, r.raw_payload
            FROM raw_market_quotes r
            JOIN dim_assets a ON r.symbol = a.symbol
            WHERE r.symbol = :symbol
        """)
        raw_df = pd.read_sql(query, engine, params={"symbol": symbol})

        if raw_df.empty:
            logger.warning(f"[{symbol}] No raw rows found to transform.")
            return

        quotes_df = pd.json_normalize(raw_df["raw_payload"])
        df = pd.concat([raw_df[["asset_id", "raw_trade_date"]], quotes_df], axis=1)

        df = df.rename(columns={
            "raw_trade_date": "trade_date",
            "1. open": "open_price",
            "2. high": "high_price",
            "3. low": "low_price",
            "4. close": "close_price",
            "5. volume": "volume",
        })

        df["trade_date"] = pd.to_datetime(df["trade_date"], utc=True, errors="coerce").dt.date

        numeric_cols = ["open_price", "high_price", "low_price", "close_price", "volume"]
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        initial_count = len(df)
        df = df.dropna(subset=["trade_date", "open_price", "high_price", "low_price", "close_price", "volume"])
        df = df[(df["close_price"] > 0) & (df["volume"] >= 0)]
        df = df.drop_duplicates(subset=["asset_id", "trade_date"], keep="last")
        df = df.sort_values("trade_date").reset_index(drop=True)
        logger.info(f"[{symbol}] Cleaned rows: {initial_count} -> {len(df)}")

        df["daily_return"] = df["close_price"].pct_change()
        df["cumulative_return"] = (1 + df["daily_return"].fillna(0)).cumprod() - 1
        df["ma_7d"] = df["close_price"].rolling(window=7, min_periods=1).mean()
        df["ma_30d"] = df["close_price"].rolling(window=30, min_periods=1).mean()
        df["volatility_7d"] = df["daily_return"].rolling(window=7, min_periods=2).std()
        df["volume_ma_7d"] = df["volume"].rolling(window=7, min_periods=1).mean()
        df["volume_ratio_7d"] = df["volume"] / df["volume_ma_7d"].replace(0, pd.NA)

        upsert_sql = text("""
            INSERT INTO fact_daily_market_data (
                asset_id, trade_date, open_price, high_price, low_price, close_price, volume,
                daily_return, cumulative_return, ma_7d, ma_30d, volatility_7d, volume_ma_7d, volume_ratio_7d, updated_at
            ) VALUES (
                :asset_id, :trade_date, :open_price, :high_price, :low_price, :close_price, :volume,
                :daily_return, :cumulative_return, :ma_7d, :ma_30d, :volatility_7d, :volume_ma_7d, :volume_ratio_7d, NOW()
            )
            ON CONFLICT (asset_id, trade_date) DO UPDATE SET
                open_price = EXCLUDED.open_price,
                high_price = EXCLUDED.high_price,
                low_price = EXCLUDED.low_price,
                close_price = EXCLUDED.close_price,
                volume = EXCLUDED.volume,
                daily_return = EXCLUDED.daily_return,
                cumulative_return = EXCLUDED.cumulative_return,
                ma_7d = EXCLUDED.ma_7d,
                ma_30d = EXCLUDED.ma_30d,
                volatility_7d = EXCLUDED.volatility_7d,
                volume_ma_7d = EXCLUDED.volume_ma_7d,
                volume_ratio_7d = EXCLUDED.volume_ratio_7d,
                updated_at = NOW();
        """)

        records = df.where(pd.notnull(df), None).to_dict(orient="records")
        with engine.begin() as conn:
            conn.execute(upsert_sql, records)
            conn.execute(
                text("""
                    INSERT INTO etl_pipeline_runs
                    (pipeline_step, symbol, last_extracted_date, rows_processed, status, started_at, finished_at)
                    VALUES ('TRANSFORM', :symbol, :max_dt, :cnt, 'SUCCESS', :started, NOW())
                """),
                {"symbol": symbol, "max_dt": df["trade_date"].max(), "cnt": len(records), "started": started_at},
            )

        logger.info(f"[{symbol}] Successfully loaded {len(records)} analytical records.")

    except Exception as exc:
        logger.error(f"[{symbol}] Transformation failed: {exc}")
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO etl_pipeline_runs
                    (pipeline_step, symbol, status, error_message, started_at, finished_at)
                    VALUES ('TRANSFORM', :symbol, 'FAILED', :err, :started, NOW())
                """),
                {"symbol": symbol, "err": str(exc), "started": started_at},
            )
        raise


def run_transformations(symbols: list[str] = SYMBOLS):
    for symbol in symbols:
        transform_symbol(symbol)


if __name__ == "__main__":
    run_transformations()