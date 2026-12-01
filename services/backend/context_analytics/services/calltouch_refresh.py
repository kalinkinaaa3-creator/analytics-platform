import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import CommandError


ACTIVE = "ct:refresh:active"
LATEST = "ct:refresh:latest"
TTL = 7200


def job_key(job):
    return f"ct:refresh:job:{job}"


def finish(job, error=None):
    cache.set(job_key(job), {"job": str(job), "status": "failed" if error else "success",
                            "message": error}, TTL)


def status():
    job = cache.get(ACTIVE) or cache.get(LATEST)
    if job is None:
        return {"status": "idle"}
    return cache.get(job_key(job)) or {"job": job, "status": "running" if cache.get(ACTIVE) else "idle"}


def launch():
    if not os.getenv("CALLTOUCH_IPLAST_SITE_ID", "").strip().isdecimal() or not os.getenv("CALLTOUCH_IPLAST_API_TOKEN", "").strip():
        raise CommandError("Для обновления пересоздайте контейнер Django с CALLTOUCH_IPLAST_SITE_ID и CALLTOUCH_IPLAST_API_TOKEN.")
    job = str(uuid4())
    if not cache.add(ACTIVE, job, TTL):
        return status()
    cache.set(LATEST, job, TTL)
    try:
        logs = Path(settings.BASE_DIR) / "logs" / "calltouch"
        logs.mkdir(exist_ok=True, parents=True)
        with (logs / "refresh.log").open("ab") as output:
            subprocess.Popen([sys.executable, str(Path(settings.BASE_DIR) / "manage.py"),
                              "sync_calltouch", "--job", job], cwd=settings.BASE_DIR,
                             stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError:
        complete(job, "Не удалось запустить обновление Calltouch.")
    return status()


def complete(job, error=None):
    finish(job, error)
    if cache.get(ACTIVE) == str(job):
        cache.delete(ACTIVE)
