"""Use an existing Hinghwa login to open only the corresponding preview profile."""

import http.client
import json
import ssl
import threading
import time

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from siteconfig.models import RegionalGrant
from user.models import UserInfo
from user.preview_login_index import indexed_owner
from user.preview_staff import MARKER
from user.archive_settings import personal_archive_id
from user.preview_wechat import (
    all_imported_bindings,
    enabled,
    is_locked_archive,
    password_activated,
)
from user.tokens import generate_token

# The legacy service has one existing password endpoint. It authenticates the
# user itself. No redirects, user-selected URLs, cookies, proxy or netrc.
_MAX_BYTES = 16384
_PENDING = threading.BoundedSemaphore(2)


class UpstreamUnavailable(Exception):
    pass


def _allowed(request):
    if not (
        settings.HINGHWA_ORIGINAL_LOGIN
        and settings.HINGHWA_ORIGINAL_LOGIN_HOST
        and settings.HINGHWA_PREVIEW_WEB_ORIGIN
        and not settings.DEBUG
        and enabled()
        and request.is_secure()
        and getattr(request, "station_key", None) == "pxm"
    ):
        return False
    host = request.get_host().lower().split(":")[0]
    origin = request.headers.get("Origin")
    if f"https://{request.get_host().lower()}" == settings.HINGHWA_PREVIEW_API_ORIGIN:
        return (
            settings.BOX_STATION_HOSTS.get(host) == "pxm"
            and origin == settings.HINGHWA_PREVIEW_WEB_ORIGIN
        )
    if host == settings.HINGHWA_PREVIEW_MINI_HOST:
        return settings.BOX_MINI_API_HOSTS.get(host) == "pxm" and origin in (
            None,
            settings.HINGHWA_PREVIEW_WEB_ORIGIN,
            "https://servicewechat.com",
        )
    return False


@never_cache
@require_GET
def availability(request):
    return JsonResponse({"enabled": _allowed(request)})


def _limited(username):
    # A single process serves this preview. Never use a username or password
    # as a cache key. The global cap also covers traffic behind shared proxies.
    key = salted_hmac(
        "hinghwa-preview.login-limit.v1", username.casefold(), algorithm="sha256"
    ).hexdigest()
    minute = int(time.time()) // 60
    for scope, limit in (("all", 40), (key, 6)):
        bucket = f"hinghwa-original:{minute}:{scope}"
        cache.add(bucket, 0, timeout=120)
        if cache.incr(bucket) > limit:
            return True
    return False


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError()
    return value


@sensitive_variables()
def _authenticate(username, password):
    """Only the source account number crosses this boundary, never its token."""
    channel = http.client.HTTPSConnection(
        settings.HINGHWA_ORIGINAL_LOGIN_HOST,
        timeout=5,
        context=ssl.create_default_context(),
    )
    try:
        channel.request(
            "POST",
            "/login",
            body=json.dumps(
                {"username": username, "password": password}, ensure_ascii=False
            ).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Cache-Control": "no-store",
            },
        )
        with channel.getresponse() as response:
            if response.status == 401:
                return None
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
            ):
                raise UpstreamUnavailable
            body = response.read(_MAX_BYTES + 1)
            if len(body) > _MAX_BYTES:
                raise UpstreamUnavailable
            payload = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
            if (
                not isinstance(payload, dict)
                or type(payload.get("id")) is not int
                or not 0 < payload["id"] < 2**63
                or not isinstance(payload.get("token"), str)
                or not payload["token"].strip()
            ):
                raise UpstreamUnavailable
            return payload["id"]
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise UpstreamUnavailable from None
    finally:
        channel.close()


