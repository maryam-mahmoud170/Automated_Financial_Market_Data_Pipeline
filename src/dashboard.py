import json
import os
import re
import time
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy import create_engine, text

load_dotenv()

st.set_page_config(page_title="Financial Market Pipeline — Live View", page_icon="📈", layout="wide")

IN_DOCKER = os.path.exists("/.dockerenv")
DATABASE_URL = os.getenv("DATABASE_URL") if IN_DOCKER else os.getenv("LOCAL_DATABASE_URL", os.getenv("DATABASE_URL"))
MONGO_URI = os.getenv("MONGO_URI") if IN_DOCKER else os.getenv("LOCAL_MONGO_URI", os.getenv("MONGO_URI"))
AIRFLOW_API = os.getenv("AIRFLOW_API_URL", "http://airflow-webserver:8080/api/v1" if IN_DOCKER else "http://localhost:8080/api/v1")
DAG_ID = "automated_financial_market_pipeline"


@st.cache_resource
def get_pg_engine():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set - check your .env file")
    return create_engine(DATABASE_URL, pool_pre_ping=True)


def check_services_health():
    status = {}
    try:
        with get_pg_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        status["postgres"] = ("ONLINE", "#16a34a")
    except Exception:
        status["postgres"] = ("OFFLINE", "#dc2626")

    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        status["mongodb"] = ("ONLINE", "#16a34a")
    except Exception:
        status["mongodb"] = ("OFFLINE", "#dc2626")

    try:
        r = requests.get(f"{AIRFLOW_API}/health", auth=("airflow", "airflow"), timeout=3)
        status["airflow"] = ("ONLINE", "#16a34a") if r.status_code == 200 else (f"HTTP {r.status_code}", "#ca8a04")
    except Exception:
        status["airflow"] = ("OFFLINE", "#dc2626")

    return status


def get_airflow_runs():
    try:
        r = requests.get(
            f"{AIRFLOW_API}/dags/{DAG_ID}/dagRuns",
            params={"order_by": "-execution_date", "limit": 8},
            auth=("airflow", "airflow"),
            timeout=4,
        )
        if r.status_code == 200:
            return r.json().get("dag_runs", []), None
        return [], f"HTTP {r.status_code}"
    except Exception as exc:
        return [], str(exc)


def get_airflow_tasks(dag_run_id: str):
    try:
        r = requests.get(
            f"{AIRFLOW_API}/dags/{DAG_ID}/dagRuns/{dag_run_id}/taskInstances",
            auth=("airflow", "airflow"),
            timeout=4,
        )
        if r.status_code == 200:
            return r.json().get("task_instances", [])
    except Exception:
        pass
    return []


def trigger_airflow_dag():
    r = requests.post(
        f"{AIRFLOW_API}/dags/{DAG_ID}/dagRuns",
        json={},
        auth=("airflow", "airflow"),
        timeout=5,
    )
    return r.status_code, r.text


@st.cache_data(ttl=15)
def load_counts():
    counts = {"raw": 0, "assets": 0, "fact": 0, "runs": 0, "mongo": 0}
    try:
        with get_pg_engine().connect() as conn:
            counts["raw"] = conn.execute(text("SELECT COUNT(*) FROM raw_market_quotes")).scalar() or 0
            counts["assets"] = conn.execute(text("SELECT COUNT(*) FROM dim_assets")).scalar() or 0
            counts["fact"] = conn.execute(text("SELECT COUNT(*) FROM fact_daily_market_data")).scalar() or 0
            counts["runs"] = conn.execute(text("SELECT COUNT(*) FROM etl_pipeline_runs")).scalar() or 0
    except Exception:
        pass
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
        counts["mongo"] = client["financial_market_raw"]["api_json_documents"].count_documents({})
    except Exception:
        pass
    return counts


