"""USD/EGP page: the Egyptian angle. New file - appears as an extra page in the dashboard sidebar."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL

PAIR = "USD/EGP"
st.set_page_config(page_title="USD/EGP", page_icon="🇪🇬", layout="wide")


@st.cache_data(ttl=120)
def load_data():
    engine = create_engine(DATABASE_URL)
    fx = pd.read_sql(text("""SELECT rate_date, close_rate, daily_change_pct, ma_7d, ma_30d
                             FROM fact_fx_daily WHERE pair = :p ORDER BY rate_date"""), engine, params={"p": PAIR})
    stocks = pd.read_sql(text("""SELECT a.symbol, f.trade_date, f.close_price, f.daily_return
                                 FROM fact_daily_market_data f JOIN dim_assets a USING (asset_id)
                                 ORDER BY a.symbol, f.trade_date"""), engine)
    for c in ["close_rate", "daily_change_pct", "ma_7d", "ma_30d"]:
        fx[c] = pd.to_numeric(fx[c], errors="coerce")
    for c in ["close_price", "daily_return"]:
        stocks[c] = pd.to_numeric(stocks[c], errors="coerce")
    fx["rate_date"] = pd.to_datetime(fx["rate_date"])
    stocks["trade_date"] = pd.to_datetime(stocks["trade_date"])
    return fx, stocks


st.title("🇪🇬 US stocks through the Egyptian pound")
st.caption("The same US stock looks different in dollars and in Egyptian pounds. "
           "Rates come from Alpha Vantage (market rate, not the parallel market).")

if st.sidebar.button("🔄 Refresh"):
    st.cache_data.clear()
    st.rerun()

try:
    fx, stocks = load_data()
except Exception as exc:
    st.info("No exchange-rate data yet. Run it once with:  "
            "`docker compose exec airflow-scheduler python -m src.fx`")
    st.caption(f"Details: {exc}")
    st.stop()

if fx.empty:
    st.info("No exchange-rate data yet. Run it once with:  "
            "`docker compose exec airflow-scheduler python -m src.fx`")
    st.stop()

# --- KPIs ---
last = fx.iloc[-1]
ref = fx[fx["rate_date"] <= last["rate_date"] - pd.Timedelta(days=30)].tail(1)
ref = ref.iloc[0] if not ref.empty else fx.iloc[0]
chg_30 = (last["close_rate"] / ref["close_rate"] - 1) * 100
c1, c2, c3 = st.columns(3)
c1.metric(f"{PAIR} ({last['rate_date']:%Y-%m-%d})", f"{last['close_rate']:.2f} EGP")
c2.metric("Today", f"{(last['daily_change_pct'] or 0) * 100:+.2f}%")
c3.metric(f"Since {ref['rate_date']:%Y-%m-%d}", f"{chg_30:+.2f}%")

# --- rate chart ---
fig = go.Figure()
fig.add_trace(go.Scatter(x=fx["rate_date"], y=fx["close_rate"], name="Close", line=dict(width=2)))
fig.add_trace(go.Scatter(x=fx["rate_date"], y=fx["ma_7d"], name="7-day avg", line=dict(dash="dot")))
fig.add_trace(go.Scatter(x=fx["rate_date"], y=fx["ma_30d"], name="30-day avg", line=dict(dash="dash")))
fig.update_layout(height=380, yaxis_title="EGP per 1 USD", title=f"{PAIR} daily rate")
st.plotly_chart(fig, use_container_width=True)

# --- stock in USD vs EGP ---
st.subheader("A US stock in dollars vs in pounds")
if stocks.empty:
    st.info("No stock data yet.")
    st.stop()

symbol = st.selectbox("Stock", sorted(stocks["symbol"].unique()))
m = (stocks[stocks["symbol"] == symbol]
     .merge(fx[["rate_date", "close_rate"]], left_on="trade_date", right_on="rate_date")
     .sort_values("trade_date"))
if len(m) < 2:
    st.warning("Not enough overlapping days between the stock and the exchange rate.")
else:
    m["price_egp"] = m["close_price"] * m["close_rate"]
    usd_idx = m["close_price"] / m["close_price"].iloc[0] * 100
    egp_idx = m["price_egp"] / m["price_egp"].iloc[0] * 100
    f2 = go.Figure()
    f2.add_trace(go.Scatter(x=m["trade_date"], y=usd_idx, name="In USD"))
    f2.add_trace(go.Scatter(x=m["trade_date"], y=egp_idx, name="In EGP"))
    f2.update_layout(height=380, yaxis_title="Index (start = 100)",
                     title=f"{symbol}: dollar price vs Egyptian-pound price")
    st.plotly_chart(f2, use_container_width=True)
    usd_ret, egp_ret = usd_idx.iloc[-1] - 100, egp_idx.iloc[-1] - 100
    st.markdown(f"Over this period **{symbol}** moved **{usd_ret:+.1f}%** in dollars "
                f"and **{egp_ret:+.1f}%** in Egyptian pounds "
                f"(latest: {m['price_egp'].iloc[-1]:,.0f} EGP per share).")

# --- correlation ---
st.subheader("Do stocks and the dollar move together?")
j = stocks.merge(fx[["rate_date", "daily_change_pct"]], left_on="trade_date", right_on="rate_date").dropna(
    subset=["daily_return", "daily_change_pct"])
rows = []
for sym, g in j.groupby("symbol"):
    if len(g) >= 20:
        rows.append({"symbol": sym, "days": len(g), "correlation": round(g["daily_return"].corr(g["daily_change_pct"]), 2)})
if rows:
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.caption("Correlation of daily moves, from -1 to +1. Close to 0 means no clear link. "
               "It is based on about 100 days only, and a link does not prove one causes the other.")
else:
    st.caption("Not enough overlapping days to compute correlation yet.")
