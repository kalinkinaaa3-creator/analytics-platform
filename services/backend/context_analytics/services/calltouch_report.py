import os
import hashlib
import json
import logging
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import ValidationError

from context_analytics.models import CalltouchEvent, CalltouchSync, ContextCampaign
from .calltouch import START, today
from .clickhouse import PERFORMANCE_TABLE
from analytics.clickhouse.client import get_clickhouse_client
from clickhouse_driver.errors import Error as ClickHouseError


def direct_group_names():
    key = "ct:iplast:direct-group-names:v1"
    names = cache.get(key)
    if names is not None:
        return names
    client = get_clickhouse_client()
    try:
        rows = client.execute(f"""SELECT campaign_id, ad_group_id, argMax(ad_group_name, date)
            FROM {PERFORMANCE_TABLE}
            WHERE account = 'iplast' AND ad_group_name != '' GROUP BY campaign_id, ad_group_id""")
    except (ClickHouseError, OSError):
        logging.getLogger(__name__).warning("Calltouch: group names unavailable", exc_info=True)
        return {}
    finally:
        client.disconnect()
    duplicates = Counter((campaign, name) for campaign, _, name in rows)
    names = {(str(campaign), str(group)): (f"{name} ({group})" if duplicates[campaign, name] > 1 else name)
             for campaign, group, name in rows}
    cache.set(key, names, 900)
    return names


def metrics():
    return {"calls": 0, "orders": 0, "revenue": Decimal(0), "shipped": 0, "ship_revenue": Decimal(0)}