@st.cache_data(ttl=30)
def load_market_data() -> pd.DataFrame:
    query = text("""
        SELECT
            a.symbol, a.asset_type, a.currency,
            f.trade_date, f.open_price, f.high_price, f.low_price, f.close_price,
            f.volume, f.daily_return, f.cumulative_return,
            f.ma_7d, f.ma_30d, f.volatility_7d, f.volume_ma_7d, f.volume_ratio_7d
        FROM fact_daily_market_data f
        JOIN dim_assets a ON f.asset_id = a.asset_id
        ORDER BY a.symbol, f.trade_date
    """)
    df = pd.read_sql(query, get_pg_engine())
    if not df.empty:
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        num_cols = [
            "open_price", "high_price", "low_price", "close_price", "volume",
            "daily_return", "cumulative_return", "ma_7d", "ma_30d",
            "volatility_7d", "volume_ma_7d", "volume_ratio_7d",
        ]
        for col in num_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["daily_return_pct"] = df["daily_return"] * 100 if df["daily_return"].dropna().abs().median() < 0.2 else df["daily_return"]
        df["cumulative_return_pct"] = df["cumulative_return"] * 100 if df["cumulative_return"].dropna().abs().median() < 1.0 else df["cumulative_return"]
    return df


@st.cache_data(ttl=15)
def load_pipeline_runs() -> pd.DataFrame:
    return pd.read_sql(
        text("SELECT run_id, pipeline_step, symbol, last_extracted_date, rows_processed, status, error_message, started_at, finished_at FROM etl_pipeline_runs ORDER BY run_id DESC LIMIT 50"),
        get_pg_engine(),
    )


@st.cache_data(ttl=30)
def load_raw_quotes() -> pd.DataFrame:
    return pd.read_sql(
        text("SELECT raw_id, symbol, raw_trade_date, raw_payload, ingested_at FROM raw_market_quotes ORDER BY ingested_at DESC LIMIT 20"),
        get_pg_engine(),
    )


@st.cache_data(ttl=30)
def load_mongo_docs():
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2500)
        col = client["financial_market_raw"]["api_json_documents"]
        return col.count_documents({}), list(col.find({}, {"_id": 0}).sort("fetched_at", -1).limit(5)), None
    except Exception as exc:
        return 0, [], str(exc)


def read_dq_status() -> dict:
    """Reads docs/data_quality_report.md (written by the Airflow quality task) for the pipeline diagram."""
    path = Path("docs/data_quality_report.md")
    if not path.exists():
        return {"label": "NO REPORT YET", "color": "#94a3b8", "note": "Run the pipeline once"}
    try:
        content = path.read_text(encoding="utf-8")
        verdict = re.search(r"STATUS:\s*(PASSED|FAILED)", content)
        generated = re.search(r"Generated At:\*\*\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", content)
        dup = re.search(r"Duplicate[^\n]*?Keys:\*\*\s*(\d+)", content)
        issues = int(dup.group(1)) if dup else 0
        for line in content.splitlines():
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 6 and cells[-1].isdigit() and cells[-2].isdigit():
                issues += int(cells[-1]) + int(cells[-2])      # null_critical_fields + price_anomalies
        note = f"Report: {generated.group(1)} UTC" if generated else ""
        if verdict is None:
            return {"label": "UNREADABLE REPORT", "color": "#fbbf24", "note": note}
        if verdict.group(1) == "PASSED":
            return {"label": f"PASSED · {issues} issues", "color": "#4ade80", "note": note}
        return {"label": f"FAILED · {issues} issues", "color": "#f87171", "note": note}
    except Exception as exc:
        return {"label": "REPORT ERROR", "color": "#fbbf24", "note": str(exc)[:40]}


# Sidebar Controls
st.sidebar.title("⚡ Pipeline Controls")
auto_stream = st.sidebar.toggle("🔴 Live Stream (Auto-Refresh 5s)", value=False)
if st.sidebar.button("🔄 Refresh Now"):
    st.cache_data.clear()
    st.rerun()

