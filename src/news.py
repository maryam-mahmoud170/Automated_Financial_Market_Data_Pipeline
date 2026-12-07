"""Spike detector + news explainer (news source: Finnhub, free key).
1) Finds days when a stock moved much more than usual (a "spike").
2) For each spike, fetches the company news around that day from Finnhub.
Creates its own tables (spike_events, news_spike_context); touches nothing else.
Needs FINNHUB_API_KEY in .env (free key from finnhub.io).
Run alone:  python -m src.news
"""
import os
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
from sqlalchemy import create_engine, text
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from src.config import DATABASE_URL, get_logger
from src.mood import load_facts

logger = get_logger("news")

SPIKE_Z = float(os.getenv("SPIKE_Z", "2.0"))            # how many "usual moves" counts as a spike
MAX_CALLS = int(os.getenv("NEWS_MAX_CALLS", "40"))      # max API calls per run (Finnhub free: 60 per minute)
TOP_N = 5                                               # articles kept per spike

# Words used to rank articles. Add your own symbols here; unknown symbols fall back to the ticker itself.
KEYWORDS = {
    "AAPL": ["apple", "aapl", "iphone"],
    "MSFT": ["microsoft", "msft"],
    "GOOGL": ["google", "alphabet", "googl"],
}


class ApiRejected(Exception):
    """The news API refused the request (missing/invalid key, no access). Not retried."""


# ---------- 1) detect spikes ----------
def detect_spikes(facts: pd.DataFrame, z_threshold: float = SPIKE_Z) -> pd.DataFrame:
    cols = ["symbol", "spike_date", "daily_return", "z_score", "volume_ratio"]
    rows = []
    for sym, group in facts.groupby("symbol"):
        g = pd.DataFrame(group)
        ret = pd.Series(pd.to_numeric(g["daily_return"], errors="coerce"), dtype="float64")
        vol = pd.Series(pd.to_numeric(g["volume_ratio_7d"], errors="coerce"), dtype="float64")
        values = ret.to_numpy(dtype="float64")
        sd, mean = float(np.nanstd(values, ddof=1)), float(np.nanmean(values))
        if sd != sd or sd == 0:                    # not enough data / no variation
            continue
        for day, r, v in zip(g["trade_date"], ret, vol):
            if r != r:                             # NaN (first day has no return)
                continue
            z = (float(r) - mean) / sd
            if abs(z) >= z_threshold:
                rows.append({"symbol": str(sym), "spike_date": str(day)[:10], "daily_return": float(r),
                             "z_score": z, "volume_ratio": None if v != v else float(v)})
    return pd.DataFrame(rows, columns=cols)


# ---------- 2) news ----------
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=3, max=15),
       retry=retry_if_exception_type(requests.RequestException), reraise=True)
def _get(params: dict):
    key = params.get("token") or ""
    try:
        resp = requests.get("https://finnhub.io/api/v1/company-news", params=params, timeout=30)
    except requests.RequestException as exc:      # the URL in this message contains the key -> remove it
        raise requests.RequestException(str(exc).replace(key, "***") if key else str(exc)) from None
    if resp.status_code in (401, 403):
        raise ApiRejected(f"Finnhub refused the request (HTTP {resp.status_code}): {resp.text[:200]}")
    if resp.status_code >= 400:                  # 429 (too many calls) is retried automatically
        raise requests.HTTPError(f"HTTP {resp.status_code} from finnhub.io")
    return resp.json()


def fetch_news(symbol: str, spike_date: str) -> list:
    key = os.getenv("FINNHUB_API_KEY")
    d = datetime.strptime(spike_date, "%Y-%m-%d")
    params = {"symbol": symbol,
              "from": (d - timedelta(days=1)).strftime("%Y-%m-%d"),   # evening before + the spike day
              "to": d.strftime("%Y-%m-%d"), "token": key}
    logger.info(f"[{symbol}] Fetching news for spike on {spike_date}...")
    data = _get(params)
    if isinstance(data, dict):                   # e.g. {"error": "..."}
        raise ApiRejected(f"[{symbol}] {data.get('error') or str(data)[:200]}")
    return data


def select_articles(feed: list, symbol: str, spike_date: str, top_n: int = TOP_N) -> list:
    kws = KEYWORDS.get(symbol, [symbol.lower()])
    seen, rows = set(), []
    for item in feed:
        url = item.get("url")
        headline = (item.get("headline") or "").strip()
        if not url or not headline:
            continue
        if url in seen or headline.lower() in seen:
            continue
        seen.update([url, headline.lower()])

        summary = (item.get("summary") or "").strip()
        score = 0.0
        if any(k in headline.lower() for k in kws):
            score += 2
        elif any(k in (headline + " " + summary).lower() for k in kws):
            score += 1
        related = [t.strip().upper() for t in (item.get("related") or "").split(",")]
        if symbol in related:
            score += 0.5
        ts = item.get("datetime")
        when = datetime.fromtimestamp(ts, tz=timezone.utc) if isinstance(ts, (int, float)) and ts else None
        if when and when.strftime("%Y-%m-%d") == spike_date:
            score += 1                                   # published on the spike day itself
        if summary:
            score += 0.5
        rows.append({
            "url": url, "title": headline[:300], "source": (item.get("source") or "")[:200],
            "published_at": when.strftime("%Y-%m-%d %H:%M UTC") if when else "",
            "summary": summary[:300], "relevance": round(score, 2),
            "sentiment_score": None, "sentiment_label": None,      # not provided by Finnhub free plan
            "_ts": ts or 0,
        })
    rows.sort(key=lambda r: (r["relevance"], r["_ts"]), reverse=True)
    for r in rows:
        r.pop("_ts")
    return rows[:top_n]


