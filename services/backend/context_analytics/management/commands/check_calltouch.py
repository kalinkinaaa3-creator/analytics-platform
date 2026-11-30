import os
from datetime import date

import requests
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Check access to the Iplast Calltouch journals and print period totals."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="start", required=True, type=date.fromisoformat)
        parser.add_argument("--to", dest="end", required=True, type=date.fromisoformat)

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
        for journal in ("calls", "orders"):
            url = f"https://api.calltouch.ru/calls-service/RestAPI/{site}/{journal}-diary/{journal}"
            try:
                response = requests.get(url, params=params, timeout=30, allow_redirects=False)
            except requests.RequestException:
                raise CommandError(f"{journal}: Calltouch connection failed.") from None
            if response.status_code != 200:
                raise CommandError(f"{journal}: Calltouch HTTP {response.status_code}.")
            try:
                total = response.json()["recordsTotal"]
                if type(total) is not int or total < 0:
                    raise ValueError
            except (KeyError, ValueError, TypeError):
                raise CommandError(f"{journal}: unexpected Calltouch response.") from None
            self.stdout.write(f"{journal}: {total}")
