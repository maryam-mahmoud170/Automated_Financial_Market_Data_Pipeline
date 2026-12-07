from datetime import datetime, timezone
import pandas as pd
from sqlalchemy import create_engine, text

from src.config import DATABASE_URL, DOCS_DIR, get_logger

logger = get_logger("quality_checks")
engine = create_engine(DATABASE_URL)


def generate_dq_report():
    logger.info("Running data-quality checks...")

    summary_sql = text("""
        SELECT
            a.symbol,
            COUNT(f.record_id) AS total_rows,
            MIN(f.trade_date) AS earliest_date,
            MAX(f.trade_date) AS latest_date,
            SUM(CASE WHEN f.close_price IS NULL OR f.volume IS NULL THEN 1 ELSE 0 END) AS null_critical_fields,
            SUM(CASE WHEN f.high_price < f.low_price OR f.close_price <= 0 THEN 1 ELSE 0 END) AS price_anomalies
        FROM dim_assets a
        LEFT JOIN fact_daily_market_data f ON a.asset_id = f.asset_id
        GROUP BY a.symbol
        ORDER BY a.symbol;
    """)

    dup_sql = text("""
        SELECT COUNT(*) FROM (
            SELECT asset_id, trade_date
            FROM fact_daily_market_data
            GROUP BY asset_id, trade_date
            HAVING COUNT(*) > 1
        ) d;
    """)

    raw_vs_fact_sql = text("""
        SELECT
            (SELECT COUNT(*) FROM raw_market_quotes) AS raw_count,
            (SELECT COUNT(*) FROM fact_daily_market_data) AS fact_count;
    """)

    summary_df = pd.read_sql(summary_sql, engine)
    with engine.connect() as conn:
        duplicate_count = conn.execute(dup_sql).scalar()
        counts = conn.execute(raw_vs_fact_sql).mappings().one()

    report_path = DOCS_DIR / "data_quality_report.md"
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        "# Financial Market Pipeline - Data Quality Report",
        f"**Generated At:** {generated_at}\n",
        "## 1. Pipeline Completeness",
        f"- **Raw Staging Records (`raw_market_quotes`):** {counts['raw_count']}",
        f"- **Transformed Records (`fact_daily_market_data`):** {counts['fact_count']}",
        f"- **Duplicate `(asset_id, trade_date)` Keys:** {duplicate_count} "
        f"({'PASS' if duplicate_count == 0 else 'FAIL'})\n",
        "## 2. Asset-Level Validation Summary",
        summary_df.to_markdown(index=False) if not summary_df.empty else "_No data available._",
        "\n## 3. Quality Gate Verdict",
    ]

    has_issues = (
        duplicate_count > 0
        or summary_df["null_critical_fields"].sum() > 0
        or summary_df["price_anomalies"].sum() > 0
    )
    lines.append(
        "**STATUS: FAILED - Issues detected above.**"
        if has_issues
        else "**STATUS: PASSED - All integrity, completeness, and anomaly checks succeeded.**"
    )

    report_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Data-quality report saved to {report_path}")


if __name__ == "__main__":
    generate_dq_report()