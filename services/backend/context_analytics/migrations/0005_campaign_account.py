from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("context_analytics", "0004_contextexportrun")]
    operations = [migrations.AddField(
        model_name=name, name="account",
        field=models.CharField(choices=[("iplast", "Айпласт"), ("market", "Маркет")],
                               default="iplast", max_length=16, db_index=True),
    ) for name in ("contextcampaign", "contextrefreshrun")]
