from django.db import migrations, models


def rename_legacy_goal(apps, schema_editor):
    apps.get_model("seo_analytics", "SeoGoal").objects.filter(
        account="iplast", external_id=234432026,
    ).update(name="Все цели (Old)")


class Migration(migrations.Migration):
    dependencies = [("seo_analytics", "0006_seoexportrun")]
    operations = [
        migrations.AddField(model_name=name, name="account", field=models.CharField(
            choices=[("iplast", "Айпласт"), ("market", "Маркет")],
            default="iplast", max_length=16, db_index=True,
        )) for name in ("seogoal", "seobrandmask", "seorefreshrun")
    ] + [
        migrations.AlterField(model_name="seogoal", name="external_id", field=models.BigIntegerField(db_index=True)),
        migrations.AlterField(model_name="seobrandmask", name="mask", field=models.CharField(max_length=255)),
        migrations.AddConstraint(model_name="seogoal", constraint=models.UniqueConstraint(
            fields=("account", "external_id"), name="seo_goal_account_external_unique")),
        migrations.AddConstraint(model_name="seobrandmask", constraint=models.UniqueConstraint(
            fields=("account", "mask"), name="seo_mask_account_mask_unique")),
        migrations.RunPython(rename_legacy_goal, migrations.RunPython.noop),
    ]
