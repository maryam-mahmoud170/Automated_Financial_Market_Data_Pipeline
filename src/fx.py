"""USD/EGP (or other pairs) daily exchange rates -> table fact_fx_daily.
New file. Does not touch any existing table. Table is created automatically.
Run alone:  python -m src.fx
"""
import json
import time
from datetime import datetime, timezone

import pandas as pd
import requests
from sqlalchemy import create_engine, text
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from src.config import API_KEY, DATABASE_URL, MONGO_URI, get_logger

import os

logger = get_logger("fx")

FX_PAIRS = [p.strip().upper() for p in os.getenv("FX_PAIRS", "USD/EGP").split(",") if p.strip()]
SERIES_KEY = "Time Series FX (Daily)"
NEEDED = {"1. open", "2. high", "3. low", "4. close"}


class ApiRejected(Exception):
    """The API answered, but with a message instead of data (limit, premium, bad symbol). Not retried."""


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=3, max=15),
       retry=retry_if_exception_type(requests.RequestException), reraise=True)
def _get(params: dict) -> dict:
    key = str(params.get("apikey") or "")
    try:
        resp = requests.get("https://www.alphavantage.co/query", params=params, timeout=20)
    except requests.RequestException as exc:      # the URL in this message contains the key -> remove it
        raise requests.RequestException(str(exc).replace(key, "***") if key else str(exc)) from None
    if resp.status_code >= 400:
        raise requests.HTTPError(f"HTTP {resp.status_code} from alphavantage.co")
    return resp.json()


def fetch_fx_daily(pair: str) -> dict:
    from_c, to_c = pair.split("/")
    logger.info(f"[{pair}] Calling FX_DAILY...")
    payload = _get({"function": "FX_DAILY", "from_symbol": from_c, "to_symbol": to_c,
                    "outputsize": "compact", "apikey": API_KEY})
    if SERIES_KEY not in payload:
        msg = payload.get("Information") or payload.get("Note") or payload.get("Error Message") or str(payload)[:200]
        raise ApiRejected(f"[{pair}] API did not return data: {msg}")
    return payload


def parse_fx_payload(payload: dict) -> pd.DataFrame:
    rows = []
    for day, q in payload[SERIES_KEY].items():
        if not NEEDED.issubset(q.keys()):
            continue
        rows.append({"rate_date": day, "open_rate": float(q["1. open"]), "high_rate": float(q["2. high"]),
                     "low_rate": float(q["3. low"]), "close_rate": float(q["4. close"])})
    df = pd.DataFrame(rows).sort_values("rate_date").reset_index(drop=True)
    df["daily_change_pct"] = df["close_rate"].pct_change()          # fraction, like daily_return in stocks
    df["ma_7d"] = df["close_rate"].rolling(7).mean()
    df["ma_30d"] = df["close_rate"].rolling(30).mean()
    return df


def ensure_table(engine):
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS fact_fx_daily (
                pair VARCHAR(16) NOT NULL,
                rate_date DATE NOT NULL,
                open_rate NUMERIC(18,6),
                high_rate NUMERIC(18,6),
                low_rate NUMERIC(18,6),
                close_rate NUMERIC(18,6),
                daily_change_pct NUMERIC(18,8),
                ma_7d NUMERIC(18,6),
                ma_30d NUMERIC(18,6),
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (pair, rate_date)
            )
        """))


def save_fx(engine, pair: str, df: pd.DataFrame) -> int:
    cols = ["open_rate", "high_rate", "low_rate", "close_rate", "daily_change_pct", "ma_7d", "ma_30d"]
    out = df.copy().astype(object).where(df.notna(), None)
    records = [{"pair": pair, "rate_date": r["rate_date"], **{c: r[c] for c in cols}} for r in out.to_dict("records")]
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO fact_fx_daily (pair, rate_date, open_rate, high_rate, low_rate, close_rate,
                                       daily_change_pct, ma_7d, ma_30d)
            VALUES (:pair, :rate_date, :open_rate, :high_rate, :low_rate, :close_rate,
                    :daily_change_pct, :ma_7d, :ma_30d)
            ON CONFLICT (pair, rate_date) DO UPDATE SET
                open_rate = EXCLUDED.open_rate, high_rate = EXCLUDED.high_rate, low_rate = EXCLUDED.low_rate,
                close_rate = EXCLUDED.close_rate, daily_change_pct = EXCLUDED.daily_change_pct,
                ma_7d = EXCLUDED.ma_7d, ma_30d = EXCLUDED.ma_30d, updated_at = CURRENT_TIMESTAMP
        """), records)
    return len(records)


def store_raw_in_mongo(pair: str, payload: dict):
    if not MONGO_URI:
        return
    try:
        from pymongo import MongoClient
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client["financial_market_raw"]["api_json_documents"].insert_one({
            "symbol": pair, "source": "alphavantage_fx_daily",
            "fetched_at_utc": datetime.now(timezone.utc), "raw_document": payload})
        client.close()
    except Exception as exc:
        logger.warning(f"[{pair}] MongoDB optional write skipped/failed: {exc}")


def run_fx_ingestion(pairs=None):
    pairs = pairs or FX_PAIRS
    engine = create_engine(DATABASE_URL)
    ensure_table(engine)
    for i, pair in enumerate(pairs):
        if i > 0:
            time.sleep(15)                      # free plan: max 5 calls per minute
        payload = fetch_fx_daily(pair)
        store_raw_in_mongo(pair, payload)
        df = parse_fx_payload(payload)
        n = save_fx(engine, pair, df)
        last = df.iloc[-1]
        logger.info(f"[{pair}] saved {n} days. Latest {last['rate_date']}: {last['close_rate']:.4f}")
    return True


if __name__ == "__main__":
    run_fx_ingestion()
    print("Done. Check table fact_fx_daily.")