st.title("📈 Financial Market Data Pipeline — Live Command Center")

tab_stream, tab_price, tab_vol, tab_sql, tab_raw = st.tabs([
    "🔄 Full Pipeline Stream & Tech Stack",
    "📊 Price & Moving Averages",
    "📉 Returns & Volume",
    "🧮 Analytical SQL (CTEs & Windows)",
    "🗄️ Raw Staging, MongoDB & Docs",
])

with tab_stream:
    health = check_services_health()
    counts = load_counts()
    runs, af_err = get_airflow_runs()
    latest_run = runs[0] if runs else None
    is_active = latest_run and latest_run.get("state") in ("running", "queued")

    h1, h2, h3, h4, h5 = st.columns(5)
    h1.metric("PostgreSQL 16", health["postgres"][0], f"{counts['fact']} fact rows")
    h2.metric("MongoDB 7", health["mongodb"][0], f"{counts['mongo']} raw docs")
    h3.metric("Airflow 2.10.5", health["airflow"][0], latest_run["state"].upper() if latest_run else "NO RUNS")
    h4.metric("Raw Staging", f"{counts['raw']} quotes", f"{counts['assets']} tracked assets")
    h5.metric("ETL Audit Runs", f"{counts['runs']} logs", "Pipeline audit trail")

    c_btn, c_info = st.columns([1, 3])
    with c_btn:
        if st.button("▶ Trigger Live Airflow Pipeline Run", type="primary"):
            code, msg = trigger_airflow_dag()
            if code in (200, 201):
                st.success("DAG triggered! Enable 'Live Stream' in the sidebar to watch tasks progress.")
                st.cache_data.clear()
            else:
                st.error(f"Trigger failed ({code}): {msg}")
    with c_info:
        st.caption("Orchestrated by **Apache Airflow** (`automated_financial_market_pipeline`) inside **Docker Compose** across 7 containers.")

    # Visual End-to-End Pipeline Topology with ALL Tools
    pulse_css = """
    @keyframes pulseFlow {
      0% { box-shadow: 0 0 0 0 rgba(59, 130, 246, 0.55); }
      70% { box-shadow: 0 0 0 10px rgba(59, 130, 246, 0); }
      100% { box-shadow: 0 0 0 0 rgba(59, 130, 246, 0); }
    }
    .active-pulse { animation: pulseFlow 1.6s infinite; border-color: #3b82f6 !important; }
    """ if is_active else ""

    dq = read_dq_status()
    flow_html = f"""
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: transparent; color: #e2e8f0; }}
      {pulse_css}
      .pipeline {{ display: flex; align-items: stretch; gap: 10px; overflow-x: auto; padding: 12px 4px; }}
      .node {{
        flex: 1; min-width: 155px; background: #0f172a; border: 1.5px solid #334155;
        border-radius: 10px; padding: 12px; display: flex; flex-direction: column; justify-content: space-between;
      }}
      .badge {{ display: inline-block; font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 999px; margin-bottom: 6px; }}
      .title {{ font-weight: 700; font-size: 13px; color: #f8fafc; margin-bottom: 4px; }}
      .tech {{ font-size: 11px; color: #94a3b8; line-height: 1.4; }}
      .stat {{ margin-top: 8px; font-size: 12px; font-weight: 600; color: #38bdf8; }}
      .arrow {{ display: flex; align-items: center; font-size: 20px; color: #38bdf8; font-weight: bold; }}
    </style>
    <div class="pipeline">
      <div class="node {'active-pulse' if is_active else ''}">
        <div><span class="badge" style="background:#1e3a8a;color:#93c5fd;">1. SOURCE</span>
        <div class="title">Alpha Vantage API</div>
        <div class="tech">REST JSON<br/>TIME_SERIES_DAILY</div></div>
        <div class="stat">3 Symbols (AAPL/MSFT/GOOGL)</div>
      </div>
      <div class="arrow">➜</div>
      <div class="node {'active-pulse' if is_active else ''}">
        <div><span class="badge" style="background:#14532d;color:#86efac;">2. INGESTION</span>
        <div class="title">Python + Tenacity</div>
        <div class="tech">requests, payload checks, exponential backoff, incremental watermark</div></div>
        <div class="stat">src/ingest.py</div>
      </div>
      <div class="arrow">➜</div>
      <div class="node">
        <div><span class="badge" style="background:#713f12;color:#fde047;">3. RAW LANDING</span>
        <div class="title">Postgres + MongoDB</div>
        <div class="tech">PostgreSQL 16 JSONB + MongoDB 7 raw docs</div></div>
        <div class="stat">PG: {counts['raw']} | Mongo: {counts['mongo']}</div>
      </div>
      <div class="arrow">➜</div>
      <div class="node {'active-pulse' if is_active else ''}">
        <div><span class="badge" style="background:#3b0764;color:#d8b4fe;">4. TRANSFORM</span>
        <div class="title">Pandas + SQLAlchemy</div>
        <div class="tech">UTC timestamps, dedup, returns, MA7/30, volatility, volume ratio</div></div>
        <div class="stat">src/transform.py</div>
      </div>
      <div class="arrow">➜</div>
      <div class="node">
        <div><span class="badge" style="background:#064e3b;color:#6ee7b7;">5. WAREHOUSE</span>
        <div class="title">PostgreSQL Star Schema</div>
        <div class="tech">dim_assets, fact_daily_market_data, etl_pipeline_runs</div></div>
        <div class="stat">{counts['fact']} analytical rows</div>
      </div>
      <div class="arrow">➜</div>
      <div class="node">
        <div><span class="badge" style="background:#831843;color:#f9a8d4;">6. QUALITY & SQL</span>
        <div class="title">DQ Gate + Window SQL</div>
        <div class="tech">quality_checks.py + CTEs, LAG, RANK, moving windows</div></div>
        <div class="stat" style="color:{dq['color']};">{dq['label']}</div>
        <div class="tech" style="margin-top:2px;">{dq['note']}</div>
      </div>
      <div class="arrow">➜</div>
      <div class="node">
        <div><span class="badge" style="background:#164e63;color:#67e8f9;">7. ORCHESTRATE & VIZ</span>
        <div class="title">Airflow + Streamlit</div>
        <div class="tech">Airflow 2.10.5 (Docker) + Matplotlib + Plotly + Streamlit</div></div>
        <div class="stat">Ports 8080 & 8501</div>
      </div>
    </div>
    """
    components.html(flow_html, height=195)

    st.subheader("Airflow Live DAG & Task Execution Stream")
    if af_err:
        st.warning(f"Airflow API note: {af_err}")
    elif runs:
        run_df = pd.DataFrame([
            {"dag_run_id": r["dag_run_id"], "state": r["state"], "run_type": r["run_type"], "start_date": r.get("start_date"), "end_date": r.get("end_date")}
            for r in runs
        ])
        st.dataframe(run_df, use_container_width=True, height=210)
        tasks = get_airflow_tasks(runs[0]["dag_run_id"])
        if tasks:
            st.caption(f"Latest Run Task Breakdown (`{runs[0]['dag_run_id']}`):")
            task_df = pd.DataFrame([
                {"task_id": t["task_id"], "state": t["state"], "try": t["try_number"], "duration_s": round(t["duration"] or 0, 2)}
                for t in tasks
            ])
            st.dataframe(task_df, use_container_width=True, height=180)
    else:
        st.info("No Airflow runs returned yet.")