def _owner(source_id, *, lock=False):
    # The preflight only decides whether a password may be submitted. Reload
    # the ledger and recheck privileges under lock after the round trip.
    if not personal_archive_id(source_id):
        return None
    rows = all_imported_bindings()
    profiles = UserInfo.objects.select_related("user")
    if lock:
        rows = rows.select_for_update()
        profiles = profiles.select_for_update()
    link = rows.filter(source_id=str(source_id)).first()
    if (
        not link
        or MARKER in link.metadata
        or link.metadata.get("app_id") != settings.APP_ID
        or link.metadata.get("disabled", False) is not False
        or rows.filter(target_id=link.target_id).exclude(pk=link.pk).exists()
    ):
        return None
    info = profiles.filter(pk=link.target_id).first()
    if not info:
        return None
    user = info.user
    if (
        user.has_usable_password()
        or user.is_staff
        or user.is_superuser
        or user.groups.exists()
        or user.user_permissions.exists()
        or RegionalGrant.objects.filter(user_id=user.pk).exists()
    ):
        return None
    if is_locked_archive(link, info):
        if not user.username.startswith("preview_archive_"):
            return None
    elif not (
        user.is_active
        and link.metadata.get("locked") is False
        and (
            password_activated(link)
            or (
                link.action in ("created", "activated")
                and link.metadata.get("binding") == "wechat"
                and link.fingerprint
            )
        )
    ):
        return None
    return link, user


@transaction.atomic
def _issue_session(source_id, expected=None):
    owner = _owner(source_id, lock=True)
    if not owner:
        return None
    link, user = owner
    if expected and (link.source_id, user.pk) != expected:
        return None
    if link.action == "created_locked":
        link.action = "password_verified"
        link.metadata = {**link.metadata, "locked": False}
        link.save(update_fields=["action", "metadata", "updated_at"])
        user.is_active = True
    user.last_login = timezone.now()
    user.save(update_fields=["is_active", "last_login"])
    return {"id": user.pk, "token": generate_token(user)}


def _error(message, status):
    return JsonResponse({"message": message}, status=status)


@never_cache
@csrf_exempt
@sensitive_post_parameters()
@require_POST
@sensitive_variables()
def login(request):
    return _login(request, require_index=False)


@sensitive_variables()
def fallback(request):
    return _login(request, require_index=True)


@sensitive_variables()
def _login(request, *, require_index):
    denied = _error("用户名或密码不正确", 401)
    if not _allowed(request):
        return denied if require_index else _error("本站暂未开放原账号登录", 404)
    try:
        size = int(request.META.get("CONTENT_LENGTH") or 0)
        if (
            request.META.get("QUERY_STRING")
            or request.content_type != "application/json"
            or not 0 < size <= _MAX_BYTES
        ):
            raise ValueError()
        body = json.loads(request.body.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(body, dict) or set(body) != {"username", "password"}:
            raise ValueError()
        username, password = body["username"], body["password"]
        if (
            not isinstance(username, str)
            or not 0 < len(username) <= 150
            or username.strip() != username
            or not isinstance(password, str)
            or not 0 < len(password) <= 4096
        ):
            raise ValueError()
        username.encode("utf-8")
        password.encode("utf-8")
    except (ValueError, RecursionError):
        return denied if require_index else _error("请填写原用户名和密码", 400)
    expected = None
    if require_index:
        expected = indexed_owner(username)
        if not expected:
            return denied
        owner = _owner(expected[0])
        if not owner or owner[1].pk != expected[1]:
            return denied
    if _limited(username) or not _PENDING.acquire(blocking=False):
        return _error("登录请求较多，请稍后重试", 429)
    try:
        source_id = _authenticate(username, password)
        if expected and (
            str(source_id) != expected[0]
            or User.objects.filter(username__iexact=username).exists()
        ):
            return denied
        if source_id:
            session = _issue_session(source_id, expected)
            if session:
                return JsonResponse(session)
        return (
            denied
            if require_index
            else _error("原账号或密码不正确，或该账号尚未开通测试登录", 401)
        )
    except (UpstreamUnavailable, DatabaseError):
        return _error("暂时无法登录，请稍后重试", 503)
    finally:
        _PENDING.release()
