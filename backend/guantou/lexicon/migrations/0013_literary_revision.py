import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("lexicon", "0012_reading_examples"),
    ]

    operations = [
        migrations.CreateModel(
            name="LiteraryRevision",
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
                (
                    "checksum",
                    models.CharField(max_length=64, verbose_name="修订稿校验值"),
                ),
                (
                    "corrected_form",
                    models.CharField(
                        db_index=True, max_length=1, verbose_name="修订正字"
                    ),
                ),
                (
                    "corrected",
                    models.BooleanField(default=False, verbose_name="正字有调整"),
                ),
                (
                    "questionable",
                    models.BooleanField(default=False, verbose_name="读音或音义待核"),
                ),
                (
                    "flags",
                    models.JSONField(blank=True, default=list, verbose_name="校勘分类"),
                ),
                ("suggestion", models.TextField(blank=True, verbose_name="校勘建议")),
                (
                    "inferred",
                    models.CharField(
                        blank=True,
                        max_length=100,
                        verbose_name="理论推导音（仅供校勘）",
                    ),
                ),
                (
                    "gloss",
                    models.TextField(blank=True, verbose_name="修订稿字例与释义"),
                ),
                ("rhyme", models.TextField(blank=True, verbose_name="广韵音韵地位")),
                (
                    "record",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="literary_revision",
                        to="lexicon.sourcerecord",
                        verbose_name="原书记录",
                    ),
                ),
            ],
            options={
                "verbose_name": "字音校勘",
                "verbose_name_plural": "字音校勘",
            },
        ),
    ]
