import uuid

from django.conf import settings
from django.db import models


class MediaObject(models.Model):
    """One immutable byte sequence in the private object namespace."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sha256 = models.CharField(max_length=64, unique=True)
    size = models.PositiveIntegerField()
    content_type = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)
    purged_at = models.DateTimeField(null=True, blank=True)
    purge_pending_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "媒体对象"
        verbose_name_plural = "媒体对象"


class MediaAsset(models.Model):
    """Ownership, publication and retention belong to this logical upload."""

    class Kind(models.TextChoices):
        AUDIO = "audio", "录音"
        IMAGE = "image", "图片"

    class State(models.TextChoices):
        PENDING = "pending", "临时"
        ATTACHED = "attached", "已引用"
        RETAINED = "retained", "长期留存"
        QUARANTINED = "quarantined", "已隔离"
        PURGED = "purged", "已清除"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    object = models.ForeignKey(
        MediaObject, on_delete=models.PROTECT, related_name="assets"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="media_assets",
    )
    recording_media = models.OneToOneField(
        "guantou.RecordingMedia",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="managed_asset",
    )
    dialect = models.ForeignKey(
        "guantou.Dialect", null=True, blank=True, on_delete=models.PROTECT
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    state = models.CharField(
        max_length=12, choices=State.choices, default=State.PENDING
    )
    historical = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    quarantined_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["state", "expires_at"], name="media_asset_expiration_idx"
            )
        ]
        verbose_name = "媒体文件"
        verbose_name_plural = "媒体文件"


class MediaReference(models.Model):
    class Kind(models.TextChoices):
        RECORDING = "recording", "录音投稿"
        AVATAR = "avatar", "用户头像"

    asset = models.ForeignKey(
        MediaAsset, on_delete=models.PROTECT, related_name="references"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    target_id = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "target_id"], name="media_unique_reference"
            )
        ]
        verbose_name = "媒体引用"
        verbose_name_plural = "媒体引用"


class MediaUsageDaily(models.Model):
    asset = models.ForeignKey(
        MediaAsset, on_delete=models.PROTECT, related_name="daily_usage"
    )
    day = models.DateField()
    requests = models.PositiveBigIntegerField(default=0)
    bytes = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "day"], name="media_unique_usage_day"
            )
        ]
        ordering = ["-day", "-requests"]
        verbose_name = "媒体日用量"
        verbose_name_plural = "媒体日用量"
