"""Market Mood page for the Streamlit dashboard.
New file: Streamlit shows any script in src/pages/ as an extra page in the sidebar,
so src/dashboard.py does not need to be edited.
"""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.mood import compute_mood, load_facts

st.set_page_config(page_title="Market Mood", page_icon="🌡️", layout="wide")


@st.cache_data(ttl=60)
def load_mood() -> pd.DataFrame:
    df = compute_mood(load_facts())
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    return df


def label_en(score: int) -> str:
    if score <= 30:
        return "Fear 😨"
    if score >= 70:
        return "Greed 🤑"
    return "Neutral 😐"


st.title("🌡️ Market Mood Score")
st.caption("A daily 0-100 score per stock: 0 = extreme fear, 50 = neutral, 100 = extreme greed.")

if st.sidebar.button("🔄 Refresh mood"):
    st.cache_data.clear()
    st.rerun()

try:
    df = load_mood()
except Exception as exc:
    st.error(f"Could not load data from the warehouse: {exc}")
    st.stop()

if df.empty:
    st.warning("No data yet. Run the Airflow pipeline first.")
    st.stop()

latest = df.sort_values("trade_date").groupby("symbol").tail(1).sort_values("symbol")
st.subheader(f"Latest mood - {latest['trade_date'].max():%Y-%m-%d}")

cols = st.columns(len(latest))
for col, (_, r) in zip(cols, latest.iterrows()):
    gauge = go.Figure(go.Indicator(
        mode="gauge+number",
        value=int(r["mood_score"]),
        title={"text": r["symbol"]},
        gauge={
            "axis": {"range": [0, 100]},
            "bar": {"color": "#3b82f6"},
            "steps": [
                {"range": [0, 30], "color": "#fca5a5"},
                {"range": [30, 70], "color": "#cbd5e1"},
                {"range": [70, 100], "color": "#86efac"},
            ],
        },
    ))
    gauge.update_layout(height=260, margin=dict(t=60, b=10, l=25, r=25))
    col.plotly_chart(gauge, use_container_width=True)
    pct = float(r["daily_return"]) * 100 if pd.notna(r["daily_return"]) else 0.0
    col.markdown(f"**{label_en(int(r['mood_score']))}**  \n{pct:+.2f}% today")

st.subheader("Mood over time")
fig = px.line(df.sort_values("trade_date"), x="trade_date", y="mood_score", color="symbol",
              labels={"mood_score": "Mood score", "trade_date": "Date"})
fig.add_hrect(y0=0, y1=30, fillcolor="red", opacity=0.08, line_width=0)
fig.add_hrect(y0=70, y1=100, fillcolor="green", opacity=0.08, line_width=0)
fig.update_yaxes(range=[0, 100])
fig.update_layout(height=420)
st.plotly_chart(fig, use_container_width=True)

st.subheader("Latest values")
table = latest[["symbol", "trade_date", "close_price", "daily_return", "mood_score"]].copy()
table["daily_return_%"] = (table.pop("daily_return").astype(float) * 100).round(2)
table["close_price"] = table["close_price"].astype(float).round(2)
table["trade_date"] = table["trade_date"].dt.date
table["mood"] = table["mood_score"].astype(int).map(label_en)
st.dataframe(table, use_container_width=True, hide_index=True)

with st.expander("How is the score calculated?"):
    st.markdown(
        "Starts at 50, then adds or subtracts:\n"
        "- **Today's move** (up to ±25): a +3% day or more gives the maximum.\n"
        "- **Trend** (±15): +15 if the 7-day average is above the 30-day average, otherwise -15.\n"
        "- **Volatility** (up to -10): higher-than-usual volatility pushes toward fear.\n"
        "- **Volume** (up to ±10): heavy volume strengthens the direction of the day.\n\n"
        "The weights are a simple starting point and can be tuned in `src/mood.py`."
    )
