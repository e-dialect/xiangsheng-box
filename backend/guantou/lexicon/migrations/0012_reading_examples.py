import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("lexicon", "0011_book_attribution")]

    operations = [
        migrations.CreateModel(
            name="ReadingExample",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("writing", models.CharField(db_index=True, max_length=4)),
                ("fragment", models.CharField(max_length=4)),
                ("position", models.PositiveIntegerField()),
                (
                    "record",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="reading_examples",
                        to="lexicon.sourcerecord",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("record", "position"),
                        name="lexicon_reading_example_position",
                    )
                ]
            },
        )
    ]
