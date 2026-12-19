from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("guantou", "0036_usage_signals"),
    ]

    operations = [
        migrations.AddField(
            model_name="usagesignalgroup",
            name="evidence_version",
            field=models.PositiveIntegerField(default=1, editable=False),
        ),
    ]
