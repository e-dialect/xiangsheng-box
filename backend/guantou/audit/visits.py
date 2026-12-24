"""A public visitor UUID is an index, never proof of ownership."""

import hashlib
import secrets
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from themes.models import ThemeEventLog
from .models import AnonymousVisitor, GuestVisit, VisitorEvent

VERSION = "visit-history-v1"
LIFETIME = timedelta(days=30)


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _station(request):
    return getattr(request, "station_key", "general")


def _valid(visit, proof, station):
    return bool(
        visit
        and visit.station == station
        and isinstance(proof, str)
        and len(proof) == 43
        and constant_time_compare(visit.proof_hash, _digest(proof))
    )


def verify_visitor(request, visitor_id):
    """Never let another client append activity to a protected UUID."""
    if not request.headers.get("X-Visitor-ID"):
        return visitor_id
    visit = GuestVisit.objects.filter(visitor_id=visitor_id).first()
    if not visit:
        return visitor_id
    if (
        request.headers.get("Authorization")
        or visit.claimed_at
        or visit.released_at
        or visit.expires_at <= timezone.now()
        or not _valid(visit, request.headers.get("X-Visitor-Proof"), _station(request))
    ):
        return uuid.uuid4()
    request.verified_visit = visit
    return visitor_id


class VisitThrottle(AnonRateThrottle):
    rate = "120/minute"
    scope = "visitor_issuance"


@method_decorator(never_cache, name="dispatch")
class StartVisit(APIView):
    throttle_classes = [VisitThrottle]
    permission_classes = [AllowAny]

    @transaction.atomic
    def post(self, request):
        if request.user.is_authenticated:
            raise ValidationError("请先退出账号")
        proof = secrets.token_urlsafe(32)
        visit = GuestVisit.objects.create(
            visitor=AnonymousVisitor.objects.create(),
            proof_hash=_digest(proof),
            station=_station(request),
            expires_at=timezone.now() + LIFETIME,
        )
        return Response(
            {
                "visitor_id": str(visit.pk),
                "proof": proof,
                "version": VERSION,
                "expires_at": visit.expires_at,
            },
            status=201,
        )


def _visit(request):
    data = request.data
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise ValidationError("请重新确认关联说明")
    try:
        key = uuid.UUID(str(data.get("visitor_id")))
    except ValueError:
        raise NotFound("凭证无效")
    visit = GuestVisit.objects.filter(pk=key).first()
    if not _valid(visit, data.get("proof"), _station(request)):
        raise NotFound("凭证无效")
    return visit


@method_decorator(never_cache, name="dispatch")
class ClaimVisit(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        visit = _visit(request)
        now = timezone.now()
        if visit.expires_at <= now:
            return Response({"detail": "游客访问已过期"}, status=410)
        # Conditional write is the first statement inside the transaction. This
        # serializes competing claims even on SQLite (no SELECT FOR UPDATE).
        with transaction.atomic():
            changed = GuestVisit.objects.filter(
                pk=visit.pk,
                claimed_at=None,
                released_at=None,
                expires_at__gt=now,
                proof_hash=visit.proof_hash,
                station=visit.station,
            ).update(user=request.user, claimed_at=now, version=VERSION)
            if not changed:
                visit.refresh_from_db()
                if visit.released_at or visit.user_id != request.user.pk:
                    return Response({"detail": "本次访问已结束或已有归属"}, status=409)
            else:
                ThemeEventLog.objects.filter(
                    visitor_id=str(visit.pk), user=None
                ).update(user=request.user)
        return Response({"status": "linked", "visitor_id": str(visit.pk)})


@method_decorator(never_cache, name="dispatch")
class EndVisit(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        visit = _visit(request)
        GuestVisit.objects.filter(
            pk=visit.pk, claimed_at=None, released_at=None
        ).update(released_at=timezone.now())
        return Response(status=204)


def account_events(user, station):
    # Preserve the original actor of each audit event. The relationship
    # covers delayed responses too and can be undone without guessing rows.
    return VisitorEvent.objects.filter(
        Q(user=user, station=station)
        | Q(
            user=None,
            verified_visit__user=user,
            verified_visit__released_at=None,
            verified_visit__station=station,
        )
    )


@method_decorator(never_cache, name="dispatch")
class MyActivity(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        visits = GuestVisit.objects.filter(
            user=request.user, station=_station(request), released_at=None
        )
        events = account_events(request.user, _station(request)).exclude(activity="")
        before = request.query_params.get("before")
        if before is not None:
            if (
                not before.isascii()
                or not before.isdigit()
                or not 0 < len(before) <= 18
            ):
                raise ValidationError("无效的分页位置")
            events = events.filter(pk__lt=int(before))
        rows = list(
            events.order_by("-pk").values(
                "id", "activity", "created_at", "verified_visit_id"
            )[:21]
        )
        return Response(
            {
                "visits": list(
                    visits.order_by("-claimed_at").values(
                        "visitor_id", "claimed_at", "version"
                    )
                ),
                "results": [
                    {
                        "id": row["id"],
                        "activity": row["activity"],
                        "created_at": row["created_at"],
                        "from_guest": row["verified_visit_id"] is not None,
                    }
                    for row in rows[:20]
                ],
                "next": rows[19]["id"] if len(rows) > 20 else None,
            }
        )

    @transaction.atomic
    def post(self, request):
        try:
            key = uuid.UUID(str(request.data.get("visitor_id")))
        except (ValueError, AttributeError):
            raise NotFound("没有这次访问")
        changed = GuestVisit.objects.filter(
            pk=key, user=request.user, station=_station(request), released_at=None
        ).update(released_at=timezone.now())
        if not changed:
            raise NotFound("没有这次访问")
        ThemeEventLog.objects.filter(visitor_id=str(key), user=request.user).update(
            user=None
        )
        return Response(status=204)


class ActivityMarker(APIView):
    """Only private history. These client hints never count as product evidence."""

    permission_classes = [AllowAny]

    def post(self, request):
        if not request.user.is_authenticated and not getattr(
            request, "verified_visit", None
        ):
            raise NotFound("请重新访问")
        data = request.data
        if (
            not isinstance(data, dict)
            or set(data) != {"kind"}
            or data["kind"]
            not in (
                "exam_start",
                "exam_submit",
                "exam_share",
                "play",
                "share",
            )
        ):
            raise ValidationError("无效的活动类型")
        request._request.private_activity = data["kind"]
        return Response(status=204)


def activity_name(request, response):
    """Only successful, recognizable user actions. Never return an audit path."""
    if not 200 <= response.status_code < 300:
        return ""
    if getattr(request, "private_activity", None):
        return request.private_activity
    path = request.path.strip("/").split("/")
    root = path[0]
    if request.method == "GET":
        if root == "entries" and len(path) == 1 and request.GET.get("q"):
            return "search"
        if len(path) == 2 and path[1].isdigit():
            return {
                "entries": "entry",
                "recordings": "recording",
                "collections": "collection",
            }.get(root, "")
        if root == "recordings" and len(path) == 1:
            return "listen"
    if request.method == "POST":
        if path == ["users", "theme", "events"]:
            return "theme"
        if len(path) == 1:
            return {
                "recordings": "submit",
                "usage-signals": "feedback",
                "entry-suggestions": "suggestion",
            }.get(root, "")
    return ""
