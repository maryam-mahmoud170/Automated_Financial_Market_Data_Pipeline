"""Separate DAG (own dag_id) - does NOT touch automated_financial_market_pipeline.
Sends the brief EVERY day at 06:00 UTC (about 08:00 in Egypt in winter), with the latest data available.
Weekends/holidays: the brief simply shows the latest completed trading day.
Change the time by editing the schedule below (cron: minute hour day month weekday).
"""
from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from src.daily_brief import send_brief

with DAG(
    dag_id="daily_market_brief",
    default_args={"owner": "data_engineering", "retries": 1, "retry_delay": timedelta(minutes=5)},
    description="Market Mood Score + daily brief (Telegram)",
    schedule="0 6 * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["finance", "mood", "telegram"],
) as dag:
    PythonOperator(task_id="mood_and_brief", python_callable=send_brief)
