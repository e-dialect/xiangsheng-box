"""Shared regional scope and transaction for both signal moderation surfaces."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from siteconfig.capabilities import resolved_remote_capabilities
from siteconfig.models import SiteSettings
from siteconfig.stations import role_ids

from .models import UsageSignalGroup
from .usage_signals import (
    Decision,
    Kind,
    active_signals,
    disputed,
    review_revisions,
    signal_totals,
)
from .v2_permissions import regional_curator_scope_ids


def review_scope(request, *, staff_only=True):
    user = request.user
    if not user.is_active or (staff_only and not user.is_staff):
        return set()
    capabilities = (
        SiteSettings.objects.filter(pk=1)
        .values_list("remote_capabilities", flat=True)
        .first()
    )
    if not resolved_remote_capabilities(capabilities)["curation_workbench"]:
        return set()
    station = getattr(request, "station_scope_ids", None)
    if user.is_superuser:
        return station
    allowed = regional_curator_scope_ids(user) | role_ids(user, "manager")
    return allowed if station is None else allowed.intersection(station)


def review_target(request):
    """Only a positive entry or recording ID may narrow the review queue."""
    fields = [key for key in ("entry_id", "recording_id") if key in request.GET]
    if not fields:
        return {}
    key = fields[0]
    value = request.GET[key]
    if (
        len(fields) != 1
        or len(request.GET.getlist(key)) != 1
        or not value.isascii()
        or not value.isdecimal()
        or len(value) > 19
        or not 0 < int(value) < 2**63
    ):
        raise PermissionDenied
    return {key: int(value)}


class RevisionConflict(Exception):
    """A fresh read and a new human decision are required."""


def accent_counts(signals):
    return (
        signals.values("group_id", "dialect_id", "dialect__name")
        .annotate(
            people=Count("user_id", distinct=True),
            dissenters=Count(
                "user_id", distinct=True, filter=Q(kind__in=(Kind.SOUND, Kind.WORD))
            ),
        )
        .order_by("group_id", "dialect__name", "dialect_id")
    )


class ReviewQueue:
    def __init__(self, request, *, staff_only=True):
        self.scope = review_scope(request, staff_only=staff_only)
        self.station = getattr(request, "station_scope_ids", None)
        self.signals = active_signals(self.station)
        if self.scope is not None:
            self.signals = self.signals.filter(dialect_id__in=self.scope)

    def rows(self, target):
        rows = signal_totals(self.station)
        if self.scope is not None:
            # A moved dialect can leave old signals in a group. Never expose
            # or decide a partial aggregate on behalf of the other region.
            foreign = active_signals(self.station).exclude(dialect_id__in=self.scope)
            rows = rows.filter(area_id__in=self.scope).exclude(
                pk__in=foreign.values("group_id")
            )
        if "entry_id" in target:
            rows = rows.filter(entry_id=target["entry_id"])
        if "recording_id" in target:
            clips = self.signals.filter(link__recording_id=target["recording_id"])
            rows = rows.filter(pk__in=clips.values("group_id"))
        return (
            rows.filter(disputed() | ~Q(decision=Decision.OPEN))
            .select_related("area", "entry")
            .order_by("decision", "-dissent", "pk")
        )

    def listing(self, target, closed):
        rows = self.rows(target)
        return (
            rows.exclude(decision=Decision.OPEN)
            if closed
            else rows.filter(decision=Decision.OPEN)
        )


@transaction.atomic
def decide(request, *, group_id, decision, revision, audit, staff_only=True):
    if decision not in Decision.values:
        raise PermissionDenied
    queue = ReviewQueue(request, staff_only=staff_only)
    groups = queue.rows(review_target(request))
    locked = (
        UsageSignalGroup.objects.select_for_update()
        .filter(pk=group_id, pk__in=groups.order_by().values("pk"))
        .first()
    )
    group = groups.filter(pk=locked.pk).first() if locked else None
    if group is None:
        raise PermissionDenied
    current = review_revisions([group], queue.station)
    if not constant_time_compare(revision, current[group.pk]):
        raise RevisionConflict
    if group.decision == decision:
        return None
    previous = group.get_decision_display()
    group.decision = decision
    group.reviewed_by = request.user
    group.reviewed_at = timezone.now()
    group.evidence_version += 1
    group.save(
        update_fields=["decision", "reviewed_by", "reviewed_at", "evidence_version"]
    )
    audit(request, group, f"{previous} → {group.get_decision_display()}")
    return group
