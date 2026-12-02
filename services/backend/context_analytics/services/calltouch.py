"""Read the Iplast journals and publish complete, validated batches."""
import calendar
import os
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from django.core.management.base import CommandError
from django.db import connection, transaction
from django.utils import timezone

from context_analytics.models import CalltouchEvent, CalltouchSync
from .calltouch_client import fetch_page

START = date(2026, 10, 1)
DAY = timedelta(days=1)
UNKNOWN = "Не определено"
EVENT_FIELDS = ("source_day", "session_day", "medium", "dimensions", "planned",
                "completed", "currency", "shipped", "deleted")


def today():
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


def source_date(value):
    if not value:
        return None
    return datetime.strptime(value.split()[0], "%d/%m/%Y").date()


def device(agent):
    agent = (agent or "").lower()
    if "ipad" in agent or "tablet" in agent or ("android" in agent and "mobile" not in agent):
        return "Планшет"
    if any(token in agent for token in ("mobile", "iphone", "windows phone")):
        return "Смартфон"
    if any(token in agent for token in ("windows", "macintosh", "linux", "cros")):
        return "ПК"
    return UNKNOWN


def event(site, journal, row, day):
    call = journal == "calls"
    identity = row.get("callId") if call else row.get("orderId") or row.get("orderNumber")
    if identity in (None, ""):
        raise CommandError("Calltouch returned a record without an identifier.")
    visit = row if call else row.get("visit") or {}
    ad = visit.get("yandexDirect") or visit.get("googleAdWords") or {}
    # Calls are requested one session day at a time with bindTo=session.
    session = day if call else source_date(visit.get("visitDate"))
    created = day if call else source_date(row.get("orderDate"))
    if created is None:
        raise CommandError("Calltouch returned a deal without its creation date.")
    page = urlsplit(visit.get("url") or "")
    landing = urlunsplit((page.scheme, page.netloc, page.path, "", ""))
    def amount(field):
        raw = row.get(field)
        if raw in (None, ""):
            return None
        value = Decimal(str(raw))
        if not value.is_finite():
            raise CommandError("Invalid Calltouch amount.")
        return value

    return CalltouchEvent(
        site=site, journal=journal, external_id=str(identity), source_day=created,
        session_day=session, medium=(visit.get("medium") or "").lower(),
        dimensions={"source": visit.get("source") or UNKNOWN, "landing": landing or UNKNOWN,
                    "city": visit.get("city") or UNKNOWN, "device": device(visit.get("userAgent")),
                    "campaign": str(ad.get("campaignId") or visit.get("utmCampaign") or UNKNOWN),
                    "group": str(ad.get("adGroupId") or UNKNOWN)},
        planned=amount("plannedAmount"), completed=amount("completedAmount"),
        currency=(row.get("currencyCode") or row.get("currency") or "").upper(),
        shipped=row.get("funnel") == "Общая" and row.get("orderStatus") == "Отгрузка",
        deleted=bool(row.get("isDeleted")),
    )


def pages(site, token, journal, start, end, bind):
    url = f"https://api.calltouch.ru/calls-service/RestAPI/{site}/{journal}-diary/{journal}"
    query = {"clientApiId": token, "page": 1, "limit": 500, "attribution": 1,
             "withYandexDirect": "true", "withGoogleAdwords": "true", "bindTo": bind,
             "dateFrom": start.strftime("%d/%m/%Y"), "dateTo": end.strftime("%d/%m/%Y")}
    if journal == "orders":
        query["withAllOrderOrigins"] = "true"
        if start == end:
            query["dateFrom"] = (start - DAY).strftime("%d/%m/%Y")
    seen = set()
    total = None
    while True:
        payload = fetch_page(url, query, journal)
        if total is None:
            total = payload["recordsTotal"]
        rows = payload.get("records")
        if not isinstance(rows, list) or payload["recordsTotal"] != total:
            raise CommandError("Calltouch journal changed during pagination.")
        for row in rows:
            item = event(site, journal, row, start)
            if item.external_id in seen:
                raise CommandError("Duplicate Calltouch ID during pagination.")
            seen.add(item.external_id)
            if journal == "orders" and bind == "createddate" and not start <= item.source_day <= end:
                continue
            if item.source_day >= START:
                yield item
        if len(seen) == total:
            return
        if not rows or len(seen) > total:
            raise CommandError("Incomplete Calltouch journal.")
        query["page"] += 1


