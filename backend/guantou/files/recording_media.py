"""Private until approved. Playback always checks the current access decision."""

from uuid import UUID

from django.conf import settings
from django.http import HttpResponse, Http404
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import ValidationError

from guantou.models import Recording, RecordingMedia
from guantou.v2_permissions import can_curate_recording

from .asset_views import deliver_asset
from .assets import pending, scope_allows
from .models import MediaAsset


def media_url(asset_id):
    base = settings.PUBLIC_BACKEND_URL.rstrip("/")
    return base + reverse("recording-media", args=[asset_id])


def recording_url_id(url):
    if not isinstance(url, str):
        return None
    try:
        asset_id = UUID(url.rstrip("/").rsplit("/", 1)[-1])
    except ValueError:
        return None
    return asset_id if url == media_url(asset_id) else None


def submission_asset(url, owner):
    asset_id = recording_url_id(url)
    if asset_id:
        asset = (
            RecordingMedia.objects.select_for_update()
            .defer("content")
            .filter(pk=asset_id, owner=owner)
            .first()
        )
        if asset and not Recording.objects.filter(media_id=asset_id).exists():
            managed = (
                MediaAsset.objects.select_for_update()
                .filter(recording_media_id=asset_id)
                .first()
            )
            if managed is None or pending(managed):
                return asset
    raise ValidationError({"audio_url": "请选择本人新上传、尚未投稿的录音"})


@never_cache
@vary_on_headers("Authorization", "Cookie")
@api_view(["GET", "HEAD"])
@permission_classes([AllowAny])
def recording_media(request, asset_id):
    asset = RecordingMedia.objects.defer("content").filter(id=asset_id).first()
    if asset is None:
        raise Http404
    recording = (
        Recording.objects.filter(media_id=asset_id)
        .select_related("usage_dialect")
        .first()
    )
    managed = (
        MediaAsset.objects.select_related("object")
        .filter(recording_media_id=asset_id)
        .first()
    )
    if recording is None:
        allowed = (
            request.user.is_authenticated
            and request.user.is_active
            and asset.owner_id == request.user.id
        )
        if managed is not None:
            allowed = allowed and (
                pending(managed) or managed.state == MediaAsset.State.RETAINED
            )
    else:
        if not scope_allows(request, recording.usage_dialect_id):
            raise Http404
        allowed = recording.visibility or (
            request.user.is_authenticated
            and request.user.is_active
            and can_curate_recording(request.user, recording)
        )
    if not allowed:
        raise Http404
    if managed is not None:
        if managed.state in {MediaAsset.State.QUARANTINED, MediaAsset.State.PURGED}:
            raise Http404
        return deliver_asset(request, managed)
    response = HttpResponse(
        asset.content if request.method != "HEAD" else b"", content_type="audio/mpeg"
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
