# Financial Market Pipeline - Data Quality Report
**Generated At:** 2026-12-04 22:19:56 UTC

## 1. Pipeline Completeness
- **Raw Staging Records (`raw_market_quotes`):** 312
- **Transformed Records (`fact_daily_market_data`):** 312
- **Duplicate `(asset_id, trade_date)` Keys:** 0 (PASS)

## 2. Asset-Level Validation Summary
| symbol   |   total_rows | earliest_date   | latest_date   |   null_critical_fields |   price_anomalies |
|:---------|-------------:|:----------------|:--------------|-----------------------:|------------------:|
| AAPL     |          104 | 2026-07-10      | 2026-12-04    |                      0 |                 0 |
| GOOGL    |          104 | 2026-07-10      | 2026-12-04    |                      0 |                 0 |
| MSFT     |          104 | 2026-07-10      | 2026-12-04    |                      0 |                 0 |

## 3. Quality Gate Verdict
**STATUS: PASSED - All integrity, completeness, and anomaly checks succeeded.**