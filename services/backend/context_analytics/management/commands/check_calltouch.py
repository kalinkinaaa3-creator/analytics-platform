import os
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

import requests
from django.core.management.base import BaseCommand, CommandError


def fetch_page(url, params, journal):
    try:
        response = requests.get(url, params=params, timeout=30, allow_redirects=False)
    except requests.RequestException:
        raise CommandError(f"{journal}: Calltouch connection failed.") from None
    if response.status_code != 200:
        raise CommandError(f"{journal}: Calltouch HTTP {response.status_code}.")
    try:
        data = response.json(parse_float=Decimal)
        total = data["recordsTotal"]
        if type(total) is not int or total < 0:
            raise ValueError
    except (KeyError, ValueError, TypeError):
        raise CommandError(f"{journal}: unexpected Calltouch response.") from None
    return data


def summarize(stats, journal, row):
    if journal == "orders" and row.get("isDeleted"):
        return
    visit = row if journal == "calls" else row.get("visit") or {}
    medium = visit.get("medium") or "—"
    source = visit.get("source") or "—"
    keys = [("Итого",), (medium,)]
    if medium in ("organic", "cpc"):
        keys.append((medium, source))
    if medium == "cpc":
        ad = visit.get("yandexDirect") or visit.get("googleAdWords") or {}
        campaign = str(ad.get("campaignId") or visit.get("utmCampaign") or "—")
        keys.extend([(medium, source, campaign),
                     (medium, source, campaign, str(ad.get("adGroupId") or "—"))])
    for key in keys:
        counts = stats[key]
        counts[journal] += 1
        if journal == "orders":
            shipped = row.get("funnel") == "Общая" and row.get("orderStatus") == "Отгрузка"
            counts["shipped"] += int(shipped)
            for field in ("plannedAmount", "completedAmount"):
                value = row.get(field)
                if value in (None, ""):
                    continue
                try:
                    amount = Decimal(str(value))
                    if not amount.is_finite():
                        raise InvalidOperation
                except InvalidOperation:
                    raise CommandError(f"Invalid order amount: {field}") from None
                currency = row.get("currencyCode") or row.get("currency") or "?"
                counts[f"{field} {currency}"] += amount
                if shipped:
                    counts[f"Отгрузка {field} {currency}"] += amount


class Command(BaseCommand):
    help = "Check access to the Iplast Calltouch journals and print period totals."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
        parser.add_argument("--to", dest="end", required=True, type=date.fromisoformat)
        parser.add_argument("--breakdown", action="store_true", help="Compare call and order journal metrics by channel.")

    def handle(self, *args, **options):
        site = os.getenv("CALLTOUCH_IPLAST_SITE_ID", "").strip()
        token = os.getenv("CALLTOUCH_IPLAST_API_TOKEN", "").strip()
        if not site.isdecimal() or not token:
            raise CommandError("Set CALLTOUCH_IPLAST_SITE_ID and CALLTOUCH_IPLAST_API_TOKEN.")
        if options["end"] <= options["start"]:
            raise CommandError("Use a period of at least two calendar days.")
        params = {
            "clientApiId": token, "page": 1, "limit": 1,
            "dateFrom": options["start"].strftime("%d/%m/%Y"),
            "dateTo": options["end"].strftime("%d/%m/%Y"),
        }
        stats = defaultdict(Counter)
        for journal in ("calls", "orders"):
            url = f"https://api.calltouch.ru/calls-service/RestAPI/{site}/{journal}-diary/{journal}"
            query = params.copy()
            if not options["breakdown"]:
                self.stdout.write(f"{journal}: {fetch_page(url, query, journal)['recordsTotal']}")
                continue
            query.update(limit=500, withYandexDirect="true", withGoogleAdwords="true")
            if journal == "orders":
                query["withAllOrderOrigins"] = "true"
            seen = set()
            data = fetch_page(url, query, journal)
            total = data["recordsTotal"]
            while True:
                records = data.get("records")
                if not isinstance(records, list) or data["recordsTotal"] != total:
                    raise CommandError(f"{journal}: inconsistent journal response.")
                for row in records:
                    row_id = (row.get("callId") if journal == "calls"
                              else row.get("orderId") or row.get("orderNumber"))
                    if row_id is None or row_id in seen:
                        raise CommandError(f"{journal}: missing or duplicate record ID.")
                    seen.add(row_id)
                    summarize(stats, journal, row)
                if len(seen) == total:
                    break
                if not records or len(seen) > total:
                    raise CommandError(f"{journal}: incomplete or inconsistent pages.")
                query["page"] += 1
                data = fetch_page(url, query, journal)
        if options["breakdown"]:
            stats.setdefault(("Итого",), Counter())
            for key, counts in sorted(stats.items()):
                amounts = [f"{k}={v}" for k, v in sorted(counts.items())
                           if k not in {"calls", "orders", "shipped"}]
                self.stdout.write(" | ".join([" / ".join(key), f"Звонки={counts['calls']}",
                    f"Сделки={counts['orders']}", f"Отгрузка={counts['shipped']}", *amounts]))
