from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("context_analytics", "0005_campaign_account")]
    operations = [
        migrations.CreateModel(
            name="CalltouchSync",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("site", models.CharField(max_length=32, unique=True)),
                ("through", models.DateField(null=True)),
                ("updated_at", models.DateTimeField(null=True)),
            ],
        ),
        migrations.CreateModel(
            name="CalltouchEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("site", models.CharField(max_length=32)),
                ("journal", models.CharField(max_length=8)),
                ("external_id", models.CharField(max_length=255)),
                ("source_day", models.DateField()),
                ("session_day", models.DateField(null=True)),
                ("medium", models.CharField(max_length=128)),
                ("dimensions", models.JSONField()),
                ("planned", models.DecimalField(max_digits=22, decimal_places=2, null=True)),
                ("completed", models.DecimalField(max_digits=22, decimal_places=2, null=True)),
                ("currency", models.CharField(max_length=16)),
                ("shipped", models.BooleanField()),
                ("deleted", models.BooleanField()),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=["site", "journal", "external_id"], name="ct_event_identity")],
                "indexes": [
                    models.Index(fields=["site", "medium", "session_day"], name="ct_report_range"),
                    models.Index(fields=["site", "journal", "source_day"], name="ct_reload_range"),
                ],
            },
        ),
    ]
