"""Personal feedback on an actual clip. Never used by the dictionary index."""

import re

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils.crypto import salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView

from siteconfig.stations import require_action
from user.models import UserInfo
from .dialect_profiles_v2 import public_taxonomy_v2
from .models import Entry, RecordingEntryLink, UsageSignal, UsageSignalGroup
from .shared_serializers import DialectRefSerializer

Kind = UsageSignal.Kind
Decision = UsageSignalGroup.Decision
PUBLIC_MIN = 3
DISPUTE_MIN = 5
MAX_BATCH = 50
MAX_ID = 2**63 - 1


def public_links(scope):
    # Import at call time: the lexicon reader also depends on the core viewsets.
    from lexicon.atlas import available_public_audio
    from lexicon.reader import reader_entries

    return (
        RecordingEntryLink.objects.filter(
            recording__in=available_public_audio(scope),
            entry__in=reader_entries(scope).filter(status=Entry.Status.REVIEWED),
            is_current=True,
            status=RecordingEntryLink.Status.ACCEPTED,
            role=RecordingEntryLink.Role.PRIMARY,
        )
        .filter(Q(sense__isnull=True) | Q(sense__entry_id=F("entry_id")))
        .order_by()
    )


def public_area(dialect):
    """Never read a recording place. Collapse localities under a known micro-area."""
    node = dialect
    seen = set()
    while node and node.pk not in seen:
        seen.add(node.pk)
        if public_taxonomy_v2(node.external_refs).get("level") == "micro":
            return node
        node = node.parent
    return dialect


def active_signals(scope):
    rows = UsageSignal.objects.filter(
        link__in=public_links(scope),
        group__entry_id=F("link__entry_id"),
        user__is_active=True,
        dialect_id=F("user__user_info__primary_dialect_id"),
    )
    if scope is not None:
        rows = rows.filter(group__area_id__in=scope, dialect_id__in=scope)
    return rows


def review_revisions(groups, scope):
    """Bind the form to the effective evidence, not just the distinct headcount.

    Include changes outside the signal API (primary accent, publication, relinks).
    Stream one ordered query for the whole page. No voter IDs leave the server.
    """
    digests = {}
    for group in groups:
        state = (
            group.pk,
            group.entry_id,
            group.area_id,
            group.evidence_version,
            str(group.decision),
            group.reviewed_by_id,
            group.reviewed_at,
        )
        digests[group.pk] = salted_hmac(
            "guantou.usage-signal-review", repr(state), algorithm="sha256"
        )
    if not digests:
        return {}
    evidence = (
        active_signals(scope)
        .filter(group_id__in=digests)
        .order_by("group_id", "pk")
        .values_list(
            "group_id",
            "pk",
            "user_id",
            "dialect_id",
            "link_id",
            "link__recording_id",
            "kind",
            "updated_at",
        )
    )
    for row in evidence.iterator():
        digests[row[0]].update(repr(row).encode())
    return {pk: digest.hexdigest() for pk, digest in digests.items()}


