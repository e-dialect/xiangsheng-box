"""SMS authentication. Never log the provider payload, credentials or exceptions."""

import hashlib
import hmac
import logging
import uuid
from datetime import timedelta
from ipaddress import ip_address

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .models import PhoneChallenge, SmsWindow

logger = logging.getLogger("log")


class RateLimited(Exception):
    pass


class DeliveryFailed(Exception):
    pass


def demo():
    return settings.PHONE_CODE_DEMO_MODE and settings.ENVIRONMENT != "production"


def configured():
    return demo() or (
        settings.SMS_ENABLED
        and all(
            (
                settings.SMS_SECRET_ID,
                settings.SMS_SECRET_KEY,
                settings.SMS_APP_ID,
                settings.SMS_SIGN_NAME,
                settings.SMS_TEMPLATE_ID,
            )
        )
        and settings.SECRET_KEY not in ("DEFAULT_SECRET_KEY", "dev-secret-key")
    )


def _key(scope, value):
    mode = "demo" if demo() else "sms"
    return hmac.new(
        settings.SECRET_KEY.encode(),
        f"{mode}:{scope}:{value}".encode(),
        hashlib.sha256,
    ).hexdigest()


@sensitive_variables()
def send_tencent(phone, code):
    from tencentcloud.common.credential import Credential
    from tencentcloud.common.profile.client_profile import ClientProfile
    from tencentcloud.common.profile.http_profile import HttpProfile
    from tencentcloud.sms.v20210111 import models, sms_client

    client = sms_client.SmsClient(
        Credential(settings.SMS_SECRET_ID, settings.SMS_SECRET_KEY),
        "ap-guangzhou",
        ClientProfile(httpProfile=HttpProfile(reqTimeout=5)),
    )
    message = models.SendSmsRequest()
    message.SmsSdkAppId = settings.SMS_APP_ID
    message.SignName = settings.SMS_SIGN_NAME
    message.TemplateId = settings.SMS_TEMPLATE_ID
    message.TemplateParamSet = [code]
    message.PhoneNumberSet = ["+86" + phone]
    result = client.SendSms(message)
    statuses = result.SendStatusSet
    return (
        len(statuses) == 1
        and statuses[0].Code == "Ok"
        and statuses[0].PhoneNumber == message.PhoneNumberSet[0]
    )


def _reserve(request, phone_key, reservation):
    now = timezone.now()
    peer = request.META.get("REMOTE_ADDR") or "unknown"
    if peer in settings.SMS_TRUSTED_PROXY_IPS:
        try:
            peer = str(ip_address(request.headers.get("X-Real-IP", "")))
        except ValueError:
            pass
    # A visitor header is only a rate-limit hint, never proof of identity.
    device = request.headers.get("X-Visitor-ID", "")[:64] or peer
    windows = [
        ("budget", "all", settings.SMS_DAY_LIMIT, 86400),
        ("interval", phone_key, 1, settings.PHONE_CODE_THROTTLE_SECONDS),
        ("phone", phone_key, settings.SMS_PHONE_DAY_LIMIT, 86400),
        ("peer", peer, settings.SMS_IP_HOUR_LIMIT, 3600),
        ("device", device, settings.SMS_DEVICE_HOUR_LIMIT, 3600),
    ]
    with transaction.atomic():
        # Take the write lock before reading counters on SQLite. If any limit
        # fails, rollback the entire reservation (including new device keys).
        # Model delete signals may make a DELETE start with a SELECT. Start
        # with a real INSERT so deferred transactions cannot deadlock on upgrade.
        SmsWindow.objects.bulk_create(
            [
                SmsWindow(
                    key=_key(scope, value), resets_at=now + timedelta(seconds=seconds)
                )
                for scope, value, _, seconds in windows
            ],
            ignore_conflicts=True,
        )
        PhoneChallenge.objects.filter(
            expires_at__lte=now - timedelta(minutes=1)
        ).delete()
        for scope, value, limit, seconds in windows:
            key = _key(scope, value)
            SmsWindow.objects.filter(pk=key, resets_at__lte=now).update(
                resets_at=now + timedelta(seconds=seconds),
                count=0,
            )
            if not SmsWindow.objects.filter(pk=key, count__lt=limit).update(
                count=F("count") + 1
            ):
                raise RateLimited(scope)
        SmsWindow.objects.filter(resets_at__lte=now).delete()
        # Preserve the previous digest and expiry while the provider is in flight.
        PhoneChallenge.objects.update_or_create(
            pk=phone_key,
            defaults={"reservation": reservation},
            create_defaults={
                "reservation": reservation,
                "expires_at": now + timedelta(seconds=60),
            },
        )


def binding_scope(profile):
    # A code requested before the binding changed cannot overwrite a later edit.
    return f"{profile.pk}:{profile.updated_at.isoformat()}"


def _code_digest(key, code, binding):
    return _key(f"bind:{binding}:{key}" if binding else key, code)


@sensitive_variables()
def issue(request, phone, generate, *, binding=None):
    reservation = uuid.uuid4()
    key = _key("login", phone)
    try:
        _reserve(request, key, reservation)
    except RateLimited as error:
        logger.warning("sms_limited scope=%s event=%s", error, reservation)
        raise
    code = generate()
    if not demo():
        # A timeout is ambiguous. Do not blindly retry or refund the send budget.
        try:
            accepted = send_tencent(phone, code)
        except Exception:
            accepted = False
        if not accepted:
            logger.error("sms_delivery_failed event=%s", reservation)
            raise DeliveryFailed
    if not PhoneChallenge.objects.filter(pk=key, reservation=reservation).update(
        digest=_code_digest(key, code, binding),
        decision_digest="",
        decision_snapshot="",
        expires_at=timezone.now() + timedelta(seconds=settings.PHONE_CODE_TTL_SECONDS),
        attempts=0,
    ):
        logger.error("sms_reservation_superseded event=%s", reservation)
        raise DeliveryFailed
    logger.info("sms_accepted event=%s demo=%s", reservation, demo())
    return code if demo() else None


@sensitive_variables()
def consume(phone, code, *, binding=None):
    if not configured():
        return False
    key = _key("login", phone)
    digest = _code_digest(key, str(code or "").strip(), binding)
    valid = PhoneChallenge.objects.filter(
        pk=key, expires_at__gt=timezone.now(), attempts__lt=5
    ).exclude(digest="")
    with transaction.atomic():
        # The conditional write, not a cache get/delete pair, consumes the code.
        if valid.filter(digest=digest).update(digest=""):
            return True
        if valid.exclude(digest=digest).update(attempts=F("attempts") + 1):
            logger.warning("sms_verification_failed")
        return False
