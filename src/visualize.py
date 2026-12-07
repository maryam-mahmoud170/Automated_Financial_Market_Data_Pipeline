import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL, DOCS_DIR, SYMBOLS, get_logger

logger = get_logger("visualize")
engine = create_engine(DATABASE_URL)


def plot_asset_timeseries(symbol: str = SYMBOLS[0]):
    query = text("""
        SELECT f.trade_date, f.close_price, f.ma_7d, f.ma_30d, f.volume, f.volume_ma_7d
        FROM fact_daily_market_data f
        JOIN dim_assets a ON f.asset_id = a.asset_id
        WHERE a.symbol = :symbol
        ORDER BY f.trade_date ASC;
    """)
    df = pd.read_sql(query, engine, params={"symbol": symbol})
    if df.empty:
        logger.warning(f"No data to plot for {symbol}.")
        return

    df["trade_date"] = pd.to_datetime(df["trade_date"])

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(12, 8), sharex=True, gridspec_kw={"height_ratios": [2.5, 1]}
    )

    ax1.plot(df["trade_date"], df["close_price"], label="Close Price", color="#1f77b4", linewidth=2)
    ax1.plot(df["trade_date"], df["ma_7d"], label="7-Day MA", color="#ff7f0e", linestyle="--", linewidth=1.5)
    ax1.plot(df["trade_date"], df["ma_30d"], label="30-Day MA", color="#2ca02c", linestyle="-.", linewidth=1.5)
    ax1.set_title(f"{symbol} - Daily Close Price, Moving Averages & Volume", fontsize=14, fontweight="bold")
    ax1.set_ylabel("Price (USD)")
    ax1.legend(loc="upper left")
    ax1.grid(alpha=0.3)

    ax2.bar(df["trade_date"], df["volume"] / 1e6, label="Volume (Millions)", color="#9ecae1", alpha=0.8)
    ax2.plot(df["trade_date"], df["volume_ma_7d"] / 1e6, label="7-Day Vol MA", color="#d62728", linewidth=1.5)
    ax2.set_ylabel("Volume (M)")
    ax2.set_xlabel("Trade Date")
    ax2.legend(loc="upper left")
    ax2.grid(alpha=0.3)

    plt.tight_layout()
    output_path = DOCS_DIR / "market_timeseries.png"
    plt.savefig(output_path, dpi=150)
    plt.close()
    logger.info(f"Saved visualization to {output_path}")


if __name__ == "__main__":
    plot_asset_timeseries()