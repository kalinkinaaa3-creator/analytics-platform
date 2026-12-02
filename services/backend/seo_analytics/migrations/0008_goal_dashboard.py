from django.db import migrations, models
from django.db.models import Q


def preserve_visibility(apps, schema_editor):
    goals = apps.get_model("seo_analytics", "SeoGoal").objects.using(schema_editor.connection.alias)
    goals.filter(Q(external_id=234432026) | Q(name="Все цели (Old)"), account="iplast").update(dashboard="seo")
    # These goals were hidden in both reports and can be re-enabled by uploading them.
    goals.exclude(account="iplast").filter(name="Все цели (Old)").update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("seo_analytics", "0007_account_configuration")]
    operations = [
        migrations.AddField(
            model_name="seogoal",
            name="dashboard",
            field=models.CharField(max_length=7, choices=[
                ("seo", "SEO"), ("context", "Контекстная реклама"), ("both", "Оба"),
            ], default="both"),
        ),
        migrations.RunPython(preserve_visibility, migrations.RunPython.noop),
    ]
