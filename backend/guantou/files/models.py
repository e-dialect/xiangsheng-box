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
        TOPIC = "topic", "官方主题配图"
        COLLECTION = "collection", "精选集盒配图"
        CONCEPT = "concept", "概念风物配图"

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


class MediaIllustration(models.Model):
    """Authorized cultural illustration attached to a topic, collection, or concept."""

    class TargetKind(models.TextChoices):
        TOPIC = "topic", "官方主题配图"
        COLLECTION = "collection", "精选集盒配图"
        CONCEPT = "concept", "概念风物配图"

    class LicenseCode(models.TextChoices):
        CC_BY_4_0 = "cc-by-4.0", "CC BY 4.0"
        CC_BY_NC_4_0 = "cc-by-nc-4.0", "CC BY-NC 4.0"
        CC0_1_0 = "cc0-1.0", "CC0 1.0"
        AUTHORIZED_DISPLAY_V1 = "authorized-display-v1", "获授权展示"

    target_kind = models.CharField(
        max_length=16, choices=TargetKind.choices, verbose_name="目标类型"
    )
    target_id = models.PositiveBigIntegerField(verbose_name="目标编号")
    asset = models.ForeignKey(
        MediaAsset,
        on_delete=models.PROTECT,
        related_name="illustrations",
        verbose_name="图片资产",
    )
    alt_text = models.CharField(max_length=240, verbose_name="替代文本")
    credit = models.CharField(max_length=160, verbose_name="来源署名")
    license_code = models.CharField(
        max_length=40,
        choices=LicenseCode.choices,
        default=LicenseCode.AUTHORIZED_DISPLAY_V1,
        verbose_name="许可协议",
    )
    license_note = models.CharField(max_length=240, blank=True, verbose_name="许可备注")
    is_active = models.BooleanField(default=True, verbose_name="是否启用")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_illustrations",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["target_kind", "target_id"],
                name="media_unique_illustration_target",
            )
        ]
        indexes = [
            models.Index(
                fields=["target_kind", "is_active", "target_id"],
                name="media_illust_target_active_idx",
            )
        ]
        verbose_name = "风物配图"
        verbose_name_plural = "风物配图"

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()
        errors = {}
        if self.target_kind not in self.TargetKind.values:
            errors["target_kind"] = "不支持的配图目标类型"
        if not self.alt_text or not self.alt_text.strip():
            errors["alt_text"] = "请填写图片替代文本"
        if not self.credit or not self.credit.strip():
            errors["credit"] = "请填写图片署名"
        if self.license_code not in self.LicenseCode.values:
            errors["license_code"] = "不支持的许可协议"
        if self.asset_id:
            asset = (
                MediaAsset.objects.select_related("object")
                .filter(pk=self.asset_id)
                .first()
            )
            if asset is None:
                errors["asset"] = "图片资产不存在"
            elif asset.kind != MediaAsset.Kind.IMAGE:
                errors["asset"] = "风物配图只能使用图片资产"
            elif (
                asset.state
                in {
                    MediaAsset.State.QUARANTINED,
                    MediaAsset.State.PURGED,
                }
                or asset.object.purged_at is not None
            ):
                errors["asset"] = "图片资产已隔离或已清除"
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.get_target_kind_display()} #{self.target_id}"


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
