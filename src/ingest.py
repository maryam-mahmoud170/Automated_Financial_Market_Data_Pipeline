import json
import time
import requests
from datetime import datetime, timezone
from sqlalchemy import create_engine, text
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from pymongo import MongoClient

from src.config import API_KEY, DATABASE_URL, MONGO_URI, SYMBOLS, get_logger

logger = get_logger("ingest")
engine = create_engine(DATABASE_URL)

REQUIRED_QUOTE_KEYS = {"1. open", "2. high", "3. low", "4. close", "5. volume"}


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, min=3, max=20),
    retry=retry_if_exception_type((requests.RequestException, ValueError)),
    reraise=True,
)
def fetch_daily_market_data(symbol: str) -> dict:
    url = "https://www.alphavantage.co/query"
    params = {
        "function": "TIME_SERIES_DAILY",
        "symbol": symbol,
        "outputsize": "compact",
        "apikey": API_KEY,
    }
    logger.info(f"[{symbol}] Calling financial REST API...")
    response = requests.get(url, params=params, timeout=20)
    response.raise_for_status()
    payload = response.json()

    if "Time Series (Daily)" not in payload:
        api_msg = payload.get("Information") or payload.get("Note") or payload.get("Error Message") or str(payload)[:200]
        raise ValueError(f"[{symbol}] Invalid API response payload: {api_msg}")

    time_series = payload["Time Series (Daily)"]
    if not isinstance(time_series, dict) or len(time_series) == 0:
        raise ValueError(f"[{symbol}] Time Series dictionary is empty.")

    return payload


def validate_quote_record(quote: dict) -> bool:
    return REQUIRED_QUOTE_KEYS.issubset(quote.keys())


def store_original_json_in_mongo(symbol: str, payload: dict):
    if not MONGO_URI:
        return
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        db = client["financial_market_raw"]
        db["api_json_documents"].insert_one({
            "symbol": symbol,
            "source": "alphavantage_time_series_daily",
            "fetched_at_utc": datetime.now(timezone.utc),
            "raw_document": payload,
        })
        client.close()
        logger.info(f"[{symbol}] Saved original API JSON document to MongoDB.")
    except Exception as exc:
        logger.warning(f"[{symbol}] MongoDB optional write skipped/failed: {exc}")


def get_incremental_watermark(symbol: str) -> str | None:
    query = text("""
        SELECT MAX(last_extracted_date)
        FROM etl_pipeline_runs
        WHERE symbol = :symbol AND pipeline_step = 'INGEST' AND status = 'SUCCESS'
    """)
    with engine.connect() as conn:
        res = conn.execute(query, {"symbol": symbol}).scalar()
        return res.isoformat() if res else None


def run_ingestion(symbols: list[str] = SYMBOLS):
    for idx, symbol in enumerate(symbols):
        started_at = datetime.now(timezone.utc)
        try:
            payload = fetch_daily_market_data(symbol)
            store_original_json_in_mongo(symbol, payload)

            last_date = get_incremental_watermark(symbol)
            time_series = payload["Time Series (Daily)"]

            new_entries = {
                dt: quote for dt, quote in time_series.items()
                if (not last_date or dt > last_date) and validate_quote_record(quote)
            }

            with engine.begin() as conn:
                conn.execute(
                    text("INSERT INTO dim_assets (symbol) VALUES (:symbol) ON CONFLICT (symbol) DO NOTHING"),
                    {"symbol": symbol},
                )

                for trade_dt, quote in new_entries.items():
                    conn.execute(
                        text("""
                            INSERT INTO raw_market_quotes (symbol, raw_trade_date, raw_payload)
                            VALUES (:symbol, :dt, CAST(:payload AS JSONB))
                            ON CONFLICT (symbol, raw_trade_date) DO NOTHING
                        """),
                        {"symbol": symbol, "dt": trade_dt, "payload": json.dumps(quote)},
                    )

                max_dt = max(new_entries.keys()) if new_entries else last_date
                conn.execute(
                    text("""
                        INSERT INTO etl_pipeline_runs
                        (pipeline_step, symbol, last_extracted_date, rows_processed, status, started_at, finished_at)
                        VALUES ('INGEST', :symbol, :max_dt, :cnt, 'SUCCESS', :started, NOW())
                    """),
                    {"symbol": symbol, "max_dt": max_dt, "cnt": len(new_entries), "started": started_at},
                )

            logger.info(f"[{symbol}] Ingestion complete. New records loaded: {len(new_entries)} (watermark={max_dt}).")

            if idx < len(symbols) - 1:
                time.sleep(13)

        except Exception as exc:
            logger.error(f"[{symbol}] Ingestion failed: {exc}")
            with engine.begin() as conn:
                conn.execute(
                    text("""
                        INSERT INTO etl_pipeline_runs
                        (pipeline_step, symbol, status, error_message, started_at, finished_at)
                        VALUES ('INGEST', :symbol, 'FAILED', :err, :started, NOW())
                    """),
                    {"symbol": symbol, "err": str(exc), "started": started_at},
                )
            raise


if __name__ == "__main__":
    run_ingestion()