df = load_market_data()
sdf = pd.DataFrame()
selected_symbol = ""

with tab_price:
    if df.empty:
        st.warning("No data in fact_daily_market_data yet.")
    else:
        symbols = sorted(df["symbol"].unique().tolist())
        selected_symbol = st.sidebar.selectbox("Select Asset", symbols)
        chart_style = st.sidebar.radio("Price Chart Type", ["Candlestick + MAs", "Line + MAs"])
        min_dt, max_dt = df["trade_date"].min().date(), df["trade_date"].max().date()
        date_range = st.sidebar.date_input("Date Range", value=(min_dt, max_dt), min_value=min_dt, max_value=max_dt)
        if isinstance(date_range, tuple) and len(date_range) == 2:
            start_dt, end_dt = pd.to_datetime(date_range[0]), pd.to_datetime(date_range[1])
        else:
            start_dt, end_dt = pd.to_datetime(min_dt), pd.to_datetime(max_dt)

        filtered_all = df[(df["trade_date"] >= start_dt) & (df["trade_date"] <= end_dt)]
        sdf = pd.DataFrame(filtered_all[filtered_all["symbol"] == selected_symbol]).sort_values("trade_date")

        if sdf.empty:
            st.warning("No data for this asset in the selected date range - showing its full history instead.")
            sdf = pd.DataFrame(df[df["symbol"] == selected_symbol]).sort_values("trade_date")

        latest = sdf.iloc[-1]
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric(f"{selected_symbol} Close", f"${latest['close_price']:,.2f}", f"{latest['daily_return_pct']:+.2f}%")
        k2.metric("Cumulative Return", f"{latest['cumulative_return_pct']:+.2f}%")
        k3.metric("7D / 30D MA", f"${latest['ma_7d']:,.2f}", f"30D: ${latest['ma_30d']:,.2f}" if pd.notna(latest["ma_30d"]) else "N/A")
        k4.metric("Volume Ratio (7D)", f"{latest['volume_ratio_7d']:.2f}x" if pd.notna(latest["volume_ratio_7d"]) else "N/A")
        k5.metric("Latest Date", latest["trade_date"].strftime("%Y-%m-%d"))

        fig = go.Figure()
        if chart_style == "Candlestick + MAs":
            fig.add_trace(go.Candlestick(
                x=sdf["trade_date"], open=sdf["open_price"], high=sdf["high_price"],
                low=sdf["low_price"], close=sdf["close_price"], name="OHLC",
            ))
        else:
            fig.add_trace(go.Scatter(x=sdf["trade_date"], y=sdf["close_price"], mode="lines", name="Close"))
        fig.add_trace(go.Scatter(x=sdf["trade_date"], y=sdf["ma_7d"], mode="lines", name="7D MA", line=dict(dash="dash")))
        fig.add_trace(go.Scatter(x=sdf["trade_date"], y=sdf["ma_30d"], mode="lines", name="30D MA", line=dict(dash="dot")))
        fig.update_layout(title=f"{selected_symbol} Price & Moving Averages", xaxis_rangeslider_visible=False, height=450)
        st.plotly_chart(fig, use_container_width=True)

        st.plotly_chart(
            px.line(filtered_all, x="trade_date", y="cumulative_return_pct", color="symbol", title="Cross-Asset Cumulative Return (%)"),
            use_container_width=True,
        )

