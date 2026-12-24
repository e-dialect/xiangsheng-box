"""Owner-only, per-media purpose decisions. No implicit opt-in on new audio."""

from django.conf import settings
from django.db.models import F
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from guantou.models import Recording
from siteconfig.stations import scoped
from .models import RecordingPurposeEvent

VERSION = "recording-purposes-v1"
OPTIONAL = ("research", "training", "commercial", "derivatives", "synthesis")
# An environment switch alone cannot enable these while governance is pending.
REVIEWABLE = {"research", "training"}


def record_decision(recording, user, operation, purposes=()):
    return RecordingPurposeEvent.objects.create(
        recording=recording,
        actor=user,
        operation=operation,
        version=VERSION,
        purposes=sorted(purposes),
        speaker_source=recording.speaker_consent_source,
        media_ref=str(recording.media_id or ""),
        public_version=recording.publication_consent,
    )


def _offered(recording):
    if (
        not recording.media_id
        or recording.status == Recording.Status.WITHDRAWN
        or recording.speaker_consent_source != Recording.SpeakerConsent.SELF
        or recording.publication_consent != "public-display-v1"
    ):
        return set()
    return REVIEWABLE.intersection(settings.RECORDING_OPTIONAL_PURPOSES)


def receipt(recording):
    last = recording.purpose_events.order_by("-pk").first()
    current = bool(
        last
        and last.version == VERSION
        and last.media_ref == str(recording.media_id or "")
        and last.speaker_source == recording.speaker_consent_source
        and last.actor_id == recording.recorder_id
        and last.public_version == recording.publication_consent
    )
    offered = _offered(recording)
    selected = set(last.purposes) if current else set()
    return {
        "version": VERSION,
        "revision": last.pk if last else 0,
        "offered": sorted(offered),
        "selected": sorted(selected),
        "effective": (
            sorted(selected & offered)
            if recording.visibility and recording.status == Recording.Status.PUBLISHED
            else []
        ),
        "needs_review": bool(last and not current and last.purposes),
    }


def require_recording_purpose(recording_id, purpose):
    """Check again before each new optional use. Never reuse an old receipt."""
    recording = get_object_or_404(scoped(Recording.objects.all()), pk=recording_id)
    if purpose not in OPTIONAL or purpose not in receipt(recording)["effective"]:
        raise PermissionDenied("当前录音未开放该用途")
    return recording


def change_purposes(request, pk):
    data = request.data
    if not isinstance(data, dict) or set(data) != {"version", "revision", "selected"}:
        raise ValidationError("请提交完整的用途选择")
    selected = data["selected"]
    if (
        not isinstance(selected, list)
        or len(selected) > len(OPTIONAL)
        or not all(isinstance(item, str) and item in OPTIONAL for item in selected)
        or len(set(selected)) != len(selected)
        or type(data["revision"]) is not int
    ):
        raise ValidationError("无效的用途选择")
    owned = scoped(
        Recording.objects.filter(pk=pk, recorder=request.user, media__isnull=False)
    )
    # Acquire the write lock before reading an event revision, including SQLite.
    owned.update(publication_consent=F("publication_consent"))
    recording = get_object_or_404(owned)
    prior = receipt(recording)
    if data["version"] != VERSION or data["revision"] != prior["revision"]:
        return Response({"detail": "授权或说明已变化，请刷新后重新确认"}, status=409)
    if recording.status == Recording.Status.WITHDRAWN or not set(selected).issubset(
        set(prior["offered"]) | (REVIEWABLE & set(prior["selected"]))
    ):
        raise PermissionDenied("用途尚未开放或发声人未独立授权")
    record_decision(
        recording, request.user, "select" if selected else "decline", selected
    )
    return Response(receipt(recording), headers={"Cache-Control": "private, no-store"})
