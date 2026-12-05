from datetime import timedelta
import hashlib
import json
import logging
import subprocess
import tempfile
from urllib.parse import urlsplit

import pendulum
import requests
from airflow import DAG
from airflow.exceptions import AirflowNotFoundException, AirflowSkipException
from airflow.hooks.base import BaseHook
from airflow.models import Variable
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator


def send_price_snapshot():
    try:
        connection = BaseHook.get_connection("b2b_price_api")
    except AirflowNotFoundException:
        raise AirflowSkipException("Подключение b2b_price_api ещё не настроено")
    url = connection.host or ""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("В Host подключения нужен полный HTTPS-адрес API без реквизитов и параметров")
    if not connection.password:
        raise ValueError("В Password подключения нужен токен B2B")
    key = "b2b_price_delivered_" + hashlib.sha256(url.encode()).hexdigest()[:24]
    after = int(Variable.get(key, default_var="0"))
    with tempfile.TemporaryFile() as snapshot:
        subprocess.run(["docker", "exec", "analytics-django", "python", "manage.py",
                        "export_b2b_snapshot", "--after", str(after)], stdout=snapshot, check=True)
        snapshot.seek(0)
        header = snapshot.readline()
        if not header:
            raise AirflowSkipException("Новой готовой публикации нет")
        metadata = json.loads(header)
        offset = snapshot.tell()
        digest = hashlib.sha256()
        for chunk in iter(lambda: snapshot.read(1024 * 1024), b""):
            digest.update(chunk)
        checksum = digest.hexdigest()
        snapshot.seek(offset)
        response = requests.post(url, data=snapshot, timeout=(10, 180), allow_redirects=False,
                                 headers={"Authorization": "Bearer " + connection.password,
                                          "Content-Type": "application/x-ndjson",
                                          "X-Snapshot-Version": str(metadata["version"]),
                                          "X-Row-Count": str(metadata["rows"]),
                                          "X-Snapshot-SHA256": checksum})
        if response.status_code != 200:
            raise RuntimeError(f"B2B не подтвердил публикацию: HTTP {response.status_code}")
        receipt = response.json()
        if (receipt.get("status") not in {"published", "already_published"}
                or receipt.get("version") != metadata["version"]
                or receipt.get("rows") != metadata["rows"] or receipt.get("sha256") != checksum):
            raise ValueError("Подтверждение B2B не соответствует отправленному снимку")
        Variable.set(key, str(metadata["version"]))
        logging.info("B2B: %s, версия %s, строк %s", receipt["status"], metadata["version"], metadata["rows"])


with DAG(
    dag_id="sales_calculator_dispatcher",
    description="Process queued commercial price rebuilds and recover interrupted launches",
    start_date=pendulum.datetime(2026, 9, 30, tz="Europe/Moscow"),
    schedule="* * * * *", catchup=False, max_active_runs=1,
    default_args={"owner": "analytics", "retries": 0},
    tags=["analytics", "sales", "commercial-price"],
) as dag:
    refresh = BashOperator(
        task_id="process_refresh",
        bash_command="docker exec analytics-django python manage.py refresh_sales_calculator",
        execution_timeout=timedelta(hours=2),
    )
    deliver = PythonOperator(
        task_id="send_price_snapshot",
        python_callable=send_price_snapshot,
        execution_timeout=timedelta(minutes=10),
    )
    refresh >> deliver