def report(params, seo):
    try:
        start = date.fromisoformat(params.get("date_from") or START.isoformat())
        end = date.fromisoformat(params.get("date_to") or today().isoformat())
    except ValueError:
        raise ValidationError("Некорректный период.")
    grain = params.get("grain", "month")
    def selection(field):
        return set(params.getlist(field) if hasattr(params, "getlist") else params.get(field, []))
    selected = selection("sources")
    chosen_campaigns = selection("campaigns")
    chosen_groups = selection("groups")
    raw_sources = selection("raw_sources") if seo else set()
    cities = selection("cities") if seo else set()
    day_types = set() if seo else selection("day_types") & {"workdays", "weekends"}
    if end < start or grain not in (("year", "month") if seo else ("year", "month", "day")):
        raise ValidationError("Некорректный период или детализация.")
    site = os.getenv("CALLTOUCH_IPLAST_SITE_ID", "").strip()
    if site:
        state = CalltouchSync.objects.filter(site=site).first()
    else:
        # Both dashboards belong to Iplast. An unconfigured web container can
        # read its sole published project without the loader's credentials.
        published = list(CalltouchSync.objects.exclude(updated_at=None)[:2])
        if len(published) > 1:
            raise ValidationError("Укажите CALLTOUCH_IPLAST_SITE_ID в контейнере Django.")
        state = published[0] if published else None
        site = state.site if state else ""
    if site and state is None and CalltouchSync.objects.exclude(updated_at=None).exists():
        raise ValidationError("ID проекта в контейнере Django не совпадает с загруженным проектом Calltouch.")
    key = None
    if state and state.updated_at:
        scope = hashlib.sha256(json.dumps([sorted(items) for items in (selected, raw_sources, cities, chosen_campaigns, chosen_groups, day_types)]).encode()).hexdigest()
        key = f"ct:report:v4:{site}:{state.updated_at.isoformat()}:{int(seo)}:{start}:{end}:{grain}:{scope}"
        cached = cache.get(key)
        if cached is not None:
            return cached
    total = metrics()
    buckets = defaultdict(lambda: defaultdict(metrics))
    series = defaultdict(lambda: defaultdict(metrics))
    groups = defaultdict(lambda: defaultdict(metrics))
    campaigns = {} if seo else dict(ContextCampaign.objects.filter(account="iplast").values_list("external_id", "name"))
    events = CalltouchEvent.objects.filter(site=site, medium="organic" if seo else "cpc",
        session_day__range=(start, end), deleted=False)
    if len(day_types) == 1:
        weekdays = range(1, 6) if "workdays" in day_types else (6, 7)
        events = events.filter(session_day__iso_week_day__in=weekdays)
    options = set()
    campaign_options = set()
    group_options = set()
    raw_source_options = set()
    city_calls = Counter()
    names = None
    for event in events.iterator():
        dims = event.dimensions
        engine = {"yandex": "Яндекс", "google": "Google"}.get(dims["source"].lower(), "Прочие") if seo else dims["source"]
        options.add(engine)
        if selected and engine not in selected:
            continue
        period = event.session_day.isoformat()[:{"year": 4, "month": 7, "day": 10}[grain]]
        targets = [total]
        if seo:
            raw_source_options.add(dims["source"])
            if raw_sources and dims["source"] not in raw_sources:
                continue
            city_calls[dims["city"]] += int(event.journal == "calls")
            if cities and dims["city"] not in cities:
                continue
            source = engine
            targets.extend([buckets["source"][source], buckets["city"][dims["city"]],
                            buckets["landing"][dims["landing"]]])
        else:
            source = "Контекстная реклама"
            campaign = dims["campaign"]
            group = dims["group"]
            if campaign.isdecimal() and group.isdecimal() and engine.lower() in ("yandex", "ya"):
                if names is None:
                    names = direct_group_names()
                group = names.get((campaign, group), group)
            if campaign.isdecimal() and int(campaign) in campaigns:
                campaign = f"{campaigns[int(campaign)]} ({campaign})"
            campaign_options.add(campaign)
            if chosen_campaigns and campaign not in chosen_campaigns:
                continue
            group_options.add(group)
            if chosen_groups and group not in chosen_groups:
                continue
            targets.extend([buckets["device"][dims["device"]], buckets["campaign"][campaign],
                            groups[campaign][group]])
        targets.append(series[period][source])
        for bucket in targets:
            if event.journal == "calls":
                bucket["calls"] += 1
                continue
            bucket["orders"] += 1
            bucket["shipped"] += int(event.shipped)
            if event.completed is not None and event.completed != 0:
                if event.currency not in ("RUB", "RUR"):
                    raise ValidationError("Для выручки в рублях проверьте валюту сделок Calltouch.")
                bucket["revenue"] += event.completed
                if event.shipped:
                    bucket["ship_revenue"] += event.completed

    if series:
        # A day with no calls or deals belongs on the time axis as well.
        cursor = max(START, start)
        stop = min(today(), end)
        while cursor <= stop:
            if grain != "day" or len(day_types) != 1 or cursor.isoweekday() in weekdays:
                series.setdefault(cursor.isoformat()[:{"year": 4, "month": 7, "day": 10}[grain]], {})
            if grain == "year":
                cursor = date(cursor.year + 1, 1, 1)
            elif grain == "month":
                cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
            else:
                cursor += timedelta(days=1)

    def rows(values):
        return [dict(name=name, **value) for name, value in sorted(values.items(),
                key=lambda pair: (-pair[1]["calls"], -pair[1]["orders"], pair[0]))]

    result = {"updated": state.updated_at if state else None, "total": total, "sources": sorted(options),
            "campaigns": sorted(campaign_options), "ad_groups": sorted(group_options),
            "raw_sources": sorted(raw_source_options), "cities": sorted(city_calls, key=lambda city: (-city_calls[city], city)),
            "dimensions": {key: rows(value) for key, value in buckets.items()},
            "groups": {key: rows(value) for key, value in groups.items()},
            "series": [{"period": key, "sources": value} for key, value in sorted(series.items())]}
    if key:
        cache.set(key, result, settings.SEO_REPORT_CACHE_TIMEOUT if seo else settings.CONTEXT_REPORT_CACHE_TIMEOUT)
    return result
