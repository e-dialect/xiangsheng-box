from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lexicon", "0009_attested_label_batch"),
    ]

    operations = [
        migrations.AddField(
            model_name="semanticneighbor",
            name="reason",
            field=models.CharField(
                choices=[
                    ("similar", "语义相近"),
                    ("contrast", "含义相对"),
                    ("family", "同类概念"),
                    ("category", "类属相关"),
                    ("context", "用法相关"),
                    ("related", "语义关联"),
                ],
                default="related",
                max_length=12,
            ),
        ),
    ]
