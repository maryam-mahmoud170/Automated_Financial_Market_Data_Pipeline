"""Separate DAG (own dag_id) - does NOT touch automated_financial_market_pipeline.
Fetches USD/EGP daily at 22:10 UTC Mon-Fri (10 minutes after the main pipeline starts).
"""
from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from src.fx import run_fx_ingestion

with DAG(
    dag_id="egypt_fx_pipeline",
    default_args={"owner": "data_engineering", "retries": 1, "retry_delay": timedelta(minutes=5)},
    description="USD/EGP daily exchange rate -> fact_fx_daily",
    schedule="10 22 * * 1-5",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["finance", "egypt", "fx"],
) as dag:
    PythonOperator(task_id="ingest_fx_rates", python_callable=run_fx_ingestion)
