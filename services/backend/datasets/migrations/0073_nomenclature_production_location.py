from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("datasets", "0072_parserqueueentry_recovery_audit")]
    operations = [
        migrations.AddField(
            model_name="nomenclature",
            name="production_location",
            field=models.TextField("Место производства", blank=True, default=""),
        ),
    ]
