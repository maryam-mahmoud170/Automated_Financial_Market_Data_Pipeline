import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import pandas as pd
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL, DOCS_DIR, BASE_DIR, get_logger

logger = get_logger("deliverables")


def draw_box(ax, x, y, w, h, title, body, header_color="#1f4e78", body_color="#f4f7fb", title_size=10, body_size=8.5):
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.08,rounding_size=0.12",
                         linewidth=1.4, edgecolor=header_color, facecolor=body_color)
    ax.add_patch(box)
    header_h = 0.48
    header = FancyBboxPatch((x, y + h - header_h), w, header_h, boxstyle="round,pad=0.08,rounding_size=0.12",
                            linewidth=1.4, edgecolor=header_color, facecolor=header_color)
    ax.add_patch(header)
    ax.text(x + w / 2, y + h - header_h / 2, title, color="white", fontsize=title_size,
            fontweight="bold", ha="center", va="center", family="monospace")
    ax.text(x + 0.14, y + h - header_h - 0.18, body, color="#1a1a1a", fontsize=body_size,
            ha="left", va="top", family="monospace", linespacing=1.35)


def generate_erd():
    fig, ax = plt.subplots(figsize=(15, 9), dpi=150)
    ax.set_xlim(0, 15.5)
    ax.set_ylim(0, 9.2)
    ax.axis("off")

    ax.text(7.75, 8.8, "Financial Market Data Warehouse - Entity Relationship Diagram (ERD)",
            fontsize=14, fontweight="bold", ha="center", color="#111111")

    draw_box(
        ax, 0.4, 5.2, 4.1, 2.7, "dim_assets",
        "PK  asset_id        SERIAL\n"
        "UQ  symbol          VARCHAR(16)\n"
        "    asset_type      VARCHAR(30)\n"
        "    currency        VARCHAR(10)\n"
        "    created_at      TIMESTAMPTZ",
        header_color="#1f4e78"
    )

    draw_box(
        ax, 0.4, 1.0, 4.1, 2.9, "raw_market_quotes",
        "PK  raw_id          BIGSERIAL\n"
        "UQ  symbol          VARCHAR(16)\n"
        "UQ  raw_trade_date  VARCHAR(50)\n"
        "    raw_payload     JSONB\n"
        "    ingested_at     TIMESTAMPTZ",
        header_color="#5b4b8a"
    )

    draw_box(
        ax, 5.7, 0.9, 4.9, 7.1, "fact_daily_market_data",
        "PK  record_id         BIGSERIAL\n"
        "FK  asset_id          INT -> dim_assets\n"
        "UQ  trade_date        DATE\n"
        "    open_price        NUMERIC(14,4)\n"
        "    high_price        NUMERIC(14,4)\n"
        "    low_price         NUMERIC(14,4)\n"
        "    close_price       NUMERIC(14,4)\n"
        "    volume            BIGINT\n"
        "    daily_return      NUMERIC(12,6)\n"
        "    cumulative_return NUMERIC(12,6)\n"
        "    ma_7d             NUMERIC(14,4)\n"
        "    ma_30d            NUMERIC(14,4)\n"
        "    volatility_7d     NUMERIC(12,6)\n"
        "    volume_ma_7d      NUMERIC(18,2)\n"
        "    volume_ratio_7d   NUMERIC(10,4)\n"
        "    updated_at        TIMESTAMPTZ",
        header_color="#1b6b4f"
    )

    draw_box(
        ax, 11.4, 2.7, 3.8, 4.2, "etl_pipeline_runs",
        "PK  run_id               SERIAL\n"
        "    pipeline_step        VARCHAR(50)\n"
        "    symbol               VARCHAR(16)\n"
        "    last_extracted_date  DATE\n"
        "    rows_processed       INT\n"
        "    status               VARCHAR(20)\n"
        "    error_message        TEXT\n"
        "    started_at           TIMESTAMPTZ\n"
        "    finished_at          TIMESTAMPTZ",
        header_color="#8a4b2a"
    )

    ax.annotate("", xy=(5.62, 6.7), xytext=(4.58, 6.7),
                arrowprops=dict(arrowstyle="-|>", lw=2, color="#1f4e78"))
    ax.text(5.1, 6.9, "1 : N", fontsize=9, fontweight="bold", ha="center", color="#1f4e78")

    ax.annotate("", xy=(5.62, 2.5), xytext=(4.58, 2.5),
                arrowprops=dict(arrowstyle="-|>", lw=1.8, linestyle="--", color="#5b4b8a"))
    ax.text(5.1, 2.75, "ETL", fontsize=8.5, fontweight="bold", ha="center", color="#5b4b8a")

    ax.annotate("", xy=(11.32, 4.8), xytext=(10.68, 4.8),
                arrowprops=dict(arrowstyle="<->", lw=1.6, linestyle=":", color="#8a4b2a"))
    ax.text(11.0, 5.05, "Audit", fontsize=8.5, fontweight="bold", ha="center", color="#8a4b2a")

    out = DOCS_DIR / "erd.png"
    plt.tight_layout()
    plt.savefig(out, dpi=150)
    plt.close()
    logger.info(f"Generated ERD at {out}")


