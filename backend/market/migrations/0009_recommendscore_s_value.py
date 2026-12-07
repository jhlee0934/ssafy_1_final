from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("market", "0008_market_sentiment")]

    operations = [
        migrations.AddField(model_name="recommendscore", name="s_value", field=models.FloatField(null=True)),
    ]
