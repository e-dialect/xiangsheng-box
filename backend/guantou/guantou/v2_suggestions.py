"""Authenticated, station-scoped proposals. Never include them in public entry DTOs."""

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.db import OperationalError
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import APIException, NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lexicon.models import RegisterSuggestion
from siteconfig.capabilities import resolved_remote_capabilities
from siteconfig.models import SiteSettings
from .entry_suggestions import public_entry_prefetch, public_value, submit_suggestion
from .pronunciation_register import _reading, _primary_writings
from .models import Entry, EntrySuggestion, PronunciationVariant
from .register_review import review_suggestion
from .review_transactions import sqlite_write_conflict
from .suggestion_review import (
    matching_register_targets,
    review_entry,
    station_suggestion_history,
)
from .v2_permissions import regional_curator_scope_ids
from .v2_views import CurationActionViewSet, visible_entries_for_user


class Conflict(APIException):
    status_code = 409
    default_detail = "内容已变化，请刷新后核对"


class ReviewInput(serializers.Serializer):
    status = serializers.ChoiceField(choices=["accepted", "returned"])
    reason = serializers.CharField(max_length=1000)


class EntryHistoryQuery(serializers.Serializer):
    entry_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False
    )


class RelatedEntryActions(CurationActionViewSet):
    """An optional list filter, applied *after* the usual history ACL."""

    def get_queryset(self):
        rows = station_suggestion_history(super().get_queryset(), self.request)
        if self.action != "list" or "entry_id" not in self.request.query_params:
            return rows
        query = EntryHistoryQuery(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        pk = query.validated_data["entry_id"]
        if not visible_entries_for_user(self.request.user).filter(pk=pk).exists():
            return rows.none()
        return rows.filter(
            Q(target_type="entry", target_id=pk)
            | Q(
                target_type="pronunciation",
                action_type="review",
                target_id__in=PronunciationVariant.objects.filter(entry_id=pk).values(
                    "pk"
                ),
                before_snapshot__entry_id=pk,
                after_snapshot__entry_id=pk,
                after_snapshot__suggestion_kind="register",
            )
        )


class QueueInput(EntryHistoryQuery):
    kind = serializers.ChoiceField(choices=["entry", "register"], default="entry")
    page = serializers.IntegerField(min_value=1, max_value=2**31 - 1, default=1)


def visible_entries():
    return visible_entries_for_user(None).exclude(status=Entry.Status.REDIRECTED)


def suggestion_scope(request):
    site = SiteSettings.objects.filter(pk=1).first()
    if (
        not request.user.is_active
        or not resolved_remote_capabilities(site.remote_capabilities if site else {})[
            "curation_workbench"
        ]
    ):
        raise PermissionDenied()
    scope = getattr(request, "station_scope_ids", None)
    if not request.user.is_superuser:
        regions = regional_curator_scope_ids(request.user)
        scope = regions if scope is None else regions.intersection(scope)
        if not scope:
            raise PermissionDenied()
    return scope


def reviewable(request, kind):
    scope = suggestion_scope(request)
    if kind == "register":
        rows = matching_register_targets(
            RegisterSuggestion.objects.filter(variant__entry__in=visible_entries())
        ).select_related("variant__dialect")
        if scope is not None:
            rows = rows.filter(
                variant__dialect_id__in=scope, reading__dialect_id__in=list(scope)
            )
        return rows
    rows = EntrySuggestion.objects.filter(entry__in=visible_entries()).select_related(
        "dialect", "entry"
    )
    if scope is not None:
        rows = rows.filter(dialect_id__in=scope, entry__usage_dialect_id__in=scope)
    return rows


def card(row, writings):
    if isinstance(row, RegisterSuggestion):
        return {
            "id": row.pk,
            "entry_id": row.variant.entry_id,
            "dialect": row.variant.dialect.name,
            "writing": row.writing,
            "units": row.units,
            "version_changed": (
                row.variant.status != "reviewed"
                or _reading(row.variant) != row.reading
                or writings.get(row.variant.entry_id) != row.writing
            ),
            "explanation": row.reason,
            "sound": row.reading.get("plan_romanization")
            or row.reading.get("base_romanization")
            or row.reading.get("ipa", ""),
        }
    writing = public_value(row.entry, EntrySuggestion.Field.WRITING, prefetched=True)
    original = (
        writing
        if row.field == EntrySuggestion.Field.WRITING
        else public_value(row.entry, row.field, prefetched=True)
    )
    return {
        "id": row.pk,
        "entry_id": row.entry_id,
        "writing": writing,
        "dialect": row.dialect.name,
        "field": row.field,
        "original_value": row.original_value,
        "proposed_value": row.proposed_value,
        "explanation": row.explanation,
        "source": row.source,
        "version_changed": (
            row.entry_version != row.entry.updated_at or original != row.original_value
        ),
    }


@method_decorator(never_cache, name="dispatch")
class PrivateView(APIView):
    permission_classes = [IsAuthenticated]

    def handle_exception(self, exc):
        if isinstance(exc, OperationalError) and sqlite_write_conflict(exc):
            exc = Conflict()
        elif isinstance(exc, ObjectDoesNotExist):
            exc = NotFound()
        elif isinstance(exc, ValidationError):
            exc = Conflict(exc.messages[0])
        return super().handle_exception(exc)


class EntrySuggestions(PrivateView):
    def get(self, request, entry_id):
        if entry_id > 2**63 - 1:
            raise NotFound()
        entry = get_object_or_404(visible_entries(), pk=entry_id)
        rows = EntrySuggestion.objects.filter(entry=entry, contributor=request.user)
        scope = getattr(request, "station_scope_ids", None)
        if scope is not None:
            rows = rows.filter(dialect_id__in=scope)
        return Response(
            {
                "results": list(
                    rows.order_by("-pk").values(
                        "id",
                        "field",
                        "dialect_id",
                        "original_value",
                        "proposed_value",
                        "status",
                        "review_reason",
                        "created_at",
                    )[:50]
                )
            }
        )

    def post(self, request, entry_id):
        if entry_id > 2**63 - 1:
            raise NotFound()
        item = submit_suggestion(
            actor=request.user, entry_id=entry_id, data=request.data, request=request
        )
        return Response({"id": item.pk, "status": item.status}, status=201)


class SuggestionQueue(PrivateView):
    def get(self, request):
        if request.query_params.get("access_only") == "1":
            try:
                suggestion_scope(request)
            except PermissionDenied:
                return Response({"allowed": False})
            return Response({"allowed": True})
        query = QueueInput(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = (
            reviewable(request, query.validated_data["kind"])
            .filter(status="pending")
            .order_by("pk")
        )
        register = query.validated_data["kind"] == "register"
        if "entry_id" in query.validated_data:
            key = "variant__entry_id" if register else "entry_id"
            rows = rows.filter(**{key: query.validated_data["entry_id"]})
        if not register:
            rows = rows.prefetch_related(*public_entry_prefetch("entry__"))
        page = Paginator(rows, 12).get_page(query.validated_data["page"])
        writings = (
            _primary_writings([r.variant.entry_id for r in page]) if register else {}
        )
        return Response(
            {
                "results": [card(row, writings) for row in page],
                "page": page.number,
                "has_next": page.has_next(),
            }
        )


class SuggestionReview(PrivateView):
    def post(self, request, kind, pk):
        if kind not in ("entry", "register") or pk > 2**63 - 1:
            raise NotFound()
        get_object_or_404(reviewable(request, kind), pk=pk)
        form = ReviewInput(data=request.data)
        form.is_valid(raise_exception=True)
        decide = review_entry if kind == "entry" else review_suggestion
        item = decide(
            pk,
            request.user,
            form.validated_data["status"] == "accepted",
            reason=form.validated_data["reason"],
            scope=getattr(request, "station_scope_ids", None),
        )
        return Response({"id": item.pk, "status": item.status})
