"""Data from the original community outside the entry/recording domain."""

import uuid
from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User
from guantou.models import Entry, Dialect


class LegacyRow(models.Model):
    """Non-public repair/reconciliation record for secondary tables."""

    table = models.CharField(max_length=80)
    source_id = models.CharField(max_length=120)
    fingerprint = models.CharField(max_length=64)
    payload = models.JSONField()
    withdrawn = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("table", "source_id"), name="unique_hinghwa_row"
            )
        ]


class Article(models.Model):
    title = models.CharField(max_length=200, verbose_name="标题")
    author = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="作者")
    dialect = models.ForeignKey(Dialect, on_delete=models.PROTECT, verbose_name="方言")
    description = models.TextField(blank=True, verbose_name="摘要")
    content = models.TextField(verbose_name="正文")
    cover = models.TextField(blank=True, verbose_name="封面")
    visible = models.BooleanField(default=False, verbose_name="已公开")
    published = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(default=timezone.now)
    views = models.PositiveIntegerField(default=0)
    likes = models.ManyToManyField(User, related_name="article_favorites", blank=True)

    class Meta:
        ordering = ("-published", "-pk")
        verbose_name = verbose_name_plural = "地方文章"

    def __str__(self):
        return self.title


class ArticleComment(models.Model):
    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="comments"
    )
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    body = models.TextField()
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    created = models.DateTimeField(default=timezone.now)
    visible = models.BooleanField(default=True)
    likes = models.ManyToManyField(
        User, related_name="liked_article_comments", blank=True
    )

    class Meta:
        verbose_name = verbose_name_plural = "文章评论"


class Correction(models.Model):
    author = models.ForeignKey(User, on_delete=models.PROTECT)
    entry = models.ForeignKey(Entry, null=True, blank=True, on_delete=models.PROTECT)
    dialect = models.ForeignKey(Dialect, on_delete=models.PROTECT)
    writing = models.CharField(max_length=160, blank=True)
    body = models.TextField()
    reason = models.TextField(blank=True)
    created = models.DateTimeField(default=timezone.now)
    reviewer = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(
        max_length=16,
        choices=(
            ("pending", "待复核"),
            ("accepted", "采纳"),
            ("returned", "退回"),
            ("history", "旧站记录"),
        ),
        default="pending",
    )

    class Meta:
        verbose_name = verbose_name_plural = "补词和纠错"


class Reading(models.Model):
    source_id = models.PositiveBigIntegerField(unique=True)
    character = models.CharField(max_length=128, db_index=True)
    traditional = models.CharField(max_length=128, blank=True, db_index=True)
    ipa = models.CharField(max_length=120, blank=True)
    pinyin = models.CharField(max_length=120, blank=True, db_index=True)
    initial = models.CharField(max_length=30, blank=True)
    final = models.CharField(max_length=60, blank=True)
    tone = models.CharField(max_length=30, blank=True)
    locality = models.CharField(max_length=100, blank=True)
    reading_type = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ("pinyin", "pk")
        indexes = [models.Index(fields=["initial", "final", "tone"])]
        verbose_name = verbose_name_plural = "旧站字音"


class Expression(models.Model):
    mandarin = models.TextField()
    english = models.TextField(blank=True)
    character = models.TextField()
    pinyin = models.TextField(blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "日常表达"


class Product(models.Model):
    name = models.CharField(max_length=120)
    points = models.PositiveIntegerField()
    quantity = models.PositiveIntegerField()
    details = models.TextField(blank=True)
    picture = models.TextField(blank=True)
    active = models.BooleanField(default=False)

    class Meta:
        verbose_name = verbose_name_plural = "积分商品"

    def __str__(self):
        return self.name


class PointEvent(models.Model):
    source_key = models.CharField(
        max_length=100, null=True, unique=True, editable=False
    )
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    points = models.IntegerField()
    created = models.DateTimeField(default=timezone.now)
    reason = models.TextField()

    class Meta:
        verbose_name = verbose_name_plural = "积分流水"


class Order(models.Model):
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True)
    event = models.OneToOneField(PointEvent, on_delete=models.PROTECT, null=True)
    request_key = models.UUIDField(default=uuid.uuid4)
    note = models.TextField(blank=True)
    created = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20,
        choices=(("placed", "待处理"), ("sent", "已发放"), ("history", "历史订单")),
        default="placed",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "request_key"], name="single_user_reward_order"
            )
        ]
        verbose_name = verbose_name_plural = "兑换订单"
