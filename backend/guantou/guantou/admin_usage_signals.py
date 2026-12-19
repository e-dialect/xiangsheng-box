"""Scoped, aggregate-only moderation for listening feedback."""

import sqlite3
from urllib.parse import urlencode

from django.contrib import admin, messages
from django.core.paginator import Paginator
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from siteconfig.models import SiteSettings
from siteconfig.capabilities import resolved_remote_capabilities
from django.core.exceptions import PermissionDenied
from django.db import OperationalError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.html import format_html_join

from siteconfig.stations import role_ids
from .models import Recording, UsageSignalGroup
from .usage_signals import (
    Decision,
    Kind,
    active_signals,
    disputed,
    review_revisions,
    signal_totals,
)
from .v2_permissions import regional_curator_scope_ids


def review_scope(request):
    user = request.user
    if not user.is_active or not user.is_staff:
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


@admin.register(UsageSignalGroup)
class SignalGroupAdmin(admin.ModelAdmin):
    actions = None
    fields = readonly_fields = (
        "word",
        "area",
        "agreement",
        "objections",
        "breakdown",
        "players",
        "decision",
        "reviewed_at",
    )

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        scope = review_scope(request)
        return scope is None or (bool(scope) and (obj is None or obj.area_id in scope))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        scope = review_scope(request)
        rows = signal_totals(getattr(request, "station_scope_ids", None))
        if scope is not None:
            rows = rows.filter(area_id__in=scope)
        return (
            rows.filter(disputed() | ~Q(decision=Decision.OPEN))
            .select_related("area", "entry")
            .order_by("decision", "-dissent", "pk")
        )

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj:
            signals = active_signals(getattr(request, "station_scope_ids", None))
            scope = review_scope(request)
            if scope is not None:
                signals = signals.filter(dialect_id__in=scope)
            obj.local_signals = signals.filter(group=obj)
        return obj

    def target_rows(self, request, target):
        rows = self.get_queryset(request)
        if "entry_id" in target:
            return rows.filter(entry_id=target["entry_id"])
        if "recording_id" in target:
            # Only a clip the reviewer can actually see in this queue may
            # identify a group. Keep the aggregate over the whole group.
            signals = active_signals(getattr(request, "station_scope_ids", None))
            scope = review_scope(request)
            if scope is not None:
                signals = signals.filter(dialect_id__in=scope)
            return rows.filter(
                pk__in=signals.filter(link__recording_id=target["recording_id"]).values(
                    "group_id"
                )
            )
        return rows

    @admin.display(description="对应词条")
    def word(self, obj):
        return str(obj.entry)

    @admin.display(description="同词同音", ordering="agree")
    def agreement(self, obj):
        return obj.agree

    @admin.display(description="有不同说法", ordering="dissent")
    def objections(self, obj):
        return obj.dissent

    @admin.display(description="按主口音核对")
    def breakdown(self, obj):
        # Report self-selected accents, never places of recording or account data.
        rows = (
            obj.local_signals.values("dialect_id", "dialect__name")
            .annotate(
                people=Count("user_id", distinct=True),
                dissenters=Count(
                    "user_id", distinct=True, filter=Q(kind__in=(Kind.SOUND, Kind.WORD))
                ),
            )
            .order_by("dialect__name", "dialect_id")
        )
        return format_html_join(
            "",
            "<div>{} · 同音 {} 人 · 异读或异词 {} 人</div>",
            (
                (
                    row["dialect__name"],
                    row["people"] - row["dissenters"],
                    row["dissenters"],
                )
                for row in rows
            ),
        )

    @admin.display(description="对应公开录音")
    def players(self, obj):
        clips = Recording.objects.filter(
            pk__in=obj.local_signals.values("link__recording_id")
        ).defer("metadata")
        player = self.admin_site.get_model_admin(Recording).player
        return format_html_join(
            "", "<div>录音 {}　{}</div>", ((clip.pk, player(clip)) for clip in clips)
        )

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        if request.method == "POST":
            try:
                feedback = self.decide(request)
            except OperationalError as exc:
                # SQLite has no row locks. A concurrent writer can invalidate
                # the read snapshot as we try to write. The transaction (including
                # the audit record) has rolled back. Never replay the decision.
                code = getattr(exc.__cause__, "sqlite_errorcode", 0) or 0
                if (code & 0xFF) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                feedback = ("反馈正被更新，请重新核对。", messages.WARNING)
            if feedback:
                self.message_user(request, *feedback)
            url = reverse("admin:guantou_usagesignalgroup_changelist")
            target = review_target(request)
            return redirect(url + ("?" + urlencode(target) if target else ""))
        return self.review_page(request)

    @transaction.atomic
    def review_page(self, request):
        closed = request.GET.get("closed") == "1"
        target = review_target(request)
        rows = self.target_rows(request, target)
        rows = (
            rows.exclude(decision=Decision.OPEN)
            if closed
            else rows.filter(decision=Decision.OPEN)
        )
        page = Paginator(rows, 12).get_page(request.GET.get("page"))
        scope = review_scope(request)
        station = getattr(request, "station_scope_ids", None)
        signals = active_signals(station)
        if scope is not None:
            signals = signals.filter(dialect_id__in=scope)
        # Freeze the posted value here, not during deferred template rendering.
        revisions = review_revisions(page, station)
        for row in page:
            row.form_revision = revisions[row.pk]
            row.local_signals = signals.filter(group=row)
            row.accents = self.breakdown(row)
            row.clips = self.players(row)
        return TemplateResponse(
            request,
            "admin/guantou/usage_signals.html",
            {
                **self.admin_site.each_context(request),
                "title": "乡音反馈分歧",
                "page": page,
                "closed": closed,
                "target": urlencode(target),
                "decisions": [item for item in Decision if item != Decision.OPEN],
            },
        )

    @transaction.atomic
    def decide(self, request):
        raw = request.POST.get("group_id", "")
        decision = request.POST.get("decision")
        if not (
            raw.isascii()
            and raw.isdecimal()
            and len(raw) <= 19
            and int(raw) < 2**63
            and decision in Decision.values
        ):
            raise PermissionDenied
        # Lock the group rather than an aggregate query. Re-check eligibility
        # inside the transaction. One click only ever affects one dispute.
        groups = self.target_rows(request, review_target(request))
        locked = (
            UsageSignalGroup.objects.select_for_update()
            .filter(pk=int(raw), pk__in=groups.order_by().values("pk"))
            .first()
        )
        group = groups.filter(pk=locked.pk).first() if locked else None
        if group is None:
            raise PermissionDenied
        current = review_revisions([group], getattr(request, "station_scope_ids", None))
        if request.POST.get("revision") != current[group.pk]:
            return "反馈有变化，请重新核对。", messages.WARNING
        if group.decision != decision:
            previous = group.get_decision_display()
            group.decision = decision
            group.reviewed_by = request.user
            group.reviewed_at = timezone.now()
            group.evidence_version += 1
            group.save(
                update_fields=[
                    "decision",
                    "reviewed_by",
                    "reviewed_at",
                    "evidence_version",
                ]
            )
            self.log_change(
                request, group, f"{previous} → {group.get_decision_display()}"
            )
            return f"已处理 · {group.get_decision_display()}", messages.SUCCESS
