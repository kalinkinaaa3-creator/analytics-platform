from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("bitrix24", "0011_remove_bitrixmanagertracking")]
    operations = [
        migrations.AddField("bitrixdeal", name, models.TextField(blank=True, default=""))
        for name in ("client_name", "client_inn")
    ]
