"""Separate DAG (own dag_id) - does NOT touch the other DAGs.
Runs 22:20 UTC Mon-Fri, after the main pipeline and the FX DAG.
"""
from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from src.news import run_news

with DAG(
    dag_id="spike_news_pipeline",
    default_args={"owner": "data_engineering", "retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Detect price spikes and fetch the news around them",
    schedule="20 22 * * 1-5",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["finance", "news", "spikes"],
) as dag:
    PythonOperator(task_id="detect_spikes_and_fetch_news", python_callable=run_news)
