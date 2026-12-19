import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from siteconfig.stations import require_action, role_ids, root_for
from .models import Attempt, Certificate, Question


class TestThrottle(AnonRateThrottle):
    rate = "30/hour"


def exam_region(request, action=True):
    root = root_for("pxm")
    scope = getattr(request, "station_scope_ids", None)
    if not root or scope is not None and root.pk not in scope:
        raise Http404
    if action:
        require_action(request, "self_test", root.pk)
    return root


def digest(token):
    if not isinstance(token, str) or not 32 <= len(token) <= 100:
        raise Http404
    return hashlib.sha256(token.encode()).hexdigest()


def current(request):
    if not isinstance(request.data, dict):
        raise ValidationError("缺少答题凭据")
    attempt = (
        Attempt.objects.select_for_update()
        .filter(digest=digest(request.data.get("token")))
        .first()
    )
    if not attempt or (attempt.expires_at <= timezone.now() and not attempt.result):
        raise Http404
    return attempt


def present(attempt, token):
    return Response(
        dict(
            token=token,
            expires_at=attempt.expires_at,
            result=attempt.result,
            share_id=attempt.share_id,
            questions=[
                {k: v for k, v in q.items() if k != "answer"} for q in attempt.questions
            ],
        )
    )


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([TestThrottle])
def start(request):
    exam_region(request)
    items = list(
        Question.objects.filter(visible=True)
        .order_by("?")
        .values("id", "question", "options", "answer", "audio_url")[:20]
    )
    if len(items) < 20:
        return Response({"detail": "题库还在整理，请稍后再试"}, status=503)
    token = secrets.token_urlsafe(32)
    attempt = Attempt.objects.create(
        digest=digest(token),
        questions=items,
        expires_at=timezone.now() + timedelta(hours=24),
    )
    return present(attempt, token)


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def resume(request):
    exam_region(request)
    attempt = current(request)
    return present(attempt, request.data["token"])


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def submit(request):
    exam_region(request)
    attempt = current(request)
    if attempt.result:
        return Response(attempt.result)
    answers = request.data.get("answers")
    if not isinstance(answers, dict) or set(answers) != {
        str(item["id"]) for item in attempt.questions
    }:
        raise ValidationError("请完成本卷所有题目")
    correct = 0
    for item in attempt.questions:
        index = answers[str(item["id"])]
        if type(index) != int or not 0 <= index < len(item["options"]):
            raise ValidationError("选项无效")
        correct += int(index == item["answer"])
    score = correct * 5
    level = (
        "熟练"
        if score >= 85
        else "进阶" if score >= 75 else "基础" if score >= 60 else "起步"
    )
    attempt.result = dict(
        score=score, level=level, correct=correct, total=len(attempt.questions)
    )
    attempt.submitted_at = timezone.now()
    attempt.save(update_fields=["submitted_at", "result"])
    return Response(attempt.result)


@never_cache
@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def share(request):
    attempt = current(request)
    enabled = request.data.get("enabled")
    if type(enabled) != bool or not attempt.result:
        raise ValidationError("请先交卷，再选择是否分享")
    # Revocation is always available even during a maintenance window.
    exam_region(request, enabled)
    attempt.share_id = (
        (attempt.share_id or secrets.token_urlsafe(24)) if enabled else None
    )
    attempt.save(update_fields=["share_id"])
    return Response({"share_id": attempt.share_id})


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def report(request, share_id):
    exam_region(request)
    result = (
        Attempt.objects.filter(share_id=share_id)
        .values_list("result", flat=True)
        .first()
    )
    if not result:
        raise Http404
    return Response(result)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def certificate(request, number):
    root = exam_region(request, False)
    cert = Certificate.objects.filter(number=number).first()
    if not cert:
        raise Http404
    data = dict(
        id=cert.number,
        level=cert.level,
        status="revoked" if cert.revoked_at else "valid",
        issued_at=cert.issued_at,
        name_masked=cert.name[:1] + "**",
    )
    if request.user.is_authenticated and (
        request.user.pk == cert.user_id or root.pk in role_ids(request.user, "issuer")
    ):
        data.update(
            name=cert.name,
            place=cert.place,
            grade=cert.grade,
            sequence=cert.sequence,
            scores=cert.scores,
        )
    return Response(data)
