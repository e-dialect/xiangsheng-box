import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("guantou", "0035_local_place_directory"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UsageSignalGroup",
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
                    "decision",
                    models.CharField(
                        choices=[
                            ("open", "待核对"),
                            ("subregions", "按子片核对"),
                            ("coexist", "本地有并存读法"),
                            ("audio", "待补真人录音"),
                            ("dismiss", "不采用本组反馈"),
                        ],
                        default="open",
                        max_length=16,
                        verbose_name="处理方式",
                    ),
                ),
                (
                    "reviewed_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="核对时间"
                    ),
                ),
                (
                    "area",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="guantou.dialect",
                        verbose_name="公开口音范围",
                    ),
                ),
                (
                    "entry",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="signal_groups",
                        to="guantou.entry",
                        verbose_name="对应词条",
                    ),
                ),
                (
                    "reviewed_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="核对人",
                    ),
                ),
            ],
            options={
                "verbose_name": "乡音反馈分歧",
                "verbose_name_plural": "乡音反馈分歧",
            },
        ),
        migrations.CreateModel(
            name="UsageSignal",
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
                    "kind",
                    models.CharField(
                        choices=[
                            ("same_word_and_sound", "我也这么说"),
                            ("same_word_diff_sound", "读音略不同"),
                            ("different_word", "用别的词"),
                        ],
                        max_length=24,
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "dialect",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="guantou.dialect",
                    ),
                ),
                (
                    "link",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="guantou.recordingentrylink",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="signals",
                        to="guantou.usagesignalgroup",
                    ),
                ),
            ],
            options={
                "verbose_name": "个人乡音反馈",
                "verbose_name_plural": "个人乡音反馈",
            },
        ),
        migrations.AddConstraint(
            model_name="usagesignalgroup",
            constraint=models.UniqueConstraint(
                fields=("entry", "area"), name="unique_entry_signal_area"
            ),
        ),
        migrations.AddConstraint(
            model_name="usagesignal",
            constraint=models.UniqueConstraint(
                fields=("link", "user"), name="unique_signal_per_person"
            ),
        ),
    ]
