import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("guantou", "0038_merge_entry_suggestion_signal_evidence"),
    ]

    operations = [
        migrations.AddField(
            model_name="entrysense",
            name="bound_pronunciation",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="bound_senses",
                to="guantou.pronunciationvariant",
                verbose_name="限定适用读音",
            ),
        ),
    ]
