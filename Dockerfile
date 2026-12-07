FROM apache/airflow:2.10.5-python3.11

USER airflow
COPY requirements.txt /requirements.txt
RUN grep -vE '^(sqlalchemy|pandas)==' /requirements.txt > /tmp/req_airflow.txt && \
    pip install --no-cache-dir -r /tmp/req_airflow.txt "pandas==2.1.4" "numpy<2.0" "sqlalchemy>=1.4.36,<2.0"
