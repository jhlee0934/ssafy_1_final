from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("market", "0009_recommendscore_s_value")]

    operations = [
        migrations.AddField(model_name="cluster", name="fit", field=models.FloatField(null=True)),
        migrations.AddField(model_name="cluster", name="cap_krw", field=models.FloatField(null=True)),
        migrations.AddField(model_name="clustermeta", name="links", field=models.TextField(null=True)),
        migrations.AddField(model_name="clustermeta", name="near", field=models.TextField(null=True)),
    ]
