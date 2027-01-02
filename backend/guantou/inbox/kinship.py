"""Private kinship leads use the existing administrator inbox and review receipts."""

import hashlib
import json

from django.contrib.auth.models import User
from django.db import transaction

from guantou.dialect_codes import resolve_dialect
from utils.exceptions.types.bad_request import BadRequestException

from .models import Notification


@transaction.atomic
def send_kinship(request, sender, recipients, body):
    code = body.get("kinship_dialect")
    title, text = body.get("title"), body.get("content")
    if not all(
        isinstance(s, str) and s.strip() and len(s) <= limit
        for s, limit in [(code, 512), (title, 80), (text, 1000)]
    ):
        raise BadRequestException("请核对投稿方言、标题和正文")
    point = resolve_dialect(code)
    scope = getattr(request, "station_scope_ids", None)
    if not point or (scope is not None and point.pk not in scope):
        raise BadRequestException("投稿方言不可用")
    token = hashlib.sha256(
        json.dumps([sender.pk, point.pk, title, text]).encode()
    ).hexdigest()
    # Serialize repeated taps and retries from this account, including fan-out.
    User.objects.select_for_update().get(pk=sender.pk)
    previous = list(
        Notification.objects.filter(
            actor=sender,
            public=False,
            verb=Notification.Verb.SYSTEM,
            metadata__kinship_ticket=token,
        )
        .order_by("id")
        .values_list("id", flat=True)
    )
    if previous:
        return previous
    return [
        Notification.objects.create(
            actor=sender,
            recipient=recipient,
            verb=Notification.Verb.SYSTEM,
            public=False,
            description=text,
            metadata={
                "title": title,
                "kinship_point": point.pk,
                "kinship_ticket": token,
            },
        ).pk
        for recipient in recipients
    ]
