from datetime import datetime, timedelta
from airflow import DAG
from airflow.operators.python import PythonOperator

from src.ingest import run_ingestion
from src.transform import run_transformations
from src.quality_checks import generate_dq_report
from src.visualize import plot_asset_timeseries

default_args = {
    "owner": "data_engineering",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="automated_financial_market_pipeline",
    default_args=default_args,
    description="Incremental financial market ETL: REST API -> Raw/Mongo -> Pandas -> Postgres -> DQ & Viz",
    schedule="0 22 * * 1-5",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["finance", "market-data", "etl"],
) as dag:

    t1_ingest = PythonOperator(
        task_id="ingest_api_data",
        python_callable=run_ingestion,
    )

    t2_transform = PythonOperator(
        task_id="transform_and_load_metrics",
        python_callable=run_transformations,
    )

    t3_dq_report = PythonOperator(
        task_id="generate_data_quality_report",
        python_callable=generate_dq_report,
    )

    t4_visualize = PythonOperator(
        task_id="generate_timeseries_chart",
        python_callable=plot_asset_timeseries,
    )

    t1_ingest >> t2_transform >> [t3_dq_report, t4_visualize]