# Project Documentation

**Automated Financial Market Data Pipeline**
Digital Egypt Pioneers Initiative (DEPI) | Track: Microsoft Data Engineering | Team 4

![Project infographic](docs/DEPI%20Project%20Infograph.png)

**Contents:** [1. Project Planning](#1-project-planning) | [2. Stakeholder Analysis](#2-stakeholder-analysis) | [3. Database Design](#3-database-design) | [4. UI/UX Design](#4-uiux-design)

---

## 1. Project Planning

### 1.1 Overview

| | |
|---|---|
| **Project** | Automated Financial Market Data Pipeline |
| **Summary** | Collects daily stock prices and USD/EGP exchange rates, cleans and stores them in a warehouse, checks data quality, and delivers insights through dashboards and a daily brief. |
| **Team** | Mariam Mahmoud, Muhammed Mahmoud, Muhammed Reda |
| **Repository** | This GitHub repository |

### 1.2 Problem and objectives

**Problem.** Raw market data from APIs is inconsistent. It needs validation, standard timestamps, duplicate removal and calculated metrics before anyone can analyse it. Doing this by hand every day is slow and error-prone.

**Objectives**
1. Collect daily prices for AAPL, MSFT and GOOGL automatically.
2. Keep the raw data, then clean it and calculate returns, moving averages, volatility and volume ratio.
3. Store the results in a PostgreSQL star schema, with an audit log of every run.
4. Check data quality and publish a report after each run.
5. Show the data in dashboards and send a short daily brief.
6. Run everything with one command (Docker Compose), scheduled by Apache Airflow.

### 1.3 Scope

| In scope | Out of scope |
|---|---|
| Daily end-of-day prices for 3 stocks | Real-time or intraday data |
| USD/EGP daily rate | Trading, forecasting or investment advice |
| Market mood score, spike detection with news | Cloud deployment (the project runs locally in Docker) |
| Streamlit and Grafana dashboards | Mobile application |
| Daily brief by Telegram and email | User accounts and roles inside the dashboards |

### 1.4 Phases and tasks

| # | Phase | Main tasks | Deliverable |
|---|---|---|---|
| 1 | Analysis and design | Choose data source, define the architecture and the database schema | Architecture diagram, ERD |
| 2 | Core pipeline | API ingestion with retries and an incremental watermark; raw layer in PostgreSQL and MongoDB; Pandas transform; warehouse load | `ingest.py`, `transform.py`, `schema.sql` |
| 3 | Quality and orchestration | Data-quality checks and report; Airflow DAG; Docker Compose | `quality_checks.py`, DAG, `docker-compose.yml` |
| 4 | Dashboard | Streamlit live command center, analytical SQL (CTEs, window functions) | `dashboard.py`, `analytical_queries.sql` |
| 5 | Enhancements | Market Mood Score, USD/EGP view, spike and news explainer, daily brief, Grafana | `mood.py`, `fx.py`, `news.py`, `daily_brief.py`, Grafana dashboards |
| 6 | Delivery | Documentation, GitHub repository, presentation and demo video | This document, README, slides |

### 1.5 Tools and technologies

| Purpose | Tools |
|---|---|
| Language and data | Python, Pandas, SQLAlchemy |
| Storage | PostgreSQL 16, MongoDB 7 |
| Orchestration | Apache Airflow 2.10 |
| Packaging | Docker, Docker Compose |
| Dashboards | Streamlit, Plotly, Grafana |
| Data sources | Alpha Vantage (prices and USD/EGP), Finnhub (news) |
| Messaging | Telegram Bot API, SMTP email |
| Collaboration | Git and GitHub, VS Code |

### 1.6 Risks and how we handle them

| Risk | Impact | Mitigation |
|---|---|---|
| Free API limits (about 25 requests a day on Alpha Vantage) | Runs can be rejected | Few requests per run, incremental loading, run counts kept in the audit log |
| API errors or missing fields | Bad or missing data | Payload validation, retries with backoff, quality report |
| Weekends and holidays | No new prices | The brief says it shows the latest completed trading day |
| A manual run during market hours stores a partial day | Wrong price for that day | Documented limitation; run after market close |
| Leaked keys or passwords | Security | Secrets only in `.env` (git-ignored); keys and tokens are masked in logs |
| Everything runs on one laptop | Pipeline stops if the laptop is off | Airflow runs the missed schedule when Docker starts again |

### 1.7 Success criteria

- The pipeline runs end to end without manual steps.
- The quality report shows no duplicates, missing critical fields or price anomalies.
- Dashboards show up-to-date data after each run.
- The daily brief reaches its recipients.

---

## 2. Stakeholder Analysis

### 2.1 Stakeholders

| Stakeholder | Who | Interest | Influence | What they need |
|---|---|---|---|---|
| **Project team** | Mariam Mahmoud, Muhammed Mahmoud, Muhammed Reda | Very high | Very high | A working, documented, demonstrable system |
| **DEPI instructors and evaluators** | Track mentors | High | High | Clear documentation, working code, a good demo |
| **Brief recipients (clients)** | People who receive the daily message | High | Medium | A short, clear summary of their own stocks, on time |
| **Data analysts / dashboard users** | Anyone exploring the data | Medium | Medium | Accurate data, simple dashboards, fast answers |
| **Data providers** | Alpha Vantage, Finnhub | Low | High (limits and availability) | Fair use of the free plans |
| **Messaging platforms** | Telegram, email provider | Low | Medium | Correct use of their APIs |

### 2.2 Influence and interest

| | **Low influence** | **High influence** |
|---|---|---|
| **High interest** | Brief recipients, dashboard users (keep informed and useful) | Team, DEPI evaluators (manage closely) |
| **Low interest** | Messaging platforms (monitor) | Data providers (respect their limits) |

### 2.3 Communication

| Stakeholder | How |
|---|---|
| Team | Regular meetings and a shared GitHub repository |
| DEPI evaluators | Documentation, GitHub link, presentation and demo video |
| Brief recipients | The daily Telegram message or email |
| Dashboard users | Streamlit and Grafana dashboards |

---

## 3. Database Design

### 3.1 Approach

- **Raw layer.** The original API responses are kept unchanged (PostgreSQL JSONB and MongoDB), so data can be re-processed if the cleaning logic changes.
- **Star schema.** One dimension table (`dim_assets`) and one fact table (`fact_daily_market_data`), which keeps analytical queries simple and fast.
- **Safe re-runs.** Unique constraints stop duplicates. Each load is an upsert, and an incremental watermark (the last extracted date, stored in `etl_pipeline_runs`) avoids re-loading old days.
- **Audit trail.** Every pipeline step writes its status, row count and errors to `etl_pipeline_runs`.

### 3.2 Entity relationship diagram

```mermaid
erDiagram
    dim_assets ||--o{ fact_daily_market_data : "asset_id"
    dim_assets ||..o{ market_mood : "symbol (logical)"
    dim_assets ||..o{ spike_events : "symbol (logical)"
    spike_events ||--o{ news_spike_context : "symbol + spike_date"

    dim_assets {
        int asset_id PK
        varchar symbol UK
        varchar asset_type
        varchar currency
        timestamptz created_at
    }
    raw_market_quotes {
        bigint raw_id PK
        varchar symbol
        varchar raw_trade_date
        jsonb raw_payload
        timestamptz ingested_at
    }
    fact_daily_market_data {
        bigint record_id PK
        int asset_id FK
        date trade_date
        numeric open_price
        numeric high_price
        numeric low_price
        numeric close_price
        bigint volume
        numeric daily_return
        numeric cumulative_return
        numeric ma_7d
        numeric ma_30d
        numeric volatility_7d
        numeric volume_ma_7d
        numeric volume_ratio_7d
    }
    etl_pipeline_runs {
        int run_id PK
        varchar pipeline_step
        varchar symbol
        date last_extracted_date
        int rows_processed
        varchar status
        text error_message
        timestamptz started_at
        timestamptz finished_at
    }
    market_mood {
        varchar symbol PK
        date trade_date PK
        int mood_score
        varchar mood_label
    }
    fact_fx_daily {
        varchar pair PK
        date rate_date PK
        numeric close_rate
        numeric daily_change_pct
        numeric ma_7d
        numeric ma_30d
    }
    spike_events {
        varchar symbol PK
        date spike_date PK
        numeric daily_return
        numeric z_score
        numeric volume_ratio
        int article_count
    }
    news_spike_context {
        varchar symbol PK
        date spike_date PK
        text url PK
        text title
        varchar source
        numeric relevance
    }
```

Some columns are left out of the diagram to keep it readable (for example `updated_at`, and the open, high and low rates in `fact_fx_daily`).

### 3.3 Tables

| Table | Purpose | Key and constraints |
|---|---|---|
| `dim_assets` | One row per tracked asset | PK `asset_id`; `symbol` unique |
| `raw_market_quotes` | Original API record per symbol and day (JSONB) | Unique (`symbol`, `raw_trade_date`) |
| `fact_daily_market_data` | Clean prices plus calculated metrics | FK to `dim_assets` (cascade delete); unique (`asset_id`, `trade_date`) |
| `etl_pipeline_runs` | Audit log and incremental watermark | `status` is `SUCCESS` or `FAILED` |
| `market_mood` | Daily mood score 0 to 100 per stock | PK (`symbol`, `trade_date`) |
| `fact_fx_daily` | Daily USD/EGP rate and averages | PK (`pair`, `rate_date`) |
| `spike_events` | Days with an unusually large move (about 2 standard deviations or more) | PK (`symbol`, `spike_date`) |
| `news_spike_context` | News articles kept for each spike | PK (`symbol`, `spike_date`, `url`) |

**Indexes:** `fact_daily_market_data (asset_id, trade_date DESC)`, `raw_market_quotes (symbol, ingested_at DESC)`, `etl_pipeline_runs (symbol, status, last_extracted_date DESC)`.

The last four tables are created automatically by the code, and they relate to `dim_assets` by the stock symbol.

### 3.4 Calculated metrics (in `fact_daily_market_data`)

| Column | Meaning |
|---|---|
| `daily_return` | Change of the closing price from the previous day |
| `cumulative_return` | Total change since the first day |
| `ma_7d`, `ma_30d` | 7-day and 30-day moving average of the close |
| `volatility_7d` | 7-day rolling standard deviation of returns |
| `volume_ma_7d`, `volume_ratio_7d` | 7-day average volume, and today's volume divided by it |

### 3.5 MongoDB

Database `financial_market_raw`, collection `api_json_documents`. Each document stores the symbol, the source, the fetch time (UTC) and the complete raw API response, as a second copy of the raw layer.

### 3.6 Analytical SQL

`sql/analytical_queries.sql` contains queries with CTEs and window functions (`LAG`, `RANK`, moving windows). The dashboard runs them and shows the results.

---

## 4. UI/UX Design

### 4.1 Users and goals

| User | Goal | Where |
|---|---|---|
| Analyst or team member | See if the pipeline is healthy and explore prices | Streamlit main page, Grafana Pipeline Health |
| Analyst | Understand why a stock moved | Spike Explainer page |
| Client | Know quickly how their stocks did | Daily brief (Telegram or email) |
| Egyptian user | See US stocks in Egyptian pounds | USD/EGP page |

### 4.2 Design principles

- **Clear first.** One idea per chart, short titles, plain English.
- **Consistent colours.** Green for up and greed, red for down and fear, grey for neutral.
- **Interactive.** Hover to see values, pick a stock from a list, change the date range.
- **Helpful empty states.** If there is no data yet, the page says what to run, instead of showing an error.
- **Honest.** Pages state their limits, for example that news near a spike does not prove it caused the move.

### 4.3 Streamlit dashboard

**Main page (command center)** has a sidebar (live-refresh switch, Refresh button, stock selector, chart type, date range) and five tabs:

| Tab | Content |
|---|---|
| Full Pipeline Stream and Tech Stack | Service status, "Trigger pipeline" button, pipeline diagram with the data-quality verdict, Airflow runs and tasks, collapsed log viewer at the bottom |
| Price and Moving Averages | KPI cards, candlestick or line chart with 7 and 30-day averages, cross-asset cumulative return |
| Returns and Volume | Daily returns (green and red bars), volume vs 7-day average, rolling volatility |
| Analytical SQL | Each query with its result table |
| Raw Staging, MongoDB and Docs | Audit log, raw records, quality report, architecture diagram and ERD |

**Extra pages (sidebar)**

| Page | Content |
|---|---|
| **Market Mood** | One gauge per stock (0 to 100, red / grey / green zones), a label (Fear, Neutral, Greed), and mood over time |
| **USD EGP** | Latest rate and changes, rate chart with averages, a stock in USD vs EGP (both start at 100), correlation table |
| **Spike Explainer** | Price chart with spikes marked, a one-sentence story ("fell 3.7%, about 2.9 times its usual move"), and the news around that day with links |

### 4.4 Grafana dashboards

| Dashboard | Content |
|---|---|
| **Market Overview** | KPI boxes, candlesticks, price and averages, returns, volume, mood gauges and trend, USD/EGP, spikes and news tables. A **Stock** dropdown at the top controls all stock panels. |
| **Pipeline Health** | Latest trading day, time since last successful ingest, failed runs in 7 days, price sanity issues, coverage per stock, rows per table, recent runs with coloured status |

### 4.5 Daily brief (message design)

The message is written like a short email, in English, with one message per client and only that client's stocks:

```
Market brief - Fri, 04 Dec 2026

Hi Sara,

Here is your market brief:

▲ AAPL   +3.1%  Greed (78)  High volume
▼ MSFT   -0.9%  Neutral (56)

Prices are from the latest completed trading day.
For information only - not investment advice.
```

### 4.6 Main user flows

1. **Check the pipeline:** open Streamlit, read service status, open the Airflow run table, open the log if something failed.
2. **Explore a stock:** choose a stock and a date range, compare the candlestick chart with the averages, then check returns and volume.
3. **Understand a move:** open Spike Explainer, pick a spike, read the summary and the linked news.
4. **Receive the brief:** the client gets the message every day, with no login or action needed.
