import hashlib
from datetime import timedelta
from io import BytesIO
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

from guantou.models import RecordingMedia
from .models import MediaAsset, MediaObject, MediaReference
from .permissions import allows_dialect
from .private_storage import private_media_storage

UPLOAD_AGE = timedelta(hours=72)
QUARANTINE_AGE = timedelta(days=30)
IMAGE_SIZE_LIMIT = 25_000_000
IMAGE_FORMATS = {
    "JPEG": ("image/jpeg", {"jpg", "jpeg"}),
    "PNG": ("image/png", {"png"}),
    "WEBP": ("image/webp", {"webp"}),
}


class AssetConflict(ValueError):
    pass


class InvalidUpload(ValueError):
    pass


def managed_upload_enabled():
    return bool(getattr(settings, "HINGHWA_MANAGED_MEDIA_ENABLED", False))


def upload_size_limit():
    return int(getattr(settings, "HINGHWA_MEDIA_MAX_UPLOAD_BYTES", 10 * 1024**2))


def normalized_image(uploaded):
    if not 0 < uploaded.size <= upload_size_limit():
        raise InvalidUpload("上传文件超出大小限制")
    suffix = uploaded.name.rsplit(".", 1)[-1].lower() if "." in uploaded.name else None
    try:
        with Image.open(uploaded, formats=list(IMAGE_FORMATS)) as image:
            content_type, extensions = IMAGE_FORMATS[image.format]
            declared = (uploaded.content_type or "").partition(";")[0].strip().lower()
            if (suffix and suffix not in extensions) or declared not in {
                content_type,
                "",
                "application/octet-stream",
            }:
                raise InvalidUpload("文件内容、扩展名和声明格式不一致")
            if (
                image.width * image.height > IMAGE_SIZE_LIMIT
                or getattr(image, "n_frames", 1) != 1
            ):
                raise InvalidUpload("图片像素过大或包含多帧")
            image.load()
            rendered = ImageOps.exif_transpose(image).convert(
                "RGBA" if image.has_transparency_data else "RGB"
            )
            rendered.info.clear()
            result = BytesIO()
            rendered.save(result, format=image.format)
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
    ) as exc:
        raise InvalidUpload("无法解析图片，支持 JPEG、PNG 和 WebP") from exc
    body = result.getvalue()
    if len(body) > upload_size_limit():
        raise InvalidUpload("处理后的图片超出大小限制")
    return body, content_type


def thumbnail_image(body):
    with Image.open(BytesIO(body), formats=list(IMAGE_FORMATS)) as image:
        if image.width * image.height > IMAGE_SIZE_LIMIT:
            raise InvalidUpload("图片像素过大")
        image.thumbnail((240, 240))
        rendered = image.convert("RGBA" if image.has_transparency_data else "RGB")
        rendered.info.clear()
        out = BytesIO()
        rendered.save(out, format="PNG")
        return out.getvalue()


@transaction.atomic
def create_asset(*, owner, body, content_type, kind, duration_ms=None):
    if not 0 < len(body) <= upload_size_limit():
        raise InvalidUpload("上传文件超出大小限制")
    get_user_model().objects.select_for_update().only("pk").get(pk=owner.pk)
    total = (
        MediaAsset.objects.filter(owner=owner)
        .exclude(state=MediaAsset.State.PURGED)
        .aggregate(total=Sum("object__size", default=0))["total"]
    )
    if total + len(body) > getattr(
        settings, "HINGHWA_MEDIA_USER_QUOTA_BYTES", 100 * 1024**2
    ):
        raise InvalidUpload("文件容量已达账户上限")
    signature = hashlib.sha256(body).hexdigest()
    obj, created = MediaObject.objects.select_for_update().get_or_create(
        sha256=signature, defaults={"content_type": content_type, "size": len(body)}
    )
    if obj.size != len(body) or obj.content_type != content_type:
        raise InvalidUpload("文件内容无法安全合并")
    if created or obj.purged_at or obj.purge_pending_at:
        private_media_storage().write(obj, body)
        if obj.purged_at or obj.purge_pending_at:
            obj.purged_at = None
            obj.purge_pending_at = None
            obj.save(update_fields=["purged_at", "purge_pending_at"])
    submission = None
    if kind == MediaAsset.Kind.AUDIO:
        submission = RecordingMedia.objects.create(
            owner=owner, duration_ms=duration_ms, content=b""
        )
    return MediaAsset.objects.create(
        owner=owner,
        object=obj,
        kind=kind,
        recording_media=submission,
        expires_at=timezone.now() + UPLOAD_AGE,
    )


def asset_path(asset_id):
    return reverse("managed-media-content", args=[asset_id])


def asset_url(asset_id):
    return settings.PUBLIC_BACKEND_URL.rstrip("/") + asset_path(asset_id)


def managed_url_id(url):
    if not isinstance(url, str):
        return None
    try:
        asset_id = UUID(url.rstrip("/").rsplit("/", 1)[-1])
    except ValueError:
        return None
    return asset_id if url == asset_url(asset_id) else None


def pending(asset, now=None):
    return asset.state == MediaAsset.State.PENDING and (
        asset.expires_at is not None and asset.expires_at > (now or timezone.now())
    )


def scope_allows(request, dialect_id):
    scope_ids = getattr(request, "station_scope_ids", None)
    return dialect_id is None or scope_ids is None or dialect_id in scope_ids


def lock_media_asset(asset_id):
    return MediaAsset.objects.select_for_update().get(pk=asset_id)


