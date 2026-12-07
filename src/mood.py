"""Market Mood Score (0-100) per symbol per day.
New file: reads fact_daily_market_data, never modifies it.
Results are saved to a NEW table `market_mood` (handy for Power BI / Streamlit).
"""
import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL, get_logger

logger = get_logger("mood")

NUM_COLS = ["daily_return", "ma_7d", "ma_30d", "volatility_7d", "volume_ratio_7d"]


def compute_mood(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in NUM_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    med_vol = df.groupby("symbol")["volatility_7d"].transform("median")
    vol_rel = (df["volatility_7d"] / med_vol.replace(0, np.nan)).fillna(1.0)

    ret = df["daily_return"].fillna(0.0)
    move = np.clip(ret / 0.03, -1, 1) * 25                                   # today's move
    trend = np.where(df["ma_7d"] > df["ma_30d"], 15, -15)                    # short vs long trend
    fear = -np.clip(vol_rel - 1, 0, 1) * 10                                  # high volatility = fear
    vr = df["volume_ratio_7d"].fillna(1.0)
    volume = np.sign(ret) * np.clip(vr - 1, 0, 1) * 10                       # volume confirms the move

    df["mood_score"] = (50 + move + trend + fear + volume).clip(0, 100).round(0).astype(int)
    df["mood_label"] = np.select(
        [df["mood_score"] <= 30, df["mood_score"] >= 70],
        ["خوف 😨", "طمع 🤑"],
        default="محايد 😐",
    )
    return df


def load_facts() -> pd.DataFrame:
    engine = create_engine(DATABASE_URL)
    q = text("""
        SELECT a.symbol, f.trade_date, f.close_price, f.daily_return, f.ma_7d, f.ma_30d,
               f.volatility_7d, f.volume_ratio_7d
        FROM fact_daily_market_data f
        JOIN dim_assets a USING (asset_id)
        ORDER BY a.symbol, f.trade_date
    """)
    return pd.read_sql(q, engine)


def save_mood(df: pd.DataFrame):
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS market_mood (
                symbol VARCHAR(16) NOT NULL,
                trade_date DATE NOT NULL,
                mood_score INT NOT NULL,
                mood_label VARCHAR(20),
                updated_at TIMESTAMPTZ DEFAULT NOW(),
                PRIMARY KEY (symbol, trade_date)
            )
        """))
        rows = pd.DataFrame(df[["symbol", "trade_date", "mood_score", "mood_label"]]).to_dict("records")
        conn.execute(text("""
            INSERT INTO market_mood (symbol, trade_date, mood_score, mood_label)
            VALUES (:symbol, :trade_date, :mood_score, :mood_label)
            ON CONFLICT (symbol, trade_date) DO UPDATE
            SET mood_score = EXCLUDED.mood_score, mood_label = EXCLUDED.mood_label, updated_at = NOW()
        """), rows)
    logger.info(f"Saved {len(df)} mood rows to market_mood")


def run_mood() -> pd.DataFrame:
    df = compute_mood(load_facts())
    save_mood(df)
    return df


if __name__ == "__main__":
    print(run_mood().groupby("symbol").tail(1)[["symbol", "trade_date", "mood_score", "mood_label"]])