with tab_vol:
    if not df.empty:
        c1, c2 = st.columns(2)
        colors = ["#2ca02c" if v >= 0 else "#d62728" for v in sdf["daily_return_pct"].fillna(0)]
        ret_fig = go.Figure(go.Bar(x=sdf["trade_date"], y=sdf["daily_return_pct"], marker_color=colors, name="Daily Return %"))
        ret_fig.update_layout(title=f"{selected_symbol} Daily Returns (%)", height=380)
        c1.plotly_chart(ret_fig, use_container_width=True)

        vol_fig = go.Figure()
        vol_fig.add_trace(go.Bar(x=sdf["trade_date"], y=sdf["volume"], name="Volume", opacity=0.6))
        vol_fig.add_trace(go.Scatter(x=sdf["trade_date"], y=sdf["volume_ma_7d"], name="7D Avg Volume", line=dict(color="orange")))
        vol_fig.update_layout(title=f"{selected_symbol} Trading Volume vs 7D Average", height=380)
        c2.plotly_chart(vol_fig, use_container_width=True)

        st.plotly_chart(px.line(sdf, x="trade_date", y="volatility_7d", title=f"{selected_symbol} 7-Day Rolling Volatility"), use_container_width=True)

with tab_sql:
    st.subheader("Live Analytical SQL Queries (`sql/analytical_queries.sql`)")
    sql_path = Path("sql/analytical_queries.sql")
    if sql_path.exists():
        raw_sql = sql_path.read_text(encoding="utf-8")
        statements = [s.strip() for s in raw_sql.split(";") if any(ln.strip() and not ln.strip().startswith("--") for ln in s.splitlines())]
        for idx, stmt in enumerate(statements, 1):
            with st.expander(f"Query {idx}", expanded=(idx == 1)):
                st.code(stmt, language="sql")
                try:
                    qdf = pd.read_sql(text(stmt), get_pg_engine())
                    st.dataframe(qdf, use_container_width=True)
                except Exception as exc:
                    st.error(f"Query error: {exc}")
    else:
        st.info("sql/analytical_queries.sql not found in container.")

