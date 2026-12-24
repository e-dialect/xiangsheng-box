"""Managed lifecycle, real-time authorization, and batch lookup for cultural illustrations."""

from collections import defaultdict

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from .assets import (
    AssetConflict,
    asset_url,
    attach_asset,
    pending,
    retire_replaced_reference,
    scope_allows,
)
from .models import MediaAsset, MediaIllustration, MediaReference

ILLUSTRATION_TARGETS = frozenset(MediaIllustration.TargetKind.values)
LICENSE_CODES = frozenset(MediaIllustration.LicenseCode.values)


def asset_thumb_url(asset_id):
    return f"{asset_url(asset_id)}?variant=thumb"


def serialize_illustration(illustration):
    return {
        "url": asset_url(illustration.asset_id),
        "thumb_url": asset_thumb_url(illustration.asset_id),
        "alt": illustration.alt_text,
        "credit": illustration.credit,
        "license": illustration.license_code,
        "license_label": illustration.get_license_code_display(),
        "license_note": illustration.license_note,
    }


def _authenticated_active_user(request):
    user = getattr(request, "user", None) if request is not None else None
    if user is not None and user.is_authenticated and user.is_active:
        return user
    return None


def _locked_image_asset(asset_id):
    try:
        asset = (
            MediaAsset.objects.select_for_update()
            .select_related("object")
            .get(pk=asset_id)
        )
    except (MediaAsset.DoesNotExist, ValueError, TypeError) as exc:
        raise AssetConflict("图片文件不存在或已失效") from exc
    if asset.kind != MediaAsset.Kind.IMAGE:
        raise AssetConflict("风物配图只能使用图片文件")
    if (
        asset.state in {MediaAsset.State.QUARANTINED, MediaAsset.State.PURGED}
        or asset.object.purged_at is not None
    ):
        raise AssetConflict("图片文件已隔离或已清除")
    return asset


@transaction.atomic
def sync_illustration_reference(illustration):
    kind = illustration.target_kind
    target_id = illustration.target_id
    if kind not in ILLUSTRATION_TARGETS:
        raise AssetConflict("不支持的配图目标类型")
    if not illustration.is_active:
        retire_replaced_reference(kind, target_id)
        return
    asset = _locked_image_asset(illustration.asset_id)
    retire_replaced_reference(kind, target_id, new_id=asset.id)
    attach_asset(asset, kind, target_id, dialect_id=asset.dialect_id)


@transaction.atomic
def bind_illustration(
    *,
    target_kind,
    target_id,
    asset_id,
    alt_text,
    credit,
    license_code,
    license_note="",
    is_active=True,
    actor=None,
    owner_id=None,
    dialect_id=None,
    request=None,
):
    if target_kind not in ILLUSTRATION_TARGETS:
        raise AssetConflict("不支持的配图目标类型")
    if not isinstance(target_id, int) or target_id < 1:
        raise AssetConflict("配图目标编号无效")
    alt = str(alt_text or "").strip()
    byline = str(credit or "").strip()
    note = str(license_note or "").strip()
    if not alt or len(alt) > 240:
        raise AssetConflict("请填写 240 字以内的图片替代文本")
    if not byline or len(byline) > 160:
        raise AssetConflict("请填写 160 字以内的图片署名")
    if license_code not in LICENSE_CODES:
        raise AssetConflict("请选择有效的许可协议")
    if len(note) > 240:
        raise AssetConflict("许可备注不能超过 240 字")

    previous = (
        MediaIllustration.objects.select_for_update()
        .filter(target_kind=target_kind, target_id=target_id)
        .first()
    )
    asset = _locked_image_asset(asset_id)
    same_binding = previous is not None and previous.asset_id == asset.id
    if owner_id is not None and not same_binding and asset.owner_id != owner_id:
        raise AssetConflict("请选择本人上传的可用图片")
    if request is not None and not scope_allows(request, asset.dialect_id):
        raise AssetConflict("图片文件不在当前站点方言范围内")
    if is_active:
        if asset.state == MediaAsset.State.PENDING and not pending(asset):
            raise AssetConflict("图片文件已过期，请重新上传")
        if owner_id is not None and not same_binding:
            already_used_elsewhere = (
                MediaReference.objects.filter(asset=asset)
                .exclude(kind=target_kind, target_id=target_id)
                .exists()
            )
            if already_used_elsewhere:
                raise AssetConflict("该图片已被其他内容占用，请重新上传")

    if dialect_id is not None and asset.dialect_id != dialect_id:
        asset.dialect_id = dialect_id
        asset.save(update_fields=["dialect"])

    defaults = {
        "asset": asset,
        "alt_text": alt,
        "credit": byline,
        "license_code": license_code,
        "license_note": note,
        "is_active": bool(is_active),
    }
    if previous is None and actor is not None:
        defaults["created_by"] = actor
    illustration, _ = MediaIllustration.objects.update_or_create(
        target_kind=target_kind,
        target_id=target_id,
        defaults=defaults,
    )
    return illustration


@transaction.atomic
def unbind_illustration(target_kind, target_id):
    if target_kind not in ILLUSTRATION_TARGETS:
        return False
    deleted, _ = MediaIllustration.objects.filter(
        target_kind=target_kind, target_id=target_id
    ).delete()
    retire_replaced_reference(target_kind, target_id)
    return bool(deleted)


