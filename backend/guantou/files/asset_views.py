import re

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db.models import F, Q
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .assets import asset_url, pending, restore_asset, scope_allows, thumbnail_image
from .illustrations import can_view_illustration_asset
from .models import MediaAsset, MediaReference, MediaUsageDaily
from .permissions import allows_dialect, media_scope
from .private_storage import MediaStorageError, private_media_storage

RANGE = re.compile(r"bytes=([0-9]{0,12})-([0-9]{0,12})")


def parse_range(value, size):
    match = RANGE.fullmatch(value)
    if not match:
        raise ValueError
    start, end = match.groups()
    if start:
        start, end = int(start), min(int(end), size - 1) if end else size - 1
    else:
        if not end or not int(end):
            raise ValueError
        start, end = max(0, size - int(end)), size - 1
    if start > end:
        raise ValueError
    return start, end


def update_usage(asset_id, transferred):
    row, _ = MediaUsageDaily.objects.get_or_create(
        asset_id=asset_id, day=timezone.localdate()
    )
    MediaUsageDaily.objects.filter(pk=row.pk).update(
        requests=F("requests") + 1, bytes=F("bytes") + transferred
    )


def deliver_asset(request, asset, *, thumbnail=False):
    obj = asset.object
    if obj.purged_at or asset.state == MediaAsset.State.PURGED:
        raise Http404
    if thumbnail and asset.kind != MediaAsset.Kind.IMAGE:
        raise Http404
    byte_range = None
    if request.headers.get("Range") and not thumbnail:
        try:
            byte_range = parse_range(request.headers["Range"], obj.size)
        except ValueError:
            return HttpResponse(
                status=416, headers={"Content-Range": f"bytes */{obj.size}"}
            )
    body = b""
    if request.method != "HEAD" or thumbnail:
        try:
            body = private_media_storage().read(obj, byte_range)
            if thumbnail:
                body = thumbnail_image(body)
        except (MediaStorageError, ImproperlyConfigured, OSError, ValueError):
            return HttpResponse(status=503)
    size = len(body) if thumbnail else obj.size
    if byte_range:
        size = byte_range[1] - byte_range[0] + 1
    response = HttpResponse(
        b"" if request.method == "HEAD" else body,
        content_type="image/png" if thumbnail else obj.content_type,
        status=206 if byte_range else 200,
        headers={"Content-Length": str(size), "X-Content-Type-Options": "nosniff"},
    )
    if not thumbnail:
        response["Accept-Ranges"] = "bytes"
    if byte_range:
        response["Content-Range"] = f"bytes {byte_range[0]}-{byte_range[1]}/{obj.size}"
    if request.method == "GET":
        update_usage(asset.id, size)
    return response


def can_view_admin_asset(request, asset):
    return allows_dialect(media_scope(request, "mediaasset"), asset.dialect_id)


@never_cache
@vary_on_headers("Authorization", "Cookie")
@api_view(["GET", "HEAD"])
@permission_classes([AllowAny])
def asset_content(request, asset_id):
    variant = request.query_params.get("variant")
    if variant in (None, ""):
        thumbnail = False
    elif variant == "thumb":
        thumbnail = True
    else:
        return HttpResponse(status=400)
    asset = (
        MediaAsset.objects.select_related("object")
        .filter(pk=asset_id, kind=MediaAsset.Kind.IMAGE)
        .first()
    )
    if (
        asset is None
        or asset.object.purged_at is not None
        or not scope_allows(request, asset.dialect_id)
    ):
        raise Http404
    owner = (
        request.user.is_authenticated
        and request.user.is_active
        and request.user.id == asset.owner_id
    )
    if asset.state == MediaAsset.State.ATTACHED:
        ids = asset.references.filter(kind=MediaReference.Kind.AVATAR).values(
            "target_id"
        )
        public = (
            get_user_model()
            .objects.filter(
                pk__in=ids, user_info__avatar=asset_url(asset.id), is_active=True
            )
            .exists()
        )
        if not public:
            public = can_view_illustration_asset(request, asset)
    else:
        public = False
    if not public and not (
        owner and (pending(asset) or asset.state == MediaAsset.State.RETAINED)
    ):
        raise Http404
    return deliver_asset(request, asset, thumbnail=thumbnail)


@never_cache
@vary_on_headers("Authorization", "Cookie")
@api_view(["GET", "HEAD"])
@permission_classes([IsAuthenticated])
def asset_preview(request, asset_id):
    asset = MediaAsset.objects.select_related("object").filter(pk=asset_id).first()
    if asset is None or not can_view_admin_asset(request, asset):
        raise Http404
    return deliver_asset(request, asset, thumbnail=asset.kind == MediaAsset.Kind.IMAGE)


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def asset_list(request):
    if not request.user.is_active:
        return Response(status=403)
    queryset = MediaAsset.objects.select_related("object").filter(owner=request.user)
    scope_ids = getattr(request, "station_scope_ids", None)
    if scope_ids is not None:
        queryset = queryset.filter(
            Q(dialect_id__in=scope_ids) | Q(dialect_id__isnull=True)
        )
    try:
        offset = max(0, int(request.query_params.get("offset", 0)))
    except ValueError:
        return Response({"detail": "offset 参数无效"}, status=400)
    if offset > 1_000_000:
        return Response({"detail": "offset 超出范围"}, status=400)
    rows = list(queryset.order_by("-created_at", "id")[offset : offset + 51])
    from .recording_media import media_url

    return Response(
        {
            "results": [
                {
                    "id": str(asset.id),
                    "url": (
                        media_url(asset.recording_media_id)
                        if asset.recording_media_id
                        else asset_url(asset.id)
                    ),
                    "kind": asset.kind,
                    "recording_media_id": asset.recording_media_id,
                    "state": asset.state,
                    "size": asset.object.size,
                    "created_at": asset.created_at,
                    "expires_at": asset.expires_at,
                    "quarantined_at": asset.quarantined_at,
                }
                for asset in rows[:50]
            ],
            "next_offset": offset + 50 if len(rows) > 50 else None,
        }
    )


@never_cache
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def asset_restore(request, asset_id):
    if not request.user.is_active:
        return Response(status=403)
    asset = MediaAsset.objects.filter(pk=asset_id, owner=request.user).first()
    if asset is None or not scope_allows(request, asset.dialect_id):
        raise Http404
    if not restore_asset(asset_id, owner_id=request.user.pk):
        return Response({"message": "该文件当前无法恢复"}, status=409)
    return Response({"id": str(asset_id)})