def is_referenced(asset):
    if asset.references.exists():
        return True
    if asset.recording_media_id:
        return (
            RecordingMedia.objects.filter(pk=asset.recording_media_id)
            .filter(Q(recording__isnull=False) | Q(generated_entry__isnull=False))
            .exists()
        )
    return False


def attach_asset(asset, kind, target_id, *, dialect_id=None):
    MediaReference.objects.update_or_create(
        kind=kind, target_id=target_id, defaults={"asset": asset}
    )
    asset.state = MediaAsset.State.ATTACHED
    asset.expires_at = None
    asset.historical = True
    asset.dialect_id = dialect_id
    asset.save(update_fields=["state", "expires_at", "historical", "dialect"])


def retire_replaced_reference(kind, target_id, new_id=None):
    old = (
        MediaReference.objects.filter(kind=kind, target_id=target_id)
        .exclude(asset_id=new_id)
        .first()
    )
    if old:
        asset = lock_media_asset(old.asset_id)
        MediaReference.objects.filter(pk=old.pk, asset=asset).delete()
        if not is_referenced(asset) and asset.state == MediaAsset.State.ATTACHED:
            asset.state = MediaAsset.State.RETAINED
            asset.save(update_fields=["state"])


def bind_avatar_url(url, user_id):
    asset_id = managed_url_id(url)
    if asset_id is None:
        return False
    try:
        asset = lock_media_asset(asset_id)
    except MediaAsset.DoesNotExist as exc:
        raise AssetConflict("头像文件不存在或已失效") from exc
    previous = MediaReference.objects.filter(
        kind=MediaReference.Kind.AVATAR, target_id=user_id, asset=asset
    ).exists()
    if (
        asset.owner_id != user_id
        or asset.kind != MediaAsset.Kind.IMAGE
        or not (previous or pending(asset))
    ):
        raise AssetConflict("请选择本人尚未过期的图片")
    retire_replaced_reference(MediaReference.Kind.AVATAR, user_id, new_id=asset_id)
    if not previous:
        attach_asset(asset, MediaReference.Kind.AVATAR, user_id)
    return True


@transaction.atomic
def sync_recording_reference(recording):
    kind = MediaReference.Kind.RECORDING
    managed = (
        MediaAsset.objects.select_for_update()
        .filter(recording_media_id=recording.media_id)
        .first()
        if recording.media_id
        else None
    )
    if (
        managed
        or managed_upload_enabled()
        or MediaReference.objects.filter(kind=kind, target_id=recording.pk).exists()
    ):
        retire_replaced_reference(
            kind, recording.pk, new_id=managed.id if managed else None
        )
    if managed:
        if managed.state in {MediaAsset.State.PURGED, MediaAsset.State.QUARANTINED}:
            raise AssetConflict("录音已过期或隔离")
        attach_asset(managed, kind, recording.pk, dialect_id=recording.usage_dialect_id)


@transaction.atomic
def quarantine_asset(
    asset_id, *, owner_id=None, expired_only=False, dialect_scope=None
):
    asset = lock_media_asset(asset_id)
    if (
        (owner_id is not None and asset.owner_id != owner_id)
        or asset.state == MediaAsset.State.PURGED
        or not allows_dialect(dialect_scope, asset.dialect_id)
    ):
        raise MediaAsset.DoesNotExist
    if asset.state == MediaAsset.State.QUARANTINED:
        return False
    now = timezone.now()
    if expired_only and (
        asset.state != MediaAsset.State.PENDING
        or asset.historical
        or not asset.expires_at
        or asset.expires_at > now
    ):
        return False
    if is_referenced(asset):
        raise AssetConflict("文件仍有业务引用")
    asset.state = MediaAsset.State.QUARANTINED
    asset.quarantined_at = now
    asset.save(update_fields=["state", "quarantined_at"])
    return True


@transaction.atomic
def restore_asset(asset_id, *, owner_id=None, dialect_scope=None):
    asset = lock_media_asset(asset_id)
    if (owner_id is not None and asset.owner_id != owner_id) or not allows_dialect(
        dialect_scope, asset.dialect_id
    ):
        raise MediaAsset.DoesNotExist
    if asset.state != MediaAsset.State.QUARANTINED:
        return False
    asset.state = (
        MediaAsset.State.RETAINED if asset.historical else MediaAsset.State.PENDING
    )
    asset.expires_at = None if asset.historical else timezone.now() + UPLOAD_AGE
    asset.quarantined_at = None
    asset.save(update_fields=["state", "expires_at", "quarantined_at"])
    return True


@transaction.atomic
def schedule_purge(asset_id):
    asset = lock_media_asset(asset_id)
    now = timezone.now()
    if (
        asset.state != MediaAsset.State.QUARANTINED
        or asset.historical
        or not asset.quarantined_at
        or asset.quarantined_at > now - QUARANTINE_AGE
        or is_referenced(asset)
    ):
        return False
    obj = MediaObject.objects.select_for_update().get(pk=asset.object_id)
    if (
        not obj.assets.exclude(pk=asset.pk)
        .exclude(state=MediaAsset.State.PURGED)
        .exists()
    ):
        obj.purge_pending_at = now
        obj.save(update_fields=["purge_pending_at"])
    asset.state = MediaAsset.State.PURGED
    asset.save(update_fields=["state"])
    return True


@transaction.atomic
def finalize_purge(object_id):
    obj = MediaObject.objects.select_for_update().get(pk=object_id)
    if (
        not obj.purge_pending_at
        or obj.assets.exclude(state=MediaAsset.State.PURGED).exists()
    ):
        return False
    private_media_storage().delete(obj)
    obj.purged_at = timezone.now()
    obj.purge_pending_at = None
    obj.save(update_fields=["purged_at", "purge_pending_at"])
    return True