def generate_architecture_diagram():
    fig, ax = plt.subplots(figsize=(16, 8.2), dpi=150)
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 8.2)
    ax.axis("off")

    ax.text(8.0, 7.85, "Automated Financial Market Data Pipeline - System Architecture",
            fontsize=14, fontweight="bold", ha="center", color="#111111")

    orch = FancyBboxPatch((2.8, 6.4), 10.6, 0.95, boxstyle="round,pad=0.08,rounding_size=0.12",
                          linewidth=1.8, linestyle="--", edgecolor="#017cee", facecolor="#eef6ff")
    ax.add_patch(orch)
    ax.text(8.1, 6.88, "Apache Airflow Orchestration (dags/market_data_dag.py)\nScheduled Daily (22:00 UTC Mon-Fri) | Retries + Task Dependencies",
            fontsize=10, fontweight="bold", ha="center", va="center", color="#01569b")

    boxes = [
        (0.3, 3.3, 2.3, 2.0, "1. External API", "Alpha Vantage\nREST API\n(JSON OHLCV)", "#334155"),
        (3.1, 3.3, 2.7, 2.0, "2. Ingestion", "src/ingest.py\n- Tenacity Retries\n- Payload Validation\n- Watermark Check", "#1f4e78"),
        (6.4, 4.2, 2.7, 1.5, "3a. Raw Postgres", "raw_market_quotes\n(JSONB Staging +\netl_pipeline_runs)", "#5b4b8a"),
        (6.4, 1.3, 2.7, 1.5, "3b. MongoDB (Opt.)", "api_json_documents\n(Original Raw JSON\nDocument Archive)", "#136f3b"),
        (9.7, 3.3, 2.6, 2.0, "4. Transform", "src/transform.py\n- Pandas Cleaning\n- UTC Dates & Dedup\n- Returns, MAs, Vol", "#9a3412"),
        (12.9, 4.1, 2.8, 1.6, "5. Warehouse", "fact_daily_market_data\n& dim_assets\n(Indexed PostgreSQL)", "#1b6b4f"),
        (12.9, 1.1, 2.8, 2.2, "6. Deliverables", "- DQ Report (.md)\n- Analytical SQL\n  (CTEs & Windows)\n- Time-Series Chart", "#7c2d12"),
    ]
    for x, y, w, h, t, b, c in boxes:
        draw_box(ax, x, y, w, h, t, b, header_color=c, title_size=9.5, body_size=8.2)

    arrows = [
        ((2.68, 4.3), (3.02, 4.3)),
        ((5.88, 4.6), (6.32, 4.95)),
        ((5.88, 3.7), (6.32, 2.1)),
        ((9.18, 4.95), (9.62, 4.4)),
        ((12.38, 4.5), (12.82, 4.8)),
        ((14.3, 4.02), (14.3, 3.38)),
    ]
    for start, end in arrows:
        ax.annotate("", xy=end, xytext=start, arrowprops=dict(arrowstyle="-|>", lw=2, color="#334155"))

    for x_pos in [4.45, 11.0, 14.3]:
        ax.annotate("", xy=(x_pos, 5.45 if x_pos != 14.3 else 5.78), xytext=(x_pos, 6.32),
                    arrowprops=dict(arrowstyle="-|>", lw=1.4, linestyle=":", color="#017cee"))

    out = DOCS_DIR / "architecture_diagram.png"
    plt.tight_layout()
    plt.savefig(out, dpi=150)
    plt.close()
    logger.info(f"Generated Architecture Diagram at {out}")


def run_analytical_queries():
    engine = create_engine(DATABASE_URL)
    sql_text = (BASE_DIR / "sql" / "analytical_queries.sql").read_text(encoding="utf-8")
    statements = [s.strip() for s in sql_text.split(";") if s.strip()]

    md_lines = [
        "# Analytical SQL Query Results",
        "Executed directly against PostgreSQL (`market_warehouse`) using CTEs and Window Functions.\n",
    ]
    titles = [
        "1. Unusual Volume Spike Detection (Volume >= 1.30x 30-Day Moving Average)",
        "2. Golden Cross / Death Cross Trend Signals (7-Day vs 30-Day Moving Average)",
        "3. Top 3 Best & Top 3 Worst Trading Days per Asset (RANK Window Function)",
    ]

    for idx, stmt in enumerate(statements):
        df = pd.read_sql(text(stmt), engine)
        title = titles[idx] if idx < len(titles) else f"Query {idx + 1}"
        print(f"\n=== {title} ===")
        print(df.head(10).to_string(index=False) if not df.empty else "(No matching rows)")
        md_lines.append(f"## {title}")
        md_lines.append(df.head(15).to_markdown(index=False) if not df.empty else "_No matching rows for current date range._")
        md_lines.append("")

    out = DOCS_DIR / "analytical_query_results.md"
    out.write_text("\n".join(md_lines), encoding="utf-8")
    logger.info(f"Saved analytical query results to {out}")


if __name__ == "__main__":
    generate_erd()
    generate_architecture_diagram()
    run_analytical_queries()