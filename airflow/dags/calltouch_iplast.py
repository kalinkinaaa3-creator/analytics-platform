from datetime import timedelta

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator


with DAG(
    dag_id="calltouch_iplast",
    start_date=pendulum.datetime(2026, 10, 1, tz="Europe/Moscow"),
    schedule="20 7 * * *",
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["analytics", "calltouch"],
) as dag:
    BashOperator(
        task_id="refresh_journals",
        bash_command="docker exec analytics-django python manage.py sync_calltouch --mode daily",
        retries=2,
        retry_delay=timedelta(minutes=10),
    )


with DAG(
    dag_id="calltouch_iplast_weekly",
    start_date=pendulum.datetime(2026, 10, 1, tz="Europe/Moscow"),
    schedule="20 12 * * 0",
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    tags=["analytics", "calltouch"],
) as weekly:
    BashOperator(
        task_id="reconcile_journals",
        bash_command="docker exec analytics-django python manage.py sync_calltouch --mode weekly",
        retries=2,
        retry_delay=timedelta(minutes=10),
    )
