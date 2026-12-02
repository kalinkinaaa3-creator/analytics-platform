import unittest
from django.test import SimpleTestCase

from context_analytics.services.clickhouse import LIVE_TABLES, _validate_staged_tables
from context_analytics.services.metrika import ContextMetrikaClient
from context_analytics.services.warehouse import _nullable_float, _nullable_int
from seo_analytics.services.client import MetrikaClient


class ContextStagingTests(SimpleTestCase):
    def test_accepts_only_expected_generated_staging_names(self):
        tables = {table: f"{table}__refresh_deadbeef" for table in LIVE_TABLES}

        self.assertEqual(_validate_staged_tables(tables), tables)

    def test_rejects_incomplete_or_unsafe_staging_names(self):
        with self.assertRaises(ValueError):
            _validate_staged_tables({LIVE_TABLES[0]: f"{LIVE_TABLES[0]}__refresh_deadbeef"})

        tables = {table: f"{table}__refresh_deadbeef" for table in LIVE_TABLES}
        tables[LIVE_TABLES[0]] = f"{LIVE_TABLES[0]}__refresh_bad-name"
        with self.assertRaises(ValueError):
            _validate_staged_tables(tables)


class ContextMetrikaClientTests(SimpleTestCase):
    def test_context_and_seo_requests_use_different_cache_namespaces(self):
        self.assertEqual(ContextMetrikaClient.cache_prefix, "context:metrika:v1")
        self.assertEqual(MetrikaClient.cache_prefix, "seo:metrika:v1")


class ContextDirectMetricParsingTests(SimpleTestCase):
    def test_unavailable_metrics_are_not_converted_to_real_zeroes(self):
        self.assertIsNone(_nullable_int({"Bounces": "--"}, "Bounces"))
        self.assertIsNone(_nullable_float({"AvgImpressionPosition": "--"}, "AvgImpressionPosition"))

    def test_numeric_zero_remains_a_real_zero(self):
        self.assertEqual(_nullable_int({"Bounces": "0"}, "Bounces"), 0)
        self.assertEqual(_nullable_float({"AvgClickPosition": "0"}, "AvgClickPosition"), 0.0)


class CriteriaPageTests(unittest.TestCase):
    def test_paged_details_match_full_report(self):
        from .services.reporting import criteria_page

        rows = [
            dict(campaign_id=i, campaign=f"Campaign {i}", ad_group_id=1,
                 criterion_id=j, impressions=100, clicks=j, cost=j * 3.5, leads=i)
            for i in range(25) for j in (1, 2)
        ]
        report = {"rows": rows, "summary": {"leads": sum(r["leads"] for r in rows)}}
        first = criteria_page(report)
        self.assertEqual(first["loaded_ids"], list(range(5, 25)))
        self.assertEqual(first["summary"], report["summary"])
        self.assertEqual(first["rows"], rows[10:])
        other = criteria_page(report, set(range(5)))
        self.assertEqual(other["rows"] + first["rows"], rows)
        for group in first["campaign_index"]:
            leads = 2 * group["campaign_id"]
            self.assertEqual((group["leads"], group["clicks"], group["cost"]), (leads, 3, 10.5))
            self.assertEqual(group["cr"], leads * 100 / 3)
            self.assertEqual(group["cpl"], 10.5 / leads if leads else None)