def windows(start, end, calls):
    while start <= end:
        last = start if calls else min(end, start.replace(day=calendar.monthrange(start.year, start.month)[1]))
        yield start, last
        start = last + DAY


def sync(mode, start=None, end=None):
    site = os.getenv("CALLTOUCH_IPLAST_SITE_ID", "").strip()
    token = os.getenv("CALLTOUCH_IPLAST_API_TOKEN", "").strip()
    if not site.isdecimal() or not token:
        raise CommandError("Configure CALLTOUCH_IPLAST_SITE_ID and CALLTOUCH_IPLAST_API_TOKEN.")
    last = end or today()
    if not START <= (start or START) <= last <= today():
        raise CommandError("Invalid Calltouch date range.")
    with transaction.atomic():
        # Serialize first load, scheduled refreshes and manual replays per project.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(hashtext(%s))", ["calltouch:" + site])
            if not cursor.fetchone()[0]:
                raise CommandError("A Calltouch refresh is already running.")
        state, _ = CalltouchSync.objects.get_or_create(site=site)
        incremental = state.through is not None and mode == "daily"
        counts = Counter()
        for journal in ("calls", "orders"):
            calls = journal == "calls"
            first = start or START
            if incremental:
                first = max(START, min(last - 14 * DAY, state.through - DAY) if calls
                            else state.through - 2 * DAY)
            elif state.through and mode == "weekly":
                first = max(START, last - (59 if calls else 179) * DAY)
            bind = "session" if calls else "updateddate" if incremental else "createddate"
            for left, right in windows(first, last, calls):
                batch = list(pages(site, token, journal, left, right, bind))
                if bind != "updateddate":
                    # Never infer disappearance from an incomplete current day.
                    existing = CalltouchEvent.objects.filter(site=site, journal=journal, deleted=False,
                        source_day__range=(left, min(right, today() - DAY)))
                    missing = set(existing.values_list("external_id", flat=True)) - {item.external_id for item in batch}
                    if missing:
                        verified = list(pages(site, token, journal, left, right, bind))
                        if not verified:
                            raise CommandError(f"Unexpected empty {journal} journal for {left}–{right}.")
                        batch = verified
                        missing.difference_update(item.external_id for item in batch)
                        counts["removed"] += existing.filter(external_id__in=missing).update(deleted=True)
                counts[journal] += len(batch)
                for offset in range(0, len(batch), 500):
                    part = batch[offset:offset + 500]
                    previous = dict((pk, values) for pk, *values in CalltouchEvent.objects.filter(
                        site=site, journal=journal, external_id__in=[item.external_id for item in part]
                    ).values_list("external_id", *EVENT_FIELDS))
                    changed = []
                    for item in part:
                        stored = previous.get(item.external_id)
                        if stored is not None and stored == [getattr(item, field) for field in EVENT_FIELDS]:
                            continue
                        changed.append(item)
                        counts["created" if stored is None else "updated"] += 1
                        if item.deleted and stored is not None and not stored[-1]:
                            counts["removed"] += 1
                    CalltouchEvent.objects.bulk_create(changed, batch_size=500, update_conflicts=True,
                        unique_fields=["site", "journal", "external_id"], update_fields=EVENT_FIELDS)
        if mode == "daily" or (mode == "weekly" and state.through is None):
            state.through = last
        state.updated_at = timezone.now()
        state.save()
        return counts
