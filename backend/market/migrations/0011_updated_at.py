from django.db import migrations, models
from django.db.models.functions import Now


class Migration(migrations.Migration):
    dependencies = [("market", "0010_cluster_map_data")]

    operations = [
        migrations.AddField(model_name="instrument", name="updated_at", field=models.DateTimeField(db_default=Now())),
        migrations.AddField(model_name="disclosure", name="updated_at", field=models.DateTimeField(db_default=Now())),
    ]
