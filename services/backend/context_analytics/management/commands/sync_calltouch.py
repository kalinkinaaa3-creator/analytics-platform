from datetime import date

from django.core.management.base import BaseCommand, CommandError

from context_analytics.services.calltouch import sync


class Command(BaseCommand):
    help = "Refresh Iplast Calltouch calls and deals."

    def add_arguments(self, parser):
        parser.add_argument("--mode", choices=["daily", "weekly", "manual"], default="daily")
        parser.add_argument("--from", dest="start", type=date.fromisoformat)
        parser.add_argument("--to", dest="end", type=date.fromisoformat)

    def handle(self, *args, **options):
        mode = options["mode"]
        if (mode == "manual") != bool(options["start"]) or (mode != "manual" and options["end"]):
            raise CommandError("Use --mode manual --from YYYY-MM-DD [--to YYYY-MM-DD] for a replay.")
        counts = sync(mode, options["start"], options["end"])
        self.stdout.write(f"Calls: {counts['calls']}; orders: {counts['orders']}; "
                          f"created: {counts['created']}; updated: {counts['updated']}; removed: {counts['removed']}.")
