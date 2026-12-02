from datetime import date
from io import BytesIO
from unittest.mock import Mock, patch

from django.http import QueryDict
from django.test import TestCase, override_settings
from openpyxl import Workbook, load_workbook

from context_analytics.services.client import DirectClient
from context_analytics.services.reporting import normalize_query, _goal_where, _conversion_breakdown
from context_analytics.services.clickhouse import replace_range
from seo_analytics.models import SeoGoal, SeoBrandMask, SeoBackfillCheckpoint
from seo_analytics.services.accounts import refresh_accounts
from seo_analytics.services.client import MetrikaClient
from seo_analytics.services.configuration import load_configuration, build_configuration_workbook
from seo_analytics.services.goals import sync_goal_catalog
from seo_analytics.services.clickhouse import replace_month
from seo_analytics.services.report_goals import report_goals
from seo_analytics.services.warehouse_reporting import _conversions


def workbook(headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Загрузка"
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    book.save(stream)
    stream.seek(0)
    return stream


class AccountConfigurationTests(TestCase):
    def setUp(self):
        self.iplast = SeoGoal.objects.create(account="iplast", external_id=101, name="Формы с сайта", position=10)
        self.market = SeoGoal.objects.create(account="market", external_id=202, name="Формы с сайта", position=10)

    def test_upload_market_preserves_iplast_and_replaces_only_market(self):
        other = SeoGoal.objects.create(account="market", external_id=203, name="Другая")
        result = load_configuration(workbook(
            ["goal_id", "Наименование для отражения", "Кабинет"],
            [[202, "Формы с сайта", "Селектмаркет"]],
        ), "goals")
        self.iplast.refresh_from_db(); other.refresh_from_db()
        self.assertTrue(self.iplast.is_active)
        self.assertFalse(other.is_active)
        self.assertEqual(result["accounts"], ["market"])

    @patch("seo_analytics.services.configuration.has_goal_history", return_value=False)
    def test_goal_from_other_counter_is_rejected_atomically(self, history):
        with self.assertRaises(ValueError):
            load_configuration(workbook(
                ["goal_id", "Наименование для отражения", "Кабинет"],
                [[202, "Новое имя", "Маркет"], [101, "SQL Calltouch", "Маркет"]],
            ), "goals")
        self.market.refresh_from_db()
        self.assertEqual(self.market.name, "Формы с сайта")

    @patch("seo_analytics.services.configuration.has_goal_history", return_value=True)
    def test_historical_custom_goal_remains_selected_after_catalog_refresh(self, history):
        load_configuration(workbook(["goal_id", "Наименование для отражения", "Кабинет"],
                                    [[563080633, "Ecommerce: покупка", "Маркет"]]), "goals")
        history.assert_called_once_with("market", 563080633)
        sync_goal_catalog(Mock(account="market", goals=Mock(return_value=[{"id": 333, "name": "Новая"}])))
        for context in (True, False):
            goals = report_goals({"account": "market"}, context=context)
            self.assertEqual([(g.external_id, g.name) for g in goals], [(563080633, "Ecommerce: покупка")])

    def test_duplicate_display_name_within_account_is_rejected(self):
        SeoGoal.objects.create(account="market", external_id=203, name="Другая")
        with self.assertRaisesRegex(ValueError, "наименование"):
            load_configuration(workbook(
                ["goal_id", "Наименование для отражения", "Кабинет"],
                [[202, "Формы с сайта", "Маркет"], [203, "Формы с сайта", "Маркет"]],
            ), "goals")

    def test_fractional_goal_id_is_not_truncated(self):
        with self.assertRaises(ValueError):
            load_configuration(workbook(["goal_id", "Наименование для отражения", "Кабинет"],
                                        [[202.5, "Формы с сайта", "Маркет"]]), "goals")

    def test_legacy_file_without_account_is_rejected_without_changes(self):
        with self.assertRaises(ValueError):
            load_configuration(workbook(["goal_id", "Наименование для отражения"], [[202, "Новое"]]), "goals")
        self.assertEqual(SeoGoal.objects.filter(is_active=True).count(), 2)

    def test_same_mask_can_belong_to_both_accounts(self):
        SeoBrandMask.objects.create(account="iplast", mask="пласт")
        SeoBrandMask.objects.create(account="market", mask="старое")
        load_configuration(workbook(["Брендовая маска", "Кабинет"], [["пласт", "Маркет"]]), "brand-masks")
        self.assertEqual(SeoBrandMask.objects.filter(mask="пласт", is_active=True).count(), 2)
        self.assertFalse(SeoBrandMask.objects.get(mask="старое").is_active)

    def test_template_has_account_dropdown_and_owner(self):
        for kind, column in [("goals", 3), ("brand-masks", 2)]:
            with self.subTest(kind=kind):
                book = load_workbook(build_configuration_workbook(kind))
                self.assertEqual(book["Загрузка"].cell(1, column).value, "Кабинет")
                rule = book["Загрузка"].data_validations.dataValidation[0]
                self.assertEqual(rule.formula1, '"Айпласт,Селектмаркет"')
                self.assertTrue(rule.showErrorMessage)

    def test_sync_market_does_not_deactivate_iplast_or_reset_positions(self):
        self.market.position = 80
        self.market.save()
        sync_goal_catalog(Mock(account="market", goals=Mock(return_value=[{"id": 202, "name": "Исходное"}])))
        self.iplast.refresh_from_db(); self.market.refresh_from_db()
        self.assertTrue(self.iplast.is_available)
        self.assertTrue(self.iplast.is_active)
        self.assertEqual(self.market.name, "Формы с сайта")
        self.assertEqual(self.market.position, 80)

    def test_goal_dashboard_selection_and_legacy_upload(self):
        headers = ["goal_id", "Наименование для отражения", "Кабинет", "Где отображать"]
        old = SeoGoal.objects.create(account="iplast", external_id=234432026, name="Все цели (Old)")
        rows = [[old.external_id, old.name, "Айпласт", "both"],
                [101, self.iplast.name, "Айпласт", "context"],
                [202, self.market.name, "Селектмаркет", "seo"]]
        load_configuration(workbook(headers, rows), "goals")
        load_configuration(workbook(headers[:3], [rows[2][:3]]), "goals")
        filters = {"account": "all"}
        self.assertEqual({g.external_id for g in report_goals(filters)}, {old.external_id, 202})
        self.assertEqual({g.external_id for g in report_goals(filters, context=True)}, {old.external_id, 101})
        book = load_workbook(build_configuration_workbook("goals"))
        self.assertEqual(book["Загрузка"]["D1"].value, headers[-1])
        self.assertIn('"seo,context,both"', [v.formula1 for v in book["Загрузка"].data_validations.dataValidation])
        self.assertEqual({row[0]: row[3] for row in list(book.worksheets[1].values)[1:]},
                         {old.external_id: "both", 101: "context", 202: "seo"})
        for value in ("", "other"):
            with self.assertRaises(ValueError):
                load_configuration(workbook(headers, [[101, self.iplast.name, "Айпласт", value]]), "goals")

    def test_selected_goal_filter_uses_account_and_id_pairs(self):
        filters = normalize_query(QueryDict("account=all&goal=" + "Формы с сайта"))
        where, params, goals = _goal_where(filters)
        self.assertIn("(account, goal_id)", where)
        self.assertEqual(set(params["goal_ids"]), {("iplast", 101), ("market", 202)})
        self.assertEqual(len(goals), 2)

    def test_unfinished_market_snapshot_is_resumed_first(self):
        SeoBackfillCheckpoint.objects.create(key="warehouse:market", date_from=date(2026, 9, 1), date_to=date(2026, 11, 23))
        self.assertEqual(refresh_accounts("all", SeoBackfillCheckpoint, "warehouse", "METRIKA_COUNTER_ID"), ["market", "iplast"])
        with self.assertRaises(ValueError):
            refresh_accounts("iplast", SeoBackfillCheckpoint, "warehouse", "METRIKA_COUNTER_ID")
        with self.assertRaisesRegex(ValueError, "Завершите"):
            load_configuration(workbook(["Брендовая маска", "Кабинет"], [["пласт", "Маркет"]]), "brand-masks")

    def test_conversions_separate_accounts_and_keep_old_denominator(self):
        SeoGoal.objects.create(account="iplast", external_id=303, name="Все цели (Old)")
        rows = [
            [{"loaded_at": None}],
            [{"month": date(2026, 9, 1), "account": "iplast", "value": 100},
             {"month": date(2026, 9, 1), "account": "market", "value": 300}],
            [{"month": date(2026, 9, 1), "account": "iplast", "goal_id": 101, "value": 10},
             {"month": date(2026, 9, 1), "account": "market", "goal_id": 202, "value": 30},
             {"month": date(2026, 9, 1), "account": "iplast", "goal_id": 303, "value": 20}],
        ]
        with patch("seo_analytics.services.warehouse_reporting._dicts", side_effect=rows):
            report = _conversions("conversions", {"account": "all", "date_from": "2026-09-01", "date_to": "2026-09-30"})
        cards = {row["name"]: row for row in report["cards"]["goals"]}
        self.assertEqual(cards["Формы с сайта · Айпласт"]["value"], 10)
        self.assertEqual(cards["Формы с сайта · Селектмаркет"]["value"], 30)
        self.assertEqual(cards["Формы с сайта · Селектмаркет"]["conversion"], 10)
        self.assertEqual(cards["Все цели (Old) · Айпласт"]["denominator"], 100)
        self.assertEqual(cards["Все цели (Old) · Айпласт"]["conversion"], 20)
        self.assertNotIn("total", report["cards"])

    def test_campaign_conversion_ratios_use_filtered_counts(self):
        SeoGoal.objects.create(account="market", external_id=999, name="Purchase", position=20)
        filters = normalize_query(QueryDict("account=all"))
        self.assertEqual([g.external_id for g in report_goals({"goals": ["Purchase"]}, context=True)], [999])
        client = Mock()
        client.execute.side_effect = [
            [(1, "Первая", 11, "Группа", 10, 100), (2, "Вторая", 22, "Группа", 90, 900)],
            [(1, 11, "iplast", 101, 2), (2, 22, "market", 202, 3), (1, 11, "market", 999, 4)],
        ]
        configured, goals, rows = _conversion_breakdown(client, filters)
        self.assertEqual(len(configured), 3)
        self.assertEqual({g["name"]: g["leads"] for g in goals}, {
            "Формы с сайта · Айпласт": 2, "Формы с сайта · Селектмаркет": 3, "Purchase · Селектмаркет": 4})
        self.assertEqual([g.external_id for g in report_goals({"goals": ["Формы с сайта · Селектмаркет"]}, context=True)], [202])
        self.assertEqual(rows[0]["cr"], 60)
        self.assertEqual(rows[1]["cpl"], 300)


class AccountTransportTests(TestCase):
    def test_market_reuses_metrika_token_but_changes_counter(self):
        iplast, market = MetrikaClient(), MetrikaClient(account="market")
        self.assertEqual(iplast.token, market.token)
        self.assertEqual(market.counter_id, "106646302")
        self.assertNotEqual(iplast.counter_id, market.counter_id)

    def test_direct_uses_own_token_without_requiring_login(self):
        client = DirectClient(account="market")
        self.assertEqual(client._headers()["Authorization"], "Bearer market-test-token")
        self.assertNotIn("Client-Login", client._headers())

    def test_month_and_range_replacement_are_scoped(self):
        client = Mock()
        with patch("seo_analytics.services.clickhouse.ensure_seo_tables", return_value=client):
            replace_month("table", date(2026, 9, 1), [(1,)], ("value",), account="market")
        self.assertIn("account = %(account)s", client.execute.call_args_list[0].args[0])
        self.assertEqual(client.execute.call_args_list[0].args[1]["account"], "market")
        self.assertEqual(client.execute.call_args_list[1].args[1], [(1, "market")])
        client.reset_mock()
        replace_range(client, "table", date(2026, 9, 1), date(2026, 9, 30), [], (), account="market")
        self.assertIn("account = %(account)s", client.execute.call_args.args[0])
        self.assertEqual(client.execute.call_args.args[1]["account"], "market")
