"""A verified number is a binding, never proof of ownership of old content."""

import json
import secrets
from datetime import timedelta

from django.contrib.auth.hashers import identify_hasher
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, OperationalError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables

from audit.models import ObjectChangeLog
from utils.exceptions.types.bad_request import InvalidPassword

from . import preview_staff, sms, xhs_phone
from .models import PhoneChallenge, UserInfo
from .passwords import validate_password_policy
from .tokens import generate_token
from .verification import check_phone_code, is_valid_phone, normalize_phone


def record_binding(profile, event, actor, *, source="sms"):
    # Use internal IDs only. Never serialize a profile, the number or credentials.
    ObjectChangeLog.objects.create(
        content_type=ContentType.objects.get_for_model(UserInfo),
        object_id=str(profile.pk),
        actor_user=actor,
        action=ObjectChangeLog.Action.UPDATE,
        changed_fields=["telephone"],
        after={"event": event, "source": source},
    )


def _snapshot(profile):
    if not profile:
        return sms._key("phone-owner", "free")
    return sms._key(
        "phone-owner",
        f"{profile.pk}:{profile.updated_at.isoformat()}:{profile.user.get_session_auth_hash()}",
    )


def ambiguous_binding(phone):
    # Older clients could store separators. Never guess which record wins or
    # create a second binding. Only call after proof of a canonical ASCII number.
    separator = r"[\s-]*"
    pattern = r"^[\s-]*(?:\+86[\s-]*)?" + separator.join(phone) + separator + "$"
    return (
        UserInfo.objects.exclude(telephone="")
        .exclude(telephone=phone)
        .filter(telephone__regex=pattern)
        .exists()
    )


def binding_review():
    return JsonResponse({"message": "请使用原登录方式或联系管理员核验号码"}, status=409)


def _owner(phone):
    # Match profile writes: lock the user first, then recheck the binding.
    pk = UserInfo.objects.filter(telephone=phone).values_list("pk", flat=True).first()
    if pk is None:
        return None
    user = User.objects.select_for_update().filter(pk=pk).first()
    profile = (
        UserInfo.objects.select_for_update().filter(pk=pk, telephone=phone).first()
    )
    if not user or not profile:
        raise IntegrityError("binding changed")
    profile.user = user
    return profile


def _conflict():
    return JsonResponse({"message": "验证已失效，请重新获取验证码"}, status=409)


@sensitive_variables()
def _verify(phone, code):
    if not check_phone_code(phone, code):
        return JsonResponse({"message": "手机号或验证码错误"}, status=401)
    if ambiguous_binding(phone):
        return binding_review()
    profile = _owner(phone)
    ticket = secrets.token_urlsafe(32)
    PhoneChallenge.objects.filter(pk=sms._key("login", phone)).update(
        decision_digest=sms._key("phone-decision", ticket),
        decision_snapshot=_snapshot(profile),
        expires_at=timezone.now() + timedelta(minutes=3),
    )
    return JsonResponse({"step": "choose" if profile else "create", "ticket": ticket})


def _recoverable(user):
    if (
        not user.is_active
        or user.is_staff
        or user.is_superuser
        or preview_staff.is_managed_staff(user)
        or not user.has_usable_password()
    ):
        return False
    try:
        identify_hasher(user.password)
    except ValueError:
        return False
    return True


