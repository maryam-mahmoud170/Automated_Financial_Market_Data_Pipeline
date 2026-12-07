"""Spike Explainer page: why did the stock move? New file - extra page in the dashboard sidebar."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL
from src.mood import load_facts

st.set_page_config(page_title="Spike Explainer", page_icon="🔎", layout="wide")

EMOJI = {"Bullish": "🟢", "Somewhat-Bullish": "🟢", "Neutral": "⚪", "Somewhat-Bearish": "🔴", "Bearish": "🔴"}


@st.cache_data(ttl=120)
def load_all():
    engine = create_engine(DATABASE_URL)
    spikes = pd.read_sql(text("""SELECT symbol, spike_date, daily_return, z_score, volume_ratio,
                                        news_fetched_at, article_count FROM spike_events
                                 ORDER BY spike_date DESC"""), engine)
    news = pd.read_sql(text("""SELECT symbol, spike_date, url, title, source, published_at, relevance,
                                      sentiment_score, sentiment_label FROM news_spike_context"""), engine)
    facts = load_facts()
    for c in ["daily_return", "z_score", "volume_ratio"]:
        spikes[c] = pd.to_numeric(spikes[c], errors="coerce")
    for c in ["relevance", "sentiment_score"]:
        news[c] = pd.to_numeric(news[c], errors="coerce")
    spikes["spike_date"] = spikes["spike_date"].astype(str).str[:10]
    news["spike_date"] = news["spike_date"].astype(str).str[:10]
    facts["trade_date"] = pd.to_datetime(facts["trade_date"])
    facts["close_price"] = pd.to_numeric(facts["close_price"], errors="coerce")
    return spikes, news, facts


def mood_word(score):
    if score >= 0.15:
        return "mostly positive"
    if score <= -0.15:
        return "mostly negative"
    return "mixed / neutral"


st.title("🔎 Why did it move? Spikes and the news")
st.caption("A spike is a day when a stock moved much more than its usual daily move. "
           "For each spike we look at the news published around that day.")

if st.sidebar.button("🔄 Refresh"):
    st.cache_data.clear()
    st.rerun()

try:
    spikes, news, facts = load_all()
except Exception as exc:
    st.info("No spike data yet. Run it once with:  `docker compose exec airflow-scheduler python -m src.news`")
    st.caption(f"Details: {exc}")
    st.stop()

if spikes.empty:
    st.info("No spikes found yet (the stocks have been calm). Try again after more days of data.")
    st.stop()

symbols = sorted(spikes["symbol"].unique())
sel_sym = st.sidebar.selectbox("Stock", ["All"] + symbols)
view = spikes if sel_sym == "All" else spikes[spikes["symbol"] == sel_sym]

c1, c2, c3 = st.columns(3)
c1.metric("Spikes found", len(view))
c2.metric("With news", int((view["article_count"].fillna(0) > 0).sum()))
c3.metric("Waiting for news", int(view["news_fetched_at"].isna().sum()))

labels = {f"{r.symbol} - {r.spike_date} ({r.daily_return * 100:+.1f}%)": (r.symbol, r.spike_date)
          for r in view.itertuples()}
choice = st.selectbox("Pick a spike", list(labels.keys()))
sym, day = labels[choice]
row = spikes[(spikes["symbol"] == sym) & (spikes["spike_date"] == day)].iloc[0]
arts = news[(news["symbol"] == sym) & (news["spike_date"] == day)].sort_values("relevance", ascending=False)
has_sentiment = arts["sentiment_score"].notna().any()

# --- price chart with spikes marked ---
f = facts[facts["symbol"] == sym].sort_values("trade_date")
sp = spikes[spikes["symbol"] == sym].copy()
sp["d"] = pd.to_datetime(sp["spike_date"])
sp = sp.merge(f[["trade_date", "close_price"]], left_on="d", right_on="trade_date")
fig = go.Figure()
fig.add_trace(go.Scatter(x=f["trade_date"], y=f["close_price"], name=sym, line=dict(width=2)))
fig.add_trace(go.Scatter(x=sp["d"], y=sp["close_price"], mode="markers", name="Spikes",
                         marker=dict(size=9, color="#f59e0b")))
chosen = sp[sp["spike_date"] == day]
fig.add_trace(go.Scatter(x=chosen["d"], y=chosen["close_price"], mode="markers", name="Selected",
                         marker=dict(size=16, color="#dc2626", symbol="star")))
fig.update_layout(height=340, title=f"{sym} price and spike days", yaxis_title="Close price (USD)")
st.plotly_chart(fig, use_container_width=True)

# --- the story ---
ret = float(row["daily_return"])
vr = row["volume_ratio"]
line = (f"**{sym}** {'rose' if ret >= 0 else 'fell'} **{abs(ret) * 100:.1f}%** on {day}, "
        f"about **{abs(float(row['z_score'])):.1f}×** its usual daily move")
if pd.notna(vr) and float(vr) >= 1.3:
    line += ", on unusually high trading volume"
st.markdown(line + ".")

if pd.isna(row["news_fetched_at"]):
    st.info("News for this day has not been fetched yet (the free plan allows a limited number of requests per day). "
            "It will be fetched on the next run.")
elif arts.empty:
    st.warning("No news articles were found for this day.")
else:
    if has_sentiment:
        avg = arts["sentiment_score"].mean()
        st.markdown(f"News around that day was **{mood_word(avg)}** ({len(arts)} top articles, "
                    f"average sentiment {avg:+.2f}).")
    else:
        st.markdown(f"Top **{len(arts)}** news stories around that day:")
    for a in arts.itertuples():
        title = (a.title or "(no title)").replace("[", "(").replace("]", ")")
        icon = EMOJI.get(a.sentiment_label, "📰") if pd.notna(a.sentiment_label) else "📰"
        extra = f" · {a.sentiment_label}" if pd.notna(a.sentiment_label) else ""
        st.markdown(f"{icon} [{title}]({a.url})  \n<small>{a.source} · {a.published_at}{extra}</small>",
                    unsafe_allow_html=True)

st.caption("News near a spike does not prove it caused the move. News comes from Finnhub.")

with st.expander("All spikes"):
    t = view.copy()
    t["move_%"] = (t["daily_return"] * 100).round(2)
    t["z_score"] = t["z_score"].round(2)
    st.dataframe(t[["symbol", "spike_date", "move_%", "z_score", "volume_ratio", "article_count"]],
                 use_container_width=True, hide_index=True)