def advance_signal_groups(existing, target=None):
    """Advance both sides of a transfer within the vote transaction.

    The caller already holds the voter's profile lock. Always lock in PK order
    so concurrent transfers in opposite directions cannot deadlock. Count edits
    even when a vote changes back within the same clock tick.
    """
    ids = set(existing.values_list("group_id", flat=True))
    if target is not None:
        ids.add(target.pk)
    locked = list(
        UsageSignalGroup.objects.select_for_update()
        .filter(pk__in=ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    if locked:
        UsageSignalGroup.objects.filter(pk__in=locked).update(
            evidence_version=F("evidence_version") + 1
        )


def signal_totals(scope, *, entry_ids=None):
    """One person per entry/area, even across clips. Any dissent takes priority."""
    groups = UsageSignalGroup.objects.filter(signals__in=active_signals(scope))
    if entry_ids is not None:
        groups = groups.filter(entry_id__in=entry_ids)
    return groups.annotate(
        total=Count("signals__user_id", distinct=True),
        dissent=Count(
            "signals__user_id",
            distinct=True,
            filter=Q(signals__kind__in=(Kind.SOUND, Kind.WORD)),
        ),
    ).annotate(agree=F("total") - F("dissent"))


def disputed():
    return Q(total__gte=DISPUTE_MIN, total__lte=4 * F("dissent"))


def confirmed():
    return Q(decision=Decision.OPEN, agree__gte=PUBLIC_MIN) & ~disputed()


def public_agreement(groups):
    return groups.filter(confirmed())


def public_regions(groups):
    visible = groups.filter(
        confirmed()
        | Q(
            decision=Decision.COEXIST,
            total__gte=DISPUTE_MIN,
            dissent__gt=0,
            agree__gt=0,
        )
        | Q(
            decision__in=(Decision.SUBREGIONS, Decision.AUDIO),
            total__gte=DISPUTE_MIN,
            dissent__gt=0,
        )
    )
    return visible.select_related("area" + "__parent" * 5).order_by(
        "area__sort_order", "area_id"
    )


def _entry_rows(scope, entry_ids, user):
    rows = {}
    regions = {}

    def row(pk):
        return rows.setdefault(pk, {"entry_id": pk, "regions": [], "mine": []})

    for group in public_regions(signal_totals(scope, entry_ids=entry_ids)):
        if group.decision in (Decision.SUBREGIONS, Decision.AUDIO):
            # A call for recordings is not an attestation. Never expose the
            # distribution, exact voter accents or links to individual votes.
            row(group.entry_id).setdefault("requests", []).append(
                {
                    "dialect": {"id": group.area_id, "name": group.area.name},
                    "kind": group.decision,
                }
            )
            continue
        if group.area_id not in regions:
            regions[group.area_id] = DialectRefSerializer(group.area).data
        row(group.entry_id)["regions"].append(
            {
                "dialect": regions[group.area_id],
                "status": (
                    "coexist" if group.decision == Decision.COEXIST else Kind.SAME
                ),
            }
        )
    if user.is_authenticated:
        own = (
            active_signals(scope)
            .filter(user=user, link__entry_id__in=entry_ids)
            .values_list("link__entry_id", "link__recording_id", "dialect_id", "kind")
            .order_by("-updated_at", "-id")
        )
        for pk, recording_id, dialect_id, kind in own:
            row(pk)["mine"].append(
                {"recording_id": recording_id, "dialect_id": dialect_id, "kind": kind}
            )
    return list(rows.values())


def _clip_row(entry_id, recording_id):
    return {
        "recording_id": recording_id,
        "entry_id": entry_id,
        "mine": None,
        "public_count": 0,
    }


def _clip_rows(scope, links, user):
    # Counts never combine two sub-threshold regions or multiple recordings.
    rows = {
        pk: _clip_row(entry, clip)
        for pk, entry, clip in links.values_list("pk", "entry_id", "recording_id")
    }
    if not rows:
        return []
    signals = active_signals(scope).filter(link_id__in=rows)
    entries = {row["entry_id"] for row in rows.values()}
    groups = public_agreement(signal_totals(scope, entry_ids=entries))
    counts = (
        signals.filter(group__in=groups, kind=Kind.SAME)
        .values("link_id", "group_id")
        .annotate(n=Count("user_id", distinct=True))
        .filter(n__gte=PUBLIC_MIN)
    )
    for count in counts:
        rows[count["link_id"]]["public_count"] += count["n"]
    if user.is_authenticated:
        for pk, kind, dialect_id in signals.filter(user=user).values_list(
            "link_id", "kind", "dialect_id"
        ):
            rows[pk]["mine"] = {"kind": kind, "dialect_id": dialect_id}
    return list(rows.values())


def _ids(params):
    keys = [key for key in ("recording_ids", "entry_ids") if key in params]
    if len(keys) != 1 or len(params.getlist(keys[0])) != 1:
        raise ValidationError("请指定一组录音或词条编号")
    values = params[keys[0]].split(",")
    if len(values) > MAX_BATCH or any(
        not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) > MAX_ID
        for value in values
    ):
        raise ValidationError("编号无效或一次查询过多")
    return keys[0], {int(value) for value in values}


class SignalWrite(serializers.Serializer):
    recording_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    entry_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    dialect_id = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)
    kind = serializers.ChoiceField(choices=[*Kind.values, "withdraw"])


@method_decorator(never_cache, name="dispatch")
class UsageSignalView(APIView):
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get(self, request):
        key, ids = _ids(request.query_params)
        scope = getattr(request, "station_scope_ids", None)
        if key == "entry_ids":
            return Response({"results": _entry_rows(scope, ids, request.user)})
        primary = None
        if request.user.is_authenticated:
            profile = (
                UserInfo.objects.select_related("primary_dialect")
                .filter(pk=request.user.pk)
                .first()
            )
            if profile and profile.primary_dialect_id:
                primary = DialectRefSerializer(profile.primary_dialect).data
        links = public_links(scope).filter(recording_id__in=ids)
        return Response(
            {
                "primary_dialect": primary,
                "results": _clip_rows(scope, links, request.user),
            }
        )

    @transaction.atomic
    def post(self, request):
        form = SignalWrite(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        entry_id, recording_id = data["entry_id"], data["recording_id"]
        scope = getattr(request, "station_scope_ids", None)
        profile = (
            UserInfo.objects.select_for_update().filter(pk=request.user.pk).first()
        )
        links = public_links(scope).filter(entry_id=entry_id, recording_id=recording_id)
        if data["kind"] == "withdraw":
            # Withdrawing one's own feedback still works after a link, preference,
            # station permission or the recording's publication status changes.
            existing = UsageSignal.objects.filter(
                user=request.user,
                link__recording_id=recording_id,
                link__entry_id=entry_id,
            )
            advance_signal_groups(existing)
            existing.delete()
        else:
            if (
                not profile
                or not profile.primary_dialect_id
                or profile.primary_dialect_id != data.get("dialect_id")
            ):
                raise ValidationError({"dialect_id": "请先确认当前主方言"})
            link = links.select_related("entry", "recording").first()
            if link is None:
                raise NotFound("这段录音暂不能确认")
            area = public_area(profile.primary_dialect)
            for dialect_id in {
                link.entry.usage_dialect_id,
                link.recording.usage_dialect_id,
                profile.primary_dialect_id,
                area.pk,
            }:
                require_action(request, "usage_attestation", dialect_id)
            group, _ = UsageSignalGroup.objects.get_or_create(
                entry_id=entry_id, area=area
            )
            advance_signal_groups(
                UsageSignal.objects.filter(link=link, user=request.user), group
            )
            UsageSignal.objects.update_or_create(
                link=link,
                user=request.user,
                defaults={
                    "group": group,
                    "dialect_id": profile.primary_dialect_id,
                    "kind": data["kind"],
                },
            )
        rows = _clip_rows(scope, links, request.user)
        return Response(rows[0] if rows else _clip_row(entry_id, recording_id))
