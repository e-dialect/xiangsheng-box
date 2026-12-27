"""Scoped, aggregate-only moderation for listening feedback."""

from urllib.parse import urlencode

from django.contrib import admin, messages
from django.core.paginator import Paginator
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.core.exceptions import PermissionDenied
from django.db import OperationalError, transaction
from django.utils.html import format_html_join

from .models import Recording, UsageSignalGroup
from .review_transactions import sqlite_write_conflict
from .usage_signals import Decision, review_revisions
from .usage_signal_review import (
    ReviewQueue,
    RevisionConflict,
    accent_counts,
    decide,
    review_scope,
    review_target,
)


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
        return self.target_rows(request, {})

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj:
            obj.local_signals = ReviewQueue(request).signals.filter(group=obj)
        return obj

    def target_rows(self, request, target):
        return ReviewQueue(request).rows(target)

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
        rows = accent_counts(obj.local_signals)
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
                if not sqlite_write_conflict(exc):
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
        queue = ReviewQueue(request)
        rows = queue.listing(target, closed)
        page = Paginator(rows, 12).get_page(request.GET.get("page"))
        revisions = review_revisions(page, queue.station)
        for row in page:
            row.form_revision = revisions[row.pk]
            row.local_signals = queue.signals.filter(group=row)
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

    def decide(self, request):
        raw = request.POST.get("group_id", "")
        if not (
            raw.isascii()
            and raw.isdecimal()
            and len(raw) <= 19
            and 0 < int(raw) < 2**63
        ):
            raise PermissionDenied
        try:
            group = decide(
                request,
                group_id=int(raw),
                decision=request.POST.get("decision"),
                revision=request.POST.get("revision", ""),
                audit=self.log_change,
            )
        except RevisionConflict:
            return "反馈有变化，请重新核对。", messages.WARNING
        if group:
            return f"已处理 · {group.get_decision_display()}", messages.SUCCESS