def _writable_illustration(illustration, dialect_scope):
    if illustration is None:
        return False
    if dialect_scope is None:
        return True
    return (
        MediaAsset.objects.select_for_update()
        .filter(pk=illustration.asset_id, dialect_id__in=dialect_scope)
        .exists()
    )


@transaction.atomic
def deactivate_illustration(illustration_id, *, dialect_scope=None):
    illustration = (
        MediaIllustration.objects.select_for_update().filter(pk=illustration_id).first()
    )
    if not _writable_illustration(illustration, dialect_scope):
        return False
    changed = illustration.is_active
    if changed:
        illustration.is_active = False
        illustration.save(update_fields=["is_active", "updated_at"])
    else:
        retire_replaced_reference(illustration.target_kind, illustration.target_id)
    return changed


@transaction.atomic
def activate_illustration(illustration_id, *, dialect_scope=None):
    illustration = (
        MediaIllustration.objects.select_for_update().filter(pk=illustration_id).first()
    )
    if not _writable_illustration(illustration, dialect_scope):
        return False
    if illustration.is_active:
        return False
    _locked_image_asset(illustration.asset_id)
    illustration.is_active = True
    illustration.save(update_fields=["is_active", "updated_at"])
    return True


def _host_visibility_exists(target_kind, request=None, *, include_owner=False):
    scope_ids = (
        getattr(request, "station_scope_ids", None) if request is not None else None
    )
    if target_kind == MediaReference.Kind.TOPIC:
        from lexicon.queries import public_topics

        return Exists(public_topics(scope_ids).filter(pk=OuterRef("target_id")))
    if target_kind == MediaReference.Kind.CONCEPT:
        from lexicon.queries import public_concepts

        return Exists(public_concepts(scope_ids).filter(pk=OuterRef("target_id")))
    if target_kind == MediaReference.Kind.COLLECTION:
        from guantou.models import Collection

        visibility = Q(is_public=True)
        user = _authenticated_active_user(request) if include_owner else None
        if user is not None:
            visibility |= Q(owner_id=user.id)
        return Exists(Collection.objects.filter(visibility, pk=OuterRef("target_id")))
    return None


def can_view_illustration_asset(request, asset):
    if (
        asset.state != MediaAsset.State.ATTACHED
        or asset.kind != MediaAsset.Kind.IMAGE
        or asset.object.purged_at is not None
        or not scope_allows(request, asset.dialect_id)
    ):
        return False
    grouped = defaultdict(set)
    active_refs = set(
        asset.references.filter(kind__in=ILLUSTRATION_TARGETS).values_list(
            "kind", "target_id"
        )
    )
    if not active_refs:
        return False
    rows = MediaIllustration.objects.filter(
        asset_id=asset.id, is_active=True, target_kind__in=ILLUSTRATION_TARGETS
    ).values_list("target_kind", "target_id")
    for kind, target_id in rows:
        if (kind, target_id) in active_refs:
            grouped[kind].add(target_id)
    if not grouped:
        return False

    scope_ids = getattr(request, "station_scope_ids", None)
    if grouped.get(MediaReference.Kind.TOPIC):
        from lexicon.queries import public_topics

        if (
            public_topics(scope_ids)
            .filter(pk__in=grouped[MediaReference.Kind.TOPIC])
            .exists()
        ):
            return True
    if grouped.get(MediaReference.Kind.CONCEPT):
        from lexicon.queries import public_concepts

        if (
            public_concepts(scope_ids)
            .filter(pk__in=grouped[MediaReference.Kind.CONCEPT])
            .exists()
        ):
            return True
    if grouped.get(MediaReference.Kind.COLLECTION):
        from guantou.models import Collection

        visibility = Q(is_public=True)
        user = _authenticated_active_user(request)
        if user is not None:
            visibility |= Q(owner_id=user.id)
        if Collection.objects.filter(
            visibility, pk__in=grouped[MediaReference.Kind.COLLECTION]
        ).exists():
            return True
    return False


def public_illustrations(
    target_kind, target_ids, request=None, include_owner_collections=False
):
    if target_kind not in ILLUSTRATION_TARGETS:
        return {}
    ids = {int(pk) for pk in target_ids if pk is not None}
    if not ids:
        return {}
    qs = MediaIllustration.objects.filter(
        target_kind=target_kind,
        target_id__in=ids,
        is_active=True,
        asset__kind=MediaAsset.Kind.IMAGE,
        asset__state=MediaAsset.State.ATTACHED,
        asset__object__purged_at__isnull=True,
    ).select_related("asset")
    scope_ids = (
        getattr(request, "station_scope_ids", None) if request is not None else None
    )
    if scope_ids is not None:
        qs = qs.filter(
            Q(asset__dialect_id__isnull=True) | Q(asset__dialect_id__in=scope_ids)
        )
    qs = qs.filter(
        Exists(
            MediaReference.objects.filter(
                asset_id=OuterRef("asset_id"),
                kind=target_kind,
                target_id=OuterRef("target_id"),
            )
        )
    )
    host_visible = _host_visibility_exists(
        target_kind, request=request, include_owner=include_owner_collections
    )
    if host_visible is not None:
        qs = qs.filter(host_visible)
    qs = qs.only(
        "id",
        "target_kind",
        "target_id",
        "asset_id",
        "asset__dialect_id",
        "alt_text",
        "credit",
        "license_code",
        "license_note",
    )
    return {item.target_id: serialize_illustration(item) for item in qs}
