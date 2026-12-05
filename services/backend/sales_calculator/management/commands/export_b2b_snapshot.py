import json
import sys
from datetime import datetime, timezone

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from sales_calculator.models import SalesCalculatorRefresh
from sales_calculator.refresh import LOCK_ID
from sales_calculator.warehouse import TABLE, get_clickhouse_client


class Command(BaseCommand):
    help = "Вывести заголовок и строки опубликованной витрины для отправки в B2B."

    def add_arguments(self, parser):
        parser.add_argument("--after", type=int, default=0)

    def handle(self, *args, **options):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [LOCK_ID])
            if not cursor.fetchone()[0]:
                return
            state = SalesCalculatorRefresh.objects.filter(pk=1, status="success").first()
            if not state or not state.finished_at:
                return
            delta = state.finished_at - datetime(1970, 1, 1, tzinfo=timezone.utc)
            version = delta // datetime.resolution
            if version <= options["after"]:
                return
            if not state.row_count:
                raise CommandError("Опубликованная витрина пуста")
            output = sys.stdout.buffer
            output.write((json.dumps({"version": version, "rows": state.row_count}) + "\n").encode())
            client = get_clickhouse_client()
            count = 0
            for (payload,) in client.execute_iter(f"SELECT payload FROM {TABLE} ORDER BY region, product_key"):
                output.write(payload.encode("utf-8") + b"\n")
                count += 1
            if count != state.row_count:
                raise CommandError("Количество строк отличается от последней публикации")
