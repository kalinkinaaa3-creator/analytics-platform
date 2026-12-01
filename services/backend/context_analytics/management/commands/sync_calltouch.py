from datetime import date
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from context_analytics.services.calltouch import sync
from context_analytics.services.calltouch_refresh import complete


class Command(BaseCommand):
    help = "Refresh Iplast Calltouch calls and deals."

    def add_arguments(self, parser):
        parser.add_argument("--mode", choices=["daily", "weekly", "manual"], default="daily")
        parser.add_argument("--from", dest="start", type=date.fromisoformat)
        parser.add_argument("--to", dest="end", type=date.fromisoformat)
        parser.add_argument("--job", type=UUID)

    def handle(self, *args, **options):
        mode = options["mode"]
        if (mode == "manual") != bool(options["start"]) or (mode != "manual" and options["end"]):
            raise CommandError("Use --mode manual --from YYYY-MM-DD [--to YYYY-MM-DD] for a replay.")
        job = options.get("job")
        try:
            counts = sync(mode, options["start"], options["end"])
        except Exception:
            if job:
                complete(job, "Обновление Calltouch не завершилось. Подробности в logs/calltouch/refresh.log.")
            raise
        if job:
            complete(job)
        self.stdout.write(f"Calls: {counts['calls']}; orders: {counts['orders']}; "
                          f"created: {counts['created']}; updated: {counts['updated']}; removed: {counts['removed']}.")