with tab_raw:
    st.subheader("ETL Execution Audit Log (`etl_pipeline_runs`)")
    st.dataframe(load_pipeline_runs(), use_container_width=True)

    col_pg, col_mg = st.columns(2)
    with col_pg:
        st.subheader("PostgreSQL Raw Staging (`raw_market_quotes`)")
        raw_pg = load_raw_quotes()
        st.dataframe(raw_pg[["raw_id", "symbol", "raw_trade_date", "ingested_at"]], use_container_width=True)
        if not raw_pg.empty:
            with st.expander("Inspect Latest PostgreSQL JSONB Payload"):
                st.json(raw_pg.iloc[0]["raw_payload"])
    with col_mg:
        st.subheader("MongoDB Raw Archive (`api_json_documents`)")
        m_count, m_docs, m_err = load_mongo_docs()
        if m_err:
            st.error(f"MongoDB error: {m_err}")
        else:
            st.info(f"Total documents in MongoDB: **{m_count}**")
            if m_docs:
                with st.expander("Inspect Latest MongoDB Document"):
                    st.code(json.dumps(m_docs[0], default=str, indent=2)[:4000], language="json")

    st.divider()
    dq_path = Path("docs/data_quality_report.md")
    if dq_path.exists():
        st.markdown(dq_path.read_text(encoding="utf-8"))
    d1, d2 = st.columns(2)
    if Path("docs/architecture_diagram.png").exists():
        d1.image("docs/architecture_diagram.png", caption="Architecture Diagram", use_container_width=True)
    if Path("docs/erd.png").exists():
        d2.image("docs/erd.png", caption="Entity Relationship Diagram", use_container_width=True)

# ---------- Pipeline log: collapsed, at the very bottom of the page ----------
LOG_MAX_LINES = 5000
with st.expander("📜 Live Pipeline Log (`logs/pipeline.log`) — click to open", expanded=False):
    log_file = Path("logs/pipeline.log")
    if not log_file.exists():
        st.info("logs/pipeline.log not found yet.")
    else:
        all_lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        choice = st.selectbox("Lines to show", ["Last 25", "Last 100", "Last 500", "Everything"], key="log_lines_choice")
        n = {"Last 25": 25, "Last 100": 100, "Last 500": 500}.get(choice, LOG_MAX_LINES)
        shown = all_lines[-n:]
        st.caption(f"Showing {len(shown):,} of {len(all_lines):,} lines"
                   + (" (the most recent ones - use the download button for the whole file)" if len(shown) < len(all_lines) else ""))
        st.code("\n".join(shown), language="log", wrap_lines=True)
        st.download_button("⬇ Download full log", data="\n".join(all_lines), file_name="pipeline.log", key="log_download")


if auto_stream:
    time.sleep(5)
    st.rerun()