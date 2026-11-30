from datetime import date
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import TestCase
from openpyxl import load_workbook

from seo_analytics.models import SeoGoal
from seo_analytics.services.configuration import configuration_guard
from seo_analytics.services.clickhouse import reclassify_phrase_types
from seo_analytics.services.export import build_report_workbook, _definition
from context_analytics.services.export import build_workbook


class AccountExportTests(TestCase):
    def test_conversion_export_uses_selected_metric_and_one_goal(self):
        report = {"configured_goals": [{"id": "SQL Calltouch", "name": "SQL Calltouch"}],
                  "campaign_groups": [{"date": date(2026, 9, 1), "campaign_name": "Кампания",
                    "ad_group_name": "Группа", "goals": {"SQL Calltouch": 2}, "clicks": 40, "cost": 200}]}
        for metric, expected in [("leads", 2), ("cr", 5), ("cpl", 100)]:
            with self.subTest(metric=metric), patch("context_analytics.services.export.get_export_report", return_value=report):
                stream = build_workbook("conversions", {"account": "market", "goal": "SQL Calltouch", "metric": metric})
                book = load_workbook(stream, data_only=True)
                rows = list(book.active.values)
                self.assertEqual(len(rows[0]), 5)
                self.assertEqual(rows[1][-2:], ("SQL Calltouch", expected))
                self.assertNotIn("Все лиды", rows[0])
                book.close(); stream.close()

    def test_seo_export_includes_account_and_current_goal_name(self):
        SeoGoal.objects.create(account="market", external_id=202, name="Формы с сайта")
        definition = _definition("conversions")
        raw = {column: 0 for column in definition["columns"]}
        raw.update(month=date(2026, 9, 1), goal_id=202, goal_name="Старое имя", goal_reaches=5,
                   visits=100, conversion=5, loaded_at=None)
        client = Mock()
        client.execute_iter.return_value = [tuple(raw[column] for column in definition["columns"]) + ("market",)]
        with patch("seo_analytics.services.export.ensure_seo_tables", return_value=client):
            stream = build_report_workbook("conversions", {"account": "market", "date_from": "2026-09-01", "date_to": "2026-09-30"})
        book = load_workbook(stream, data_only=True)
        rows = list(book.active.values)
        record = dict(zip(rows[0], rows[1]))
        self.assertEqual(record["Кабинет"], "Маркет")
        self.assertEqual(record["Наименование цели"], "Формы с сайта")
        self.assertEqual(record["Конверсия, %"], 5)
        sql, params = client.execute_iter.call_args.args
        self.assertIn("LEFT JOIN", sql)
        self.assertEqual(params["accounts"], ("market",))
        self.assertEqual(params["goal_ids"], (("market", 202),))
        book.close(); stream.close()


class BrandPublicationTests(TestCase):
    def test_publication_failure_preserves_all_remaining_tables(self):
        client = Mock()
        def execute(sql, *args):
            if sql.startswith("RENAME"):
                raise RuntimeError("connection lost during publication")
        client.execute.side_effect = execute
        with patch("seo_analytics.services.clickhouse.ensure_seo_tables", return_value=client), patch("seo_analytics.services.clickhouse.logger"):
            with self.assertRaises(RuntimeError):
                reclassify_phrase_types({"market": ["selectmarket"]})
        self.assertFalse(any(call.args[0].startswith("DROP") for call in client.execute.call_args_list))

    def test_refresh_context_managers_do_not_discard_failed_publications(self):
        from seo_analytics.services.clickhouse import staged_seo_tables
        from context_analytics.services.clickhouse import staged_tables
        for namespace, factory, create, publish, discard, snapshot in [
            ("seo_analytics.services.clickhouse", staged_seo_tables, "create_seo_staged_tables", "publish_seo_staged_tables", "discard_seo_staged_tables", {"live": "shadow"}),
            ("context_analytics.services.clickhouse", staged_tables, "create_staged_tables", "publish_staged_tables", "discard_staged_tables", (Mock(), {"live": "shadow"})),
        ]:
            with self.subTest(namespace=namespace), patch(f"{namespace}.{create}", return_value=snapshot), patch(f"{namespace}.{publish}", side_effect=RuntimeError("publication failed")), patch(f"{namespace}.{discard}") as cleanup:
                with self.assertRaises(RuntimeError):
                    with factory():
                        pass
                cleanup.assert_not_called()

    def test_failure_before_publication_leaves_live_tables_unchanged(self):
        client = Mock()
        def execute(sql, *args):
            if sql.startswith("INSERT") and "seo_conversion_monthly" in sql:
                raise RuntimeError("write failed")
        client.execute.side_effect = execute
        with patch("seo_analytics.services.clickhouse.ensure_seo_tables", return_value=client):
            with self.assertRaises(RuntimeError):
                reclassify_phrase_types({"iplast": ["iplast"], "market": ["selectmarket"]})
        statements = [call.args[0] for call in client.execute.call_args_list]
        self.assertFalse(any(sql.startswith("RENAME") for sql in statements))
        self.assertEqual(sum(sql.startswith("DROP TABLE IF EXISTS") for sql in statements), 2)

    def test_two_tables_and_accounts_are_published_in_one_rename(self):
        client = Mock()
        with patch("seo_analytics.services.clickhouse.ensure_seo_tables", return_value=client):
            reclassify_phrase_types({"iplast": ["iplast"], "market": ["selectmarket"]})
        renames = [call.args[0] for call in client.execute.call_args_list if call.args[0].startswith("RENAME")]
        self.assertEqual(len(renames), 1)
        self.assertIn("seo_phrase_monthly", renames[0])
        self.assertIn("seo_conversion_monthly", renames[0])
        inserts = [call for call in client.execute.call_args_list if call.args[0].startswith("INSERT")]
        self.assertEqual(inserts[0].args[1]["owner_0"], "iplast")
        self.assertEqual(inserts[0].args[1]["owner_1"], "market")

    def test_upload_lock_does_not_remove_an_existing_refresh_lock(self):
        cache.set("context:refresh:lock", "running")
        try:
            with self.assertRaises(ValueError):
                with configuration_guard():
                    self.fail("upload should be blocked")
            self.assertEqual(cache.get("context:refresh:lock"), "running")
            self.assertIsNone(cache.get("seo:refresh:lock"))
        finally:
            cache.delete("context:refresh:lock")
