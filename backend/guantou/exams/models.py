import secrets

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def certificate_number():
    return "PLPT" + secrets.token_hex(10).upper()


class Question(models.Model):
    source_id = models.PositiveBigIntegerField(null=True, unique=True, editable=False)
    question = models.TextField(verbose_name="题目")
    options = models.JSONField(verbose_name="选项")
    answer = models.PositiveSmallIntegerField(verbose_name="正确选项序号（从 0 起）")
    explanation = models.TextField(blank=True, verbose_name="解说")
    audio_url = models.URLField(blank=True, verbose_name="配音")
    visible = models.BooleanField(default=False, verbose_name="开放出题")
    author = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, editable=False
    )

    class Meta:
        verbose_name = verbose_name_plural = "莆仙话题库"

    def clean(self):
        if (
            not isinstance(self.options, list)
            or not 2 <= len(self.options) <= 10
            or not all(isinstance(x, str) and x.strip() for x in self.options)
            or type(self.answer) != int
            or not 0 <= self.answer < len(self.options)
        ):
            raise ValidationError("请核对选项和答案序号")
        if self.audio_url and not self.audio_url.startswith("https://"):
            raise ValidationError("配音必须使用 HTTPS")


class Attempt(models.Model):
    digest = models.CharField(unique=True, max_length=64)
    questions = models.JSONField()
    expires_at = models.DateTimeField()
    result = models.JSONField(null=True)
    submitted_at = models.DateTimeField(null=True)
    share_id = models.CharField(max_length=64, unique=True, null=True)


class Certificate(models.Model):
    number = models.CharField(
        max_length=48,
        unique=True,
        default=certificate_number,
        editable=False,
        verbose_name="证书号",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="持有人账号",
    )
    name = models.CharField(max_length=80, verbose_name="姓名")
    place = models.CharField(max_length=120, verbose_name="考点")
    level = models.PositiveSmallIntegerField(verbose_name="级别")
    sequence = models.PositiveIntegerField(verbose_name="认证次数", default=1)
    grade = models.CharField(max_length=30, verbose_name="等第")
    scores = models.JSONField(
        verbose_name="四项成绩",
        help_text="按听力、选择、判断、简答填写四个分数，例如 [20,25,25,20]",
    )
    issued_at = models.DateTimeField(default=timezone.now, editable=False)
    issuer = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        editable=False,
        related_name="+",
        verbose_name="签发人",
    )
    revoked_at = models.DateTimeField(
        null=True, editable=False, verbose_name="撤销时间"
    )
    revoked_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, editable=False, related_name="+"
    )
    reason = models.CharField(max_length=250, blank=True, verbose_name="撤销理由")

    class Meta:
        verbose_name = verbose_name_plural = "PLPT 正式证书"

    def __str__(self):
        return self.number

    def clean(self):
        if (
            not isinstance(self.scores, list)
            or len(self.scores) != 4
            or not all(type(x) == int and 0 <= x <= 100 for x in self.scores)
        ):
            raise ValidationError("须填写四个有效分数")
        if self.sequence == 0 or self.level == 0:
            raise ValidationError("认证次数与级别应为正数")