# ---------- storage ----------
def ensure_tables(engine):
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS spike_events (
                symbol VARCHAR(16) NOT NULL, spike_date DATE NOT NULL,
                daily_return NUMERIC(18,8), z_score NUMERIC(10,4), volume_ratio NUMERIC(10,4),
                news_fetched_at TIMESTAMP, article_count INT,
                PRIMARY KEY (symbol, spike_date))"""))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS news_spike_context (
                symbol VARCHAR(16) NOT NULL, spike_date DATE NOT NULL, url TEXT NOT NULL,
                title TEXT, source VARCHAR(200), published_at VARCHAR(40), summary TEXT,
                relevance NUMERIC(10,4), sentiment_score NUMERIC(10,4), sentiment_label VARCHAR(40),
                PRIMARY KEY (symbol, spike_date, url))"""))


def save_spikes(engine, spikes: pd.DataFrame):
    if spikes.empty:
        return
    clean = spikes.astype(object).where(spikes.notna(), None)
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO spike_events (symbol, spike_date, daily_return, z_score, volume_ratio)
            VALUES (:symbol, :spike_date, :daily_return, :z_score, :volume_ratio)
            ON CONFLICT (symbol, spike_date) DO UPDATE SET
                daily_return = EXCLUDED.daily_return, z_score = EXCLUDED.z_score,
                volume_ratio = EXCLUDED.volume_ratio"""), clean.to_dict("records"))


def save_news(engine, symbol: str, spike_date: str, articles: list):
    with engine.begin() as conn:
        if articles:
            conn.execute(text("""
                INSERT INTO news_spike_context (symbol, spike_date, url, title, source, published_at, summary,
                                                relevance, sentiment_score, sentiment_label)
                VALUES (:symbol, :spike_date, :url, :title, :source, :published_at, :summary,
                        :relevance, :sentiment_score, :sentiment_label)
                ON CONFLICT (symbol, spike_date, url) DO NOTHING"""),
                [{"symbol": symbol, "spike_date": spike_date, **a} for a in articles])
        conn.execute(text("""UPDATE spike_events SET news_fetched_at = CURRENT_TIMESTAMP, article_count = :n
                             WHERE symbol = :s AND spike_date = :d"""), {"n": len(articles), "s": symbol, "d": spike_date})


# ---------- run ----------
def run_news(max_calls: int | None = None, z_threshold: float | None = None):
    if not os.getenv("FINNHUB_API_KEY"):
        raise ApiRejected("FINNHUB_API_KEY is not set. Get a free key from finnhub.io, add it to .env, "
                          "then run: docker compose up -d --force-recreate")
    max_calls = MAX_CALLS if max_calls is None else max_calls
    engine = create_engine(DATABASE_URL)
    ensure_tables(engine)

    spikes = detect_spikes(load_facts(), SPIKE_Z if z_threshold is None else z_threshold)
    save_spikes(engine, spikes)
    logger.info(f"Spikes detected: {len(spikes)}")

    with engine.connect() as conn:
        done = {(r[0], str(r[1])[:10]) for r in conn.execute(
            text("SELECT symbol, spike_date FROM spike_events WHERE news_fetched_at IS NOT NULL"))}
    todo = [r for r in spikes.to_dict("records") if (r["symbol"], r["spike_date"]) not in done]
    todo.sort(key=lambda r: abs(r["z_score"]), reverse=True)          # biggest spikes first
    todo = todo[:max_calls]
    logger.info(f"Spikes still without news: {len(todo)}")

    fetched, rejected = 0, None
    for i, row in enumerate(todo):
        sym, day = row["symbol"], row["spike_date"]
        if i > 0:
            time.sleep(1.2)                     # stay far below 60 calls per minute
        try:
            feed = fetch_news(sym, day)
        except ApiRejected as exc:
            rejected = str(exc)
            logger.warning(f"API stopped the run: {exc}")
            break
        except Exception as exc:
            logger.error(f"[{sym} {day}] failed: {exc}")
            continue
        articles = select_articles(feed, sym, day)
        save_news(engine, sym, day, articles)
        fetched += 1
        logger.info(f"[{sym} {day}] {len(feed)} articles found, kept {len(articles)}")

    if rejected and fetched == 0:
        raise ApiRejected(rejected)
    return f"spikes={len(spikes)}, news fetched for {fetched} spike(s)"


if __name__ == "__main__":
    print(run_news())