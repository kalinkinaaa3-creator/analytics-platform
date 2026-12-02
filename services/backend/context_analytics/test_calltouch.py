import os
from datetime import date
from unittest.mock import patch

from django.core.management.base import CommandError
from django.core.cache import cache
from rest_framework.exceptions import ValidationError
from django.db import connection
from django.test import TestCase

from context_analytics.models import CalltouchEvent, CalltouchSync
from context_analytics.services import calltouch
from context_analytics.services.calltouch_report import report


class CalltouchTest(TestCase):
    def setUp(self):
        names = patch("context_analytics.services.calltouch_report.direct_group_names", return_value={})
        self.group_names = names.start()
        self.addCleanup(names.stop)
        env = patch.dict(os.environ, CALLTOUCH_IPLAST_SITE_ID="17", CALLTOUCH_IPLAST_API_TOKEN="test")
        env.start()
        self.addCleanup(env.stop)
        if connection.vendor == "sqlite":
            connection.connection.create_function("hashtext", 1, lambda key: 1)
            connection.connection.create_function("pg_try_advisory_xact_lock", 1, lambda key: 1)
        self.visit = {"medium": "organic", "source": "yandex", "visitDate": "21/10/2026 12:00:00",
                      "url": "https://example.test/a?utm_source=ads", "city": "moscow"}
        self.order = {"orderId": 2, "orderDate": "20/11/2026", "visit": self.visit, "currencyCode": "RUB",
                      "completedAmount": "12.34", "plannedAmount": "24.60", "funnel": "Общая",
                      "orderStatus": "Отгрузка"}

    def fetch(self, url, query, journal):
        rows = [self.order] if journal == "orders" else []
        return {"recordsTotal": len(rows), "records": rows}

    def replay(self):
        return calltouch.sync("manual", date(2026, 11, 20), date(2026, 11, 21))

    def test_published_project_visible_without_web_credentials_and_cached_by_revision(self):
        with patch.object(calltouch, "fetch_page", self.fetch):
            self.replay()
            with patch.dict(os.environ, CALLTOUCH_IPLAST_SITE_ID="", CALLTOUCH_IPLAST_API_TOKEN=""):
                self.assertEqual(report({}, True)["total"]["orders"], 1)
                with self.assertNumQueries(1):
                    self.assertEqual(report({}, True)["total"]["orders"], 1)
            self.order["isDeleted"] = True
            self.replay()
            self.assertEqual(report({}, True)["total"]["orders"], 0)
        with patch.dict(os.environ, CALLTOUCH_IPLAST_SITE_ID="18"), self.assertRaises(ValidationError):
            report({}, True)

    def test_refresh_job_is_shared_and_surfaces_failure(self):
        from context_analytics.services import calltouch_refresh
        import tempfile
        cache.clear()
        self.addCleanup(cache.clear)
        with tempfile.TemporaryDirectory() as directory, self.settings(BASE_DIR=directory), patch.object(
            calltouch_refresh.subprocess, "Popen"
        ) as process:
            job = calltouch_refresh.launch()
            self.assertEqual(job["status"], "running")
            self.assertEqual(job, calltouch_refresh.launch())
            process.assert_called_once()
            calltouch_refresh.complete(job["job"], "error")
            self.assertEqual(calltouch_refresh.status()["status"], "failed")

    def test_replay_session_attribution_and_reclassification(self):
        with patch.object(calltouch, "fetch_page", self.fetch):
            self.assertEqual(self.replay()["created"], 1)
            self.assertEqual(self.replay()["updated"], 0)
            self.assertEqual(CalltouchEvent.objects.count(), 1)
            oct_report = report({"date_from": "2026-10-01", "date_to": "2026-10-31"}, True)
            self.assertEqual(str(oct_report["total"]["ship_revenue"]), "12.34")
            self.assertEqual(oct_report["dimensions"]["landing"][0]["name"], "https://example.test/a")
            self.visit.update(medium="cpc", yandexDirect={"campaignId": 10, "adGroupId": 12})
            self.order["orderStatus"] = "Закрыта"
            self.replay()
            self.assertEqual(report({}, True)["total"]["orders"], 0)
            context = report({}, False)
            self.assertEqual(context["groups"]["10"][0]["name"], "12")
            self.assertEqual(context["total"]["shipped"], 0)
            self.order["isDeleted"] = True
            self.replay()
            self.assertEqual(report({}, False)["total"]["orders"], 0)

    def test_unexpected_empty_keeps_last_publication(self):
        with patch.object(calltouch, "fetch_page", self.fetch):
            self.replay()
        published = CalltouchSync.objects.get().updated_at
        with patch.object(calltouch, "fetch_page", return_value={"recordsTotal": 0, "records": []}):
            with self.assertRaises(CommandError):
                self.replay()
        self.assertEqual(CalltouchSync.objects.get().updated_at, published)
        self.assertFalse(CalltouchEvent.objects.get().deleted)

    def test_source_filter_scopes_series_table_cards_and_pie(self):
        google = dict(self.order, orderId=3, visit=dict(self.visit, source="google", city="kazan"))
        with patch.object(calltouch, "fetch_page", side_effect=lambda url, params, journal:
            {"recordsTotal": 2, "records": [google, self.order]} if journal == "orders"
            else {"recordsTotal": 0, "records": []}):
            self.replay()
        self.assertEqual(report({}, True)["total"]["orders"], 2)
        filtered = report({"sources": ["Google"]}, True)
        self.assertEqual(filtered["total"]["orders"], 1)
        self.assertEqual(set(filtered["sources"]), {"Google", "Яндекс"})
        self.assertEqual(filtered["dimensions"]["city"][0]["name"], "kazan")
        self.assertEqual(filtered["dimensions"]["landing"][0]["orders"], 1)
        self.assertEqual(sum(point["sources"].get("Google", {}).get("orders", 0)
                             for point in filtered["series"]), 1)
        scoped = report({"raw_sources": ["google"], "cities": ["kazan"]}, True)
        self.assertEqual(scoped["total"]["orders"], 1)
        self.assertEqual(scoped["cities"], ["kazan"])
        self.assertEqual(set(scoped["raw_sources"]), {"google", "yandex"})
        self.assertEqual(report({"raw_sources": ["google"], "cities": ["moscow"]}, True)["total"]["orders"], 0)

    def test_group_filters_and_table_exports(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from context_analytics.services.calltouch_export import export_table

        self.group_names.return_value = {("42", "8"): "Поддоны", ("42", "9"): "Ящики"}
        orders = [dict(self.order, orderId=i, visit=dict(self.visit, medium="cpc",
                       yandexDirect={"campaignId": 42, "adGroupId": i})) for i in (8, 9)]
        orders.append(self.order)
        with patch.object(calltouch, "fetch_page", side_effect=lambda url, params, journal:
            {"recordsTotal": len(orders), "records": orders} if journal == "orders"
            else {"recordsTotal": 0, "records": []}):
            self.replay()
        result = report({"campaigns": ["42"], "groups": ["Поддоны"]}, False)
        self.assertEqual(result["ad_groups"], ["Поддоны", "Ящики"])
        self.assertEqual(result["total"]["orders"], 1)
        for seo, data in [(False, result), (True, report({}, True))]:
            book = load_workbook(BytesIO(export_table(data, seo).content))
            rows = list(book.active.values)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1][-4:], (1, 12.34, 1, 12.34))
            self.assertEqual(rows[1][:-5], ("https://example.test/a",) if seo else ("42", "Поддоны"))

    def test_context_day_mode_uses_session_date(self):
        orders = [dict(self.order, orderId=i, visit=dict(self.visit, medium="cpc", visitDate=day))
                  for i, day in enumerate(["20/11/2026", "21/11/2026"], 1)]
        with patch.object(calltouch, "fetch_page", side_effect=lambda url, params, journal:
            {"recordsTotal": len(orders), "records": orders} if journal == "orders"
            else {"recordsTotal": 0, "records": []}):
            self.replay()
        params = {"grain": "day", "date_from": "2026-11-20", "date_to": "2026-11-21"}
        self.assertEqual(report(params, False)["total"]["orders"], 2)
        for mode, day in [("workdays", "2026-11-20"), ("weekends", "2026-11-21")]:
            data = report(dict(params, day_types=[mode]), False)
            self.assertEqual(data["total"]["orders"], 1)
            self.assertEqual([point["period"] for point in data["series"]], [day])
            self.assertEqual(data["dimensions"]["campaign"][0]["orders"], 1)

    def test_partial_orders_page_rolls_back_calls_and_cursor(self):
        def partial(url, query, journal):
            if journal == "calls":
                self.assertEqual(query["bindTo"], "session")
                return {"recordsTotal": 1, "records": [
                    {"callId": query["dateFrom"], "medium": "organic", "source": "google"}]}
            if query["page"] == 2:
                raise CommandError("Service unavailable")
            return {"recordsTotal": 2, "records": [self.order]}

        with patch.object(calltouch, "fetch_page", partial):
            with self.assertRaises(CommandError):
                self.replay()
        self.assertFalse(CalltouchEvent.objects.exists())
        self.assertFalse(CalltouchSync.objects.exists())

    def test_missing_order_requires_two_complete_reads(self):
        with patch.object(calltouch, "fetch_page", self.fetch):
            self.replay()
        replacement = dict(self.order, orderId=3)
        requests = []

        def corrected(url, query, journal):
            if journal == "orders":
                requests.append(query["page"])
                return {"recordsTotal": 1, "records": [replacement]}
            return {"recordsTotal": 0, "records": []}

        with patch.object(calltouch, "fetch_page", corrected):
            self.assertEqual(self.replay()["removed"], 1)
        self.assertEqual(requests, [1, 1])
        self.assertTrue(CalltouchEvent.objects.get(external_id="2").deleted)

    def test_weekly_window_and_incremental_cursor(self):
        last = date(2027, 7, 1)
        checkpoint = date(2027, 6, 28)
        CalltouchSync.objects.create(site="17", through=checkpoint)
        with patch.object(calltouch, "today", return_value=last), patch.object(calltouch, "pages", return_value=[]) as load:
            calltouch.sync("weekly")
            call_days = [call.args[3] for call in load.call_args_list if call.args[2] == "calls"]
            self.assertEqual(call_days, [last - offset * calltouch.DAY for offset in range(59, -1, -1)])
            starts = [call.args[3] for call in load.call_args_list if call.args[2] == "orders"]
            self.assertEqual(min(starts), last - 179 * calltouch.DAY)
            self.assertEqual(CalltouchSync.objects.get().through, checkpoint)
            load.reset_mock()
            calltouch.sync("daily")
            call_days = [call.args[3] for call in load.call_args_list if call.args[2] == "calls"]
            self.assertEqual(call_days, [last - offset * calltouch.DAY for offset in range(14, -1, -1)])
            order_requests = [call.args for call in load.call_args_list if call.args[2] == "orders"]
            self.assertEqual(order_requests[0][3], checkpoint - 2 * calltouch.DAY)
            self.assertEqual(order_requests[0][-1], "updateddate")
            self.assertEqual(CalltouchSync.objects.get().through, last)
