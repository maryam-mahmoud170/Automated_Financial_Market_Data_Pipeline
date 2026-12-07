# Automated Financial Market Data Pipeline

An end-to-end data engineering project: it collects daily stock prices and the USD/EGP exchange rate from public APIs, cleans them, stores them in a PostgreSQL warehouse, checks data quality, finds unusually large price moves ("spikes") and the news around them, scores market mood, and shows everything in dashboards. Apache Airflow schedules the work and Docker runs it all.

> Educational / portfolio project. Nothing here is investment advice.

## What it does

| Area | Details |
|---|---|
| **Ingestion** | Alpha Vantage REST API (daily prices) with retries, payload validation and an incremental watermark (`src/ingest.py`) |
| **Raw layer** | Original API responses kept in PostgreSQL (JSONB) and MongoDB |
| **Transform** | Pandas cleaning, UTC dates, de-duplication, returns, 7/30-day moving averages, volatility, volume ratio (`src/transform.py`) |
| **Warehouse** | PostgreSQL star schema: `dim_assets`, `fact_daily_market_data`, plus an audit table `etl_pipeline_runs` |
| **Data quality** | Automatic report: duplicates, missing values, price anomalies (`docs/data_quality_report.md`) |
| **Market mood** | A daily 0-100 score per stock (fear / neutral / greed) from price move, trend, volatility and volume (`src/mood.py`) |
| **USD/EGP** | Daily exchange rate, and US stocks priced in Egyptian pounds (`src/fx.py`) |
| **Spikes and news** | Detects days with an unusually large move and fetches company news around them from Finnhub (`src/news.py`) |
| **Daily brief** | Short English market summary sent by Telegram and/or email, with a separate message per client (`src/daily_brief.py`) |
| **Dashboards** | Streamlit (live command center + 3 analysis pages) and Grafana (2 dashboards) |
| **Orchestration** | Apache Airflow DAGs, everything in Docker Compose |

## Architecture

![Architecture Diagram](docs/architecture_diagram.png)

![Entity Relationship Diagram](docs/erd.png)

```
Alpha Vantage / Finnhub  ->  ingest  ->  raw (PostgreSQL + MongoDB)  ->  transform  ->  PostgreSQL warehouse
                                                                                   |-> data-quality report
                                                                                   |-> mood, spikes + news, USD/EGP
                                                                                   |-> Streamlit, Grafana, daily brief
                                              Airflow schedules every step (Docker Compose)
```

## Quick start

**Requirements:** Docker Desktop, and a free [Alpha Vantage](https://www.alphavantage.co/support/#api-key) API key. A free [Finnhub](https://finnhub.io) key is needed for the news feature.

```bash
# 1. get the code
git clone https://github.com/<your-username>/financial-market-pipeline.git
cd financial-market-pipeline

# 2. create your settings file and fill in your own keys and passwords
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env

# 3. build and start everything
docker compose up -d --build
```

Open:

| Service | URL | Login |
|---|---|---|
| Airflow | http://localhost:8080 | `airflow` / `airflow` (change it) |
| Streamlit dashboard | http://localhost:8501 | - |

Then in Airflow switch on the DAGs and press **Trigger DAG** on `automated_financial_market_pipeline` for the first load.

### Optional: Grafana

```bash
docker compose -f docker-compose.yml -f docker-compose.grafana.yml up -d grafana
```

Open http://localhost:3000 (user `admin`, password = `GRAFANA_ADMIN_PASSWORD` from your `.env`). The data source and two dashboards (**Market Overview**, **Pipeline Health**) are provisioned automatically from `grafana/`.

## Airflow DAGs

| DAG | Schedule (UTC) | Purpose |
|---|---|---|
| `automated_financial_market_pipeline` | 22:00, Mon-Fri | ingest, transform, data-quality report, chart |
| `egypt_fx_pipeline` | 22:10, Mon-Fri | USD/EGP daily rates |
| `spike_news_pipeline` | 22:20, Mon-Fri | detect spikes and fetch their news |
| `daily_market_brief` | 06:00, every day | mood scores and the Telegram / email brief |

## Configuration (`.env`)

Copy `.env.example` to `.env`. **Never commit `.env`.**

| Variable | Needed for |
|---|---|
| `ALPHA_VANTAGE_API_KEY`, `TRACKED_SYMBOLS` | prices (the `demo` key only works for IBM) |
| `FX_PAIRS` (optional) | exchange pairs, default `USD/EGP` |
| `FINNHUB_API_KEY` | news around spikes |
| `POSTGRES_*`, `DATABASE_URL`, `MONGO_URI` | databases (keep the passwords consistent) |
| `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram brief (optional) |
| `SMTP_*` | email brief (optional, Gmail needs an App Password) |
| `GRAFANA_ADMIN_PASSWORD` | Grafana login |

### Daily brief clients

Copy `src/clients.example.json` to `src/clients.json` and list your clients. Each client has their own stocks and receives their own message. `src/clients.json` holds personal data and is git-ignored. To find a Telegram `chat_id`, ask the client to press **Start** on your bot and run `python -m src.telegram_clients`.

## Project structure

```
dags/                Airflow DAGs
src/                 ingestion, transform, quality checks, mood, fx, news, daily brief, Streamlit app
src/pages/           Streamlit pages: Market Mood, USD/EGP, Spike Explainer
sql/                 schema and analytical SQL (CTEs, window functions)
docs/                architecture, ERD, quality report, charts
grafana/             Grafana provisioning and dashboards
docker-compose.yml   core services
docker-compose.grafana.yml   optional Grafana
```

## Known limitations

- **Free API limits.** Alpha Vantage allows about 25 requests per day on the free plan, so avoid many manual runs in one day.
- **Weekends and holidays.** US markets are closed, so the newest data stays at the last trading day.
- **Incremental loading** adds new days only; a day that was already loaded is not updated. A manual run during US market hours can therefore store a partial price for that day.
- **News and sentiment.** News around a spike does not prove it caused the move. The free Finnhub plan has no sentiment scores.
- **Local setup.** Passwords in this repository are demo defaults. Do not expose these services to the internet as they are.

## Security notes

- Secrets live only in `.env` (git-ignored). Use `.env.example` as a template.
- Change the default Airflow login and all database passwords before using this anywhere other than your own computer.