@sensitive_variables()
def _complete(phone, body, context=None):
    ticket = body.get("ticket")
    action = body.get("action")
    password = body.get("password")
    if (
        (context is None and not sms.configured())
        or not is_valid_phone(phone)
        or not isinstance(ticket, str)
        or len(ticket) != 43
        or not isinstance(password, str)
        or not password
        or len(password) > 128
        or action not in ("login", "create", "renew")
        or (action == "renew" and body.get("confirmed") is not True)
    ):
        return JsonResponse({"message": "请确认操作并填写密码"}, status=400)
    if action != "login":
        try:
            validate_password_policy(password)
        except InvalidPassword:
            return JsonResponse({"message": "请设置 6 至 32 位密码"}, status=400)

    # This conditional write consumes the ticket before any owner lookup, including
    # on SQLite. A bad password spends it. A failed transaction restores it.
    if context:
        snapshot = xhs_phone.claim(phone, ticket, context)
        if not snapshot:
            return _conflict()
    else:
        challenge = PhoneChallenge.objects.filter(pk=sms._key("login", phone))
        if not challenge.filter(
            digest="",
            expires_at__gt=timezone.now(),
            decision_digest=sms._key("phone-decision", ticket),
        ).update(decision_digest=""):
            return _conflict()
        snapshot = challenge.get().decision_snapshot
        challenge.update(decision_snapshot="")
    if ambiguous_binding(phone):
        return binding_review()
    profile = _owner(phone)
    if snapshot != _snapshot(profile) or (profile is None) != (action == "create"):
        return _conflict()
    if profile and not _recoverable(profile.user):
        return JsonResponse(
            {"message": "请用原登录方式或已登录设备设置密码，也可联系管理员核验。"},
            status=403,
        )
    source = "xhs" if context else "sms"
    if action == "login":
        user = profile.user
        if not user.check_password(password):
            return JsonResponse(
                {"message": "无法验证原账号，请重新验证或使用其他登录方式"}, status=401
            )
        if not profile.phone_verified_at:
            profile.phone_verified_at = timezone.now()
            profile.save(update_fields=["phone_verified_at", "updated_at"])
            record_binding(profile, "phone_verified", user, source=source)
    else:
        user = User.objects.create_user(
            username=f"phone_{secrets.token_hex(16)}", password=password
        )
        if profile:
            profile.telephone = ""
            profile.phone_verified_at = None
            profile.save(update_fields=["telephone", "phone_verified_at", "updated_at"])
            record_binding(profile, "phone_released", user, source=source)
        fresh = UserInfo.objects.create(
            user=user,
            nickname=f"乡友 {user.pk}",
            telephone=phone,
            phone_verified_at=timezone.now(),
        )
        record_binding(
            fresh, "phone_renewed" if profile else "phone_created", user, source=source
        )
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    return JsonResponse(
        {"token": generate_token(user), "id": user.pk, "is_new": action != "login"}
    )


@never_cache
@csrf_exempt
@sensitive_post_parameters()
@sensitive_variables()
def phone_login(request, xhs=False):
    if request.method != "POST":
        return JsonResponse({"message": "Method Not Allowed"}, status=405)
    try:
        body = json.loads(request.body)
    except (ValueError, UnicodeError):
        body = None
    if not isinstance(body, dict):
        return JsonResponse({"message": "请求格式错误"}, status=400)
    phone = normalize_phone(body.get("phone"))
    context = None
    proof = None
    if xhs:
        context = xhs_phone.scope(request)
        if not context:
            return JsonResponse({"message": "小红书手机号授权暂不可用"}, status=403)
        if "ticket" not in body:
            # No provider network calls inside the write transaction.
            proof = xhs_phone.verify(body, context)
            if proof is None:
                return JsonResponse(
                    {"message": "请重新授权手机号或选择其他方式"}, status=401
                )
        elif set(body) - {"ticket", "phone", "action", "password", "confirmed"}:
            return _conflict()
    try:
        with transaction.atomic():
            if proof:
                phone = proof[0]
                if ambiguous_binding(phone):
                    return binding_review()
                grant, ticket = xhs_phone.issue(proof, context)
                profile = _owner(phone)
                grant.decision_snapshot = _snapshot(profile)
                grant.save(update_fields=["decision_snapshot"])
                return JsonResponse(
                    {
                        "phone": phone,
                        "step": "choose" if profile else "create",
                        "ticket": ticket,
                    }
                )
            if "ticket" in body:
                return _complete(phone, body, context)
            return _verify(phone, body.get("code"))
    except IntegrityError:
        return _conflict()
    except OperationalError as error:
        if "locked" not in str(error).lower():
            raise
        return _conflict()
