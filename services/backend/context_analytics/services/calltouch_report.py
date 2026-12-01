import os
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import ValidationError

from context_analytics.models import CalltouchEvent, CalltouchSync, ContextCampaign
from .calltouch import START, today


def metrics():
    return {"calls": 0, "orders": 0, "revenue": Decimal(0), "shipped": 0, "ship_revenue": Decimal(0)}


def report(params, seo):
    try:
        start = date.fromisoformat(params.get("date_from") or START.isoformat())
        end = date.fromisoformat(params.get("date_to") or today().isoformat())
    except ValueError:
        raise ValidationError("Некорректный период.")
    grain = params.get("grain", "month")
    selected = set(params.getlist("sources") if hasattr(params, "getlist") else params.get("sources", []))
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
        scope = hashlib.sha256(json.dumps(sorted(selected)).encode()).hexdigest()
        key = f"ct:report:v2:{site}:{state.updated_at.isoformat()}:{int(seo)}:{start}:{end}:{grain}:{scope}"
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
    options = set()
    for event in events.iterator():
        dims = event.dimensions
        engine = {"yandex": "Яндекс", "google": "Google"}.get(dims["source"].lower(), "Прочие") if seo else dims["source"]
        options.add(engine)
        if selected and engine not in selected:
            continue
        period = event.session_day.isoformat()[:{"year": 4, "month": 7, "day": 10}[grain]]
        targets = [total]
        if seo:
            source = engine
            targets.extend([buckets["source"][source], buckets["city"][dims["city"]],
                            buckets["landing"][dims["landing"]]])
        else:
            source = "Контекстная реклама"
            campaign = dims["campaign"]
            if campaign.isdecimal() and int(campaign) in campaigns:
                campaign = f"{campaigns[int(campaign)]} ({campaign})"
            targets.extend([buckets["device"][dims["device"]], buckets["campaign"][campaign],
                            groups[campaign][dims["group"]]])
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
            "dimensions": {key: rows(value) for key, value in buckets.items()},
            "groups": {key: rows(value) for key, value in groups.items()},
            "series": [{"period": key, "sources": value} for key, value in sorted(series.items())]}
    if key:
        cache.set(key, result, settings.SEO_REPORT_CACHE_TIMEOUT if seo else settings.CONTEXT_REPORT_CACHE_TIMEOUT)
    return result
