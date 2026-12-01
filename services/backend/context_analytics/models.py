from django.conf import settings
from django.db import models
import uuid
from seo_analytics.services.accounts import ACCOUNT_CHOICES


class CalltouchSync(models.Model):
    site = models.CharField(max_length=32, unique=True)
    through = models.DateField(null=True)
    updated_at = models.DateTimeField(null=True)


class CalltouchEvent(models.Model):
    site = models.CharField(max_length=32)
    journal = models.CharField(max_length=8)
    external_id = models.CharField(max_length=255)
    source_day = models.DateField()
    session_day = models.DateField(null=True)
    medium = models.CharField(max_length=128)
    dimensions = models.JSONField()
    planned = models.DecimalField(max_digits=22, decimal_places=2, null=True)
    completed = models.DecimalField(max_digits=22, decimal_places=2, null=True)
    currency = models.CharField(max_length=16)
    shipped = models.BooleanField()
    deleted = models.BooleanField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["site", "journal", "external_id"], name="ct_event_identity")]
        indexes = [
            models.Index(fields=["site", "medium", "session_day"], name="ct_report_range"),
            models.Index(fields=["site", "journal", "source_day"], name="ct_reload_range"),
        ]


class ContextCampaign(models.Model):
    account = models.CharField(max_length=16, choices=ACCOUNT_CHOICES, default="iplast", db_index=True)
    external_id = models.BigIntegerField(unique=True, db_index=True)
    name = models.CharField(max_length=255)
    campaign_type = models.CharField(max_length=64, blank=True, default="", db_index=True)
    status = models.CharField(max_length=64, blank=True, default="")
    state = models.CharField(max_length=64, blank=True, default="")
    start_date = models.DateField(null=True, blank=True)
    is_available = models.BooleanField(default=True, db_index=True)
    source_updated_at = models.DateTimeField(null=True, blank=True)
    date_add = models.DateTimeField(auto_now_add=True)
    date_update = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "context_campaign"
        ordering = ("name", "external_id")


class ContextRefreshRun(models.Model):
    account = models.CharField(max_length=16, choices=ACCOUNT_CHOICES, default="iplast", db_index=True)
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    class Trigger(models.TextChoices):
        MANUAL = "manual", "Manual"
        SCHEDULED = "scheduled", "Scheduled"
        SYSTEM = "system", "System"

    status = models.CharField(max_length=16, choices=Status.choices, db_index=True)
    trigger = models.CharField(max_length=16, choices=Trigger.choices, default=Trigger.SYSTEM)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="context_refresh_runs")
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    stats = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "context_refresh_run"
        ordering = ("-started_at", "-id")


class ContextBackfillCheckpoint(models.Model):
    key = models.CharField(max_length=32, unique=True, default="initial")
    status = models.CharField(max_length=16, default="loading")
    date_from = models.DateField()
    date_to = models.DateField()
    completed_through = models.DateField(null=True, blank=True)
    tables = models.JSONField(default=dict)
    configuration = models.JSONField(default=dict)
    stats = models.JSONField(default=dict, blank=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    error = models.TextField(blank=True, default="")
    date_add = models.DateTimeField(auto_now_add=True)
    date_update = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "context_backfill_checkpoint"


class ContextApiRequestLog(models.Model):
    endpoint = models.CharField(max_length=255)
    report_key = models.CharField(max_length=100, blank=True, default="", db_index=True)
    params = models.JSONField(default=dict, blank=True)
    status_code = models.PositiveIntegerField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    success = models.BooleanField(default=False, db_index=True)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "context_api_request_log"
        ordering = ("-created_at", "-id")


class ContextExportRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING, db_index=True)
    page = models.CharField(max_length=32)
    filters = models.JSONField(default=dict)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                   related_name="context_export_runs")
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    file_path = models.CharField(max_length=500, blank=True, default="")
    error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "context_export_run"
        ordering = ("-started_at",)
