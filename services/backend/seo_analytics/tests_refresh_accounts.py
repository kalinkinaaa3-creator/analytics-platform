"""Exercise the real refresh commands with external transports replaced."""
import importlib
import fnmatch
import sys
from contextlib import ExitStack
from datetime import date
from types import ModuleType
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import TestCase

from context_analytics.models import ContextBackfillCheckpoint
from seo_analytics.models import SeoBackfillCheckpoint


def command_module(app):
    realtime = ModuleType("dashboards.realtime")
    realtime.notify_dashboard_updated = Mock()
    leadgen = ModuleType("lead_generation.clickhouse")
    leadgen.rebuild_mart_safely = Mock()
    with patch.dict(sys.modules, {"dashboards.realtime": realtime, "lead_generation.clickhouse": leadgen}):
        return importlib.import_module(f"{app}.management.commands.refresh_{app}")


class RefreshAccountCommandTests(TestCase):
    def test_direct_market_initial_history_starts_in_september(self):
        module = command_module("context_analytics")
        with ExitStack() as stack:
            stack.enter_context(patch.object(cache, "delete_pattern", create=True))
            stack.enter_context(patch.object(module.timezone, "localdate", return_value=date(2026, 11, 24)))
            for name in ("start_run", "heartbeat", "finish", "sync_goal_catalog", "ensure_tables", "rebuild_mart_safely", "publish_staged_tables"):
                stack.enter_context(patch.object(module, name))
            client = stack.enter_context(patch.object(module, "DirectClient"))
            stack.enter_context(patch.object(module, "context_warehouse_max_date", return_value=None))
            stack.enter_context(patch.object(module, "create_staged_tables", return_value=(Mock(), {"table": "shadow"})))
            stack.enter_context(patch.object(module, "staged_tables_exist", return_value=True))
            refresh = stack.enter_context(patch.object(module, "refresh_warehouse", return_value={}))
            module.Command().handle(account="market", trigger="system", user_id=0, days=14)
            self.assertEqual(client.call_args.kwargs, {"account": "market"})
            self.assertEqual([call.args[1:3] for call in refresh.call_args_list], [
                (date(2026, 9, 1), date(2026, 9, 30)),
                (date(2026, 10, 1), date(2026, 10, 31)),
                (date(2026, 11, 1), date(2026, 11, 23)),
            ])
            self.assertFalse(ContextBackfillCheckpoint.objects.exists())

    def test_failed_direct_refresh_keeps_market_checkpoint(self):
        module = command_module("context_analytics")
        with ExitStack() as stack:
            stack.enter_context(patch.object(cache, "delete_pattern", create=True))
            stack.enter_context(patch.object(module.timezone, "localdate", return_value=date(2026, 11, 24)))
            for name in ("start_run", "heartbeat", "finish", "sync_goal_catalog", "ensure_tables", "DirectClient"):
                stack.enter_context(patch.object(module, name))
            publish = stack.enter_context(patch.object(module, "publish_staged_tables"))
            stack.enter_context(patch.object(module, "context_warehouse_max_date", return_value=None))
            stack.enter_context(patch.object(module, "create_staged_tables", return_value=(Mock(), {"table": "shadow"})))
            stack.enter_context(patch.object(module, "staged_tables_exist", return_value=True))
            stack.enter_context(patch.object(module, "refresh_warehouse", side_effect=RuntimeError("API unavailable")))
            with self.assertRaisesRegex(RuntimeError, "API unavailable"):
                module.Command().handle(account="market", trigger="system", user_id=0, days=14)
            checkpoint = ContextBackfillCheckpoint.objects.get(key="initial:market")
            self.assertEqual(checkpoint.date_from, date(2026, 9, 1))
            self.assertIn("API unavailable", checkpoint.error)
            publish.assert_not_called()

    def test_seo_market_initial_history_starts_in_september(self):
        module = command_module("seo_analytics")
        stale_key = "seo:report:v8:conversions:opened-during-refresh"
        with ExitStack() as stack:
            stack.enter_context(patch.object(cache, "delete_pattern", create=True,
                side_effect=lambda pattern: cache.delete(stale_key) if fnmatch.fnmatchcase(stale_key, pattern) else None))
            stack.enter_context(patch.object(module.timezone, "localdate", return_value=date(2026, 11, 24)))
            for name in ("start_run", "heartbeat_run", "finish_run", "sync_goal_catalog", "drop_legacy_report_mart", "refresh_filter_options", "publish_seo_staged_tables"):
                stack.enter_context(patch.object(module, name))
            stack.enter_context(patch.object(module, "seo_warehouse_max_month", return_value=None))
            stack.enter_context(patch.object(module, "traffic_audience_needs_backfill", return_value=False))
            stack.enter_context(patch.object(module, "create_seo_staged_tables", return_value={"table": "shadow"}))
            stack.enter_context(patch.object(module, "seo_staged_tables_exist", return_value=True))
            refresh = stack.enter_context(patch.object(module, "refresh_warehouse",
                side_effect=lambda *args, **kwargs: cache.set(stale_key, "old report")))
            with self.settings(SEO_LOG_RETENTION_DAYS=30):
                module.Command().handle(account="market", trigger="system", user_id=0, filters_json="", page="", window="default")
            self.assertEqual(refresh.call_args.args[1:3], (date(2026, 9, 1), date(2026, 11, 23)))
            self.assertEqual(refresh.call_args.args[0].counter_id, "106646302")
            self.assertFalse(SeoBackfillCheckpoint.objects.exists())
            self.assertIsNone(cache.get(stale_key))

    def test_interrupted_publication_is_not_restarted_blindly(self):
        from seo_analytics.services.accounts import refresh_accounts
        SeoBackfillCheckpoint.objects.create(key="warehouse:market", status="publishing",
            date_from=date(2026, 9, 1), date_to=date(2026, 11, 23))
        with self.assertRaisesRegex(ValueError, "публикации"):
            refresh_accounts("all", SeoBackfillCheckpoint, "warehouse", "METRIKA_COUNTER_ID")
        self.assertTrue(SeoBackfillCheckpoint.objects.filter(status="publishing").exists())
