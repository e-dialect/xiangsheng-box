"""Anonymous, aggregate-only mobile moderation of listening feedback."""

from django.contrib.admin.models import CHANGE, LogEntry
from django.core.paginator import Paginator
from django.db import OperationalError, transaction
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lexicon.credits import public_note

from .review_transactions import sqlite_write_conflict
from .usage_signal_review import (
    ReviewQueue,
    RevisionConflict,
    accent_counts,
    decide,
    review_target,
)
from .usage_signals import MAX_ID, Decision, review_revisions


class ReviewConflict(APIException):
    status_code = 409
    default_detail = "反馈有变化，请刷新后重新核对。"


class ReviewQuery(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, max_value=MAX_ID, default=1)
    closed = serializers.ChoiceField(choices=["0", "1"], default="0")


class ReviewWrite(serializers.Serializer):
    group_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    decision = serializers.ChoiceField(choices=Decision.choices)
    revision = serializers.RegexField(r"\A[0-9a-f]{64}\Z", trim_whitespace=False)


def log_change(request, group, message):
    LogEntry.objects.log_actions(
        user_id=request.user.pk,
        queryset=[group],
        action_flag=CHANGE,
        change_message=message,
    )


def review_cards(queue, page):
    revisions = review_revisions(page, queue.station)
    cards = {
        group.pk: {
            "group_id": group.pk,
            "entry_id": group.entry_id,
            "summary": public_note(group.entry.summary)[:160],
            "area": {"id": group.area_id, "name": group.area.name},
            "decision": group.decision,
            "agree": group.agree,
            "dissent": group.dissent,
            "accents": [],
            "recording_ids": [],
            "revision": revisions[group.pk],
        }
        for group in page
    }
    signals = queue.signals.filter(group_id__in=cards)
    for row in accent_counts(signals):
        cards[row["group_id"]]["accents"].append(
            {
                "id": row["dialect_id"],
                "name": row["dialect__name"],
                "agree": row["people"] - row["dissenters"],
                "dissent": row["dissenters"],
            }
        )
    clips = (
        signals.values_list("group_id", "link__recording_id")
        .distinct()
        .order_by("group_id", "link__recording_id")
    )
    for group_id, recording_id in clips:
        cards[group_id]["recording_ids"].append(recording_id)
    # SQLite pins the read snapshot in get(). Also fail closed on databases
    # with READ COMMITTED if a vote, publication or decision changed
    # between the aggregate, breakdown and clip queries.
    fresh = queue.rows({}).filter(pk__in=cards)
    if review_revisions(fresh, queue.station) != revisions or any(
        (group.agree, group.dissent)
        != (cards[group.pk]["agree"], cards[group.pk]["dissent"])
        for group in fresh
    ):
        raise ReviewConflict
    return list(cards.values())


@method_decorator(never_cache, name="dispatch")
class UsageSignalReviewView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def get(self, request):
        queue = ReviewQueue(request, staff_only=False)
        if request.query_params.get("access_only") == "1":
            return Response({"allowed": queue.scope is None or bool(queue.scope)})
        if queue.scope is not None and not queue.scope:
            raise PermissionDenied
        query = ReviewQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        rows = queue.listing(review_target(request), data["closed"] == "1")
        page = Paginator(rows, 12).get_page(data["page"])
        return Response(
            {
                "count": page.paginator.count,
                "page": page.number,
                "has_next": page.has_next(),
                "results": review_cards(queue, page),
            }
        )

    def post(self, request):
        form = ReviewWrite(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        try:
            decide(request, **data, audit=log_change, staff_only=False)
        except RevisionConflict as exc:
            raise ReviewConflict from exc
        except OperationalError as exc:
            # decide() has rolled back both the decision and its audit. No retries.
            if not sqlite_write_conflict(exc):
                raise
            raise ReviewConflict from exc
        return Response({"group_id": data["group_id"], "decision": data["decision"]})
