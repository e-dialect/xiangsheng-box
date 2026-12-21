"""Small public projections for article references, independent of login state."""

from itertools import islice

from django.core.exceptions import ValidationError as InvalidURL
from django.core.validators import URLValidator
from django.db.models import F, OuterRef, Q, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from guantou.models import (
    Entry,
    EntrySense,
    EntryWriting,
    Recording,
    RecordingEntryLink,
)
from guantou.shared_serializers import DialectRefSerializer
from lexicon.atlas import available_public_audio
from lexicon.credits import public_note
from lexicon.presentation import public_evidenced_gloss
from lexicon.queries import public_records
from lexicon.reader import reader_entries
from siteconfig.stations import require_action, scoped

from .views import page, region


def _scope(request):
    require_action(request, "article_read", region(request).pk)
    return getattr(request, "station_scope_ids", None)


def _words(scope):
    # reader_entries also excludes hidden sole-owner editions and private
    # generated entries. Visibility alone is not an editorial decision.
    return (
        reader_entries(scope)
        .filter(status=Entry.Status.REVIEWED)
        .filter(
            Q(submission_media__isnull=True)
            | Q(submission_media__recording__in=available_public_audio(scope))
        )
    )


def _cards(scope):
    primary = EntryWriting.objects.filter(
        entry_id=OuterRef("pk"),
        relation_type=EntryWriting.RelationType.PRIMARY,
        status=EntryWriting.Status.REVIEWED,
        is_current=True,
    ).values("writing__text")
    return (
        _words(scope)
        .select_related("usage_dialect__parent__parent__parent")
        .annotate(display_writing=Subquery(primary[:1]))
    )


def _card(word):
    return {
        "id": word.pk,
        "visibility": word.visibility,
        "status": word.status,
        "display_writing": public_note(word.display_writing or ""),
        "usage_dialect": (
            DialectRefSerializer(word.usage_dialect).data
            if word.usage_dialect
            else None
        ),
    }


def _links(scope):
    # Re-evaluate the same predicate on playback, including consent, legacy
    # evidence visibility, storage availability and the current sense.
    return RecordingEntryLink.objects.filter(
        entry__in=_words(scope),
        recording__in=available_public_audio(scope).filter(
            recording_type=Recording.RecordingType.WORD
        ),
        role=RecordingEntryLink.Role.PRIMARY,
        is_current=True,
        status=RecordingEntryLink.Status.ACCEPTED,
    ).filter(
        Q(sense__isnull=True)
        | Q(sense__entry_id=F("entry_id"), sense__status=EntrySense.Status.REVIEWED)
    )


def _playable_links(scope, **filters):
    # Match recordings/playable: a legacy URL prefix alone is insufficient.
    validate_url = URLValidator(schemes=["http", "https"])
    links = (
        _links(scope)
        .filter(**filters)
        .select_related("recording")
        .only(
            "entry_id",
            "role",
            "status",
            "is_current",
            "recording__id",
            "recording__media_id",
            "recording__audio_url",
            "recording__visibility",
            "recording__status",
            "recording__recording_type",
        )
        .order_by("recording_id")
    )
    for link in links.iterator():
        if not link.recording.media_id:
            try:
                validate_url(link.recording.audio_url.strip())
            except InvalidURL:
                continue
        yield link


@never_cache
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def playable(request):
    scope = _scope(request)
    raw = request.query_params.get("ids", "").split(",", 50)
    if (
        len(request.query_params.getlist("ids")) != 1
        or len(raw) > 50
        or any(
            not (
                value.isascii()
                and value.isdecimal()
                and len(value) <= 19
                and 0 < int(value) < 2**63
            )
            for value in raw
        )
    ):
        raise ValidationError("请提供 1 至 50 个词条编号")
    ids = list(dict.fromkeys(map(int, raw)))
    matched = {link.entry_id for link in _playable_links(scope, entry_id__in=ids)}
    return Response({"ids": [pk for pk in ids if pk in matched]})


def _link(link):
    return {
        "role": link.role,
        "status": link.status,
        "is_current": link.is_current,
    }


@never_cache
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def words(request):
    rows = _cards(_scope(request))
    term = request.query_params.get("search", "").strip()
    if len(term) > 40:
        raise ValidationError("检索词太长")
    if term:
        rows = rows.filter(display_writing__icontains=term)
    return page(request, rows.order_by("display_writing", "pk"), _card)


@never_cache
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def word(request, pk):
    if not 0 < pk < 2**63:
        raise Http404
    scope = _scope(request)
    row = get_object_or_404(_cards(scope), pk=pk)
    records = scoped(public_records(scope), "edition__scope_id").filter(entry_id=pk)
    summary = public_evidenced_gloss(row.summary, records.select_related("evidence"))
    links = islice(_playable_links(scope, entry_id=pk), 16)
    return Response(
        {
            **_card(row),
            "summary": public_note(summary),
            "public_recordings": [
                {
                    "id": link.recording_id,
                    "entry_links": [{**_link(link), "entry_id": pk}],
                }
                for link in links
            ],
        }
    )


@never_cache
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def clip(request, pk):
    if not 0 < pk < 2**63:
        raise Http404
    link = next(_playable_links(_scope(request), recording_id=pk), None)
    if link is None:
        raise Http404
    row = link.recording
    return Response(
        {
            "id": row.pk,
            "visibility": row.visibility,
            "status": row.status,
            "recording_type": row.recording_type,
            "entry_links": [{**_link(link), "entry": {"id": link.entry_id}}],
            **(
                {"media_id": str(row.media_id)}
                if row.media_id
                else {"audio_url": row.audio_url.strip()}
            ),
        }
    )
