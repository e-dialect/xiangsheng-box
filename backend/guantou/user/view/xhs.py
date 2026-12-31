import re
import secrets

import demjson3
import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views import View

from config.settings import xhs_auth_configured
from user.avatar import upload_avatar
from user.forms import UserFormByWechat
from user.models import UserInfo
from user.preview_staff import is_managed_staff
from user.preview_wechat import PASSWORD_LOGIN_REQUIRED
from user.public_identity import AUTO
from user.tokens import check_request_user, generate_token
from utils.exceptions.types.bad_request import BadRequestException
from utils.exceptions.types.forbidden import ForbiddenException
from utils.exceptions.types.not_found import NotBoundXhs, NotFoundException

XHS_TOKEN_URL = "https://miniapp.xiaohongshu.com/api/rmp/token"
XHS_CODE_TO_SESSION_URL = "https://miniapp.xiaohongshu.com/api/rmp/session"


def _decode_json_body(request) -> dict:
    if not request.body:
        return {}
    body = demjson3.decode(request.body)
    if not isinstance(body, dict):
        raise BadRequestException("请求参数有误")
    return body


def _extract_code(body: dict) -> str:
    code = str(body.get("code") or body.get("jscode") or "").strip()
    if not code:
        raise BadRequestException("缺少小红书登录凭证")
    return code


def _provider_payload(data):
    # HTTP 200 is not a business success code. The session API can omit
    # success, but any supplied failure indicator must take precedence.
    if not isinstance(data, dict) or data.get("success", True) is not True:
        return {}
    if not any(key in data for key in ("success", "code", "errcode")):
        return {}
    for key in ("errcode", "code"):
        if key in data and str(data[key]) != "0":
            return {}
    payload = data.get("data", data)
    return payload if isinstance(payload, dict) else {}


def require_xhs_allowed(user):
    if is_managed_staff(user):
        raise ForbiddenException(PASSWORD_LOGIN_REQUIRED)


class XhsOpenId:
    """
    小红书小程序登录凭证校验
    应用凭证接口使用 appid，登录凭证交换接口使用 app_id。
    https://miniapp.xiaohongshu.com/doc/DC414670
    """

    def __init__(self, code):
        self.token_url = XHS_TOKEN_URL
        self.session_url = XHS_CODE_TO_SESSION_URL
        self.app_id = str(getattr(settings, "XHS_MINI_APP_ID", "") or "").strip()
        self.app_secret = str(
            getattr(settings, "XHS_MINI_APP_SECRET", "") or ""
        ).strip()
        self.code = str(code or "").strip()
        self.response_data = None

    def _cache_key(self) -> str:
        return f"xhs_mini_access_token:{self.app_id}"

    def _get_access_token(self, *, force_refresh=False) -> str:
        if not xhs_auth_configured():
            raise NotFoundException("小红书小程序尚未配置")
        key = self._cache_key()
        if not force_refresh:
            cached = cache.get(key)
            if isinstance(cached, str) and cached.strip():
                return cached.strip()
        try:
            res = requests.post(
                self.token_url,
                json={"appid": self.app_id, "secret": self.app_secret},
                allow_redirects=False,
                timeout=8,
            )
            if res.status_code != 200:
                raise NotFoundException("小红书登录服务暂时不可用")
            data = res.json()
        except (requests.RequestException, ValueError) as exc:
            raise NotFoundException("小红书登录服务暂时不可用") from exc
        payload = _provider_payload(data)
        token = payload.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise NotFoundException("小红书登录服务暂时不可用")
        token = token.strip()
        raw_ttl = payload.get("expire_in") or payload.get("expires_in") or 7200
        try:
            ttl = max(60, int(raw_ttl) - 300)
        except (TypeError, ValueError):
            ttl = 6900
        cache.set(key, token, timeout=ttl)
        return token

    def _fetch_data(self):
        if self.response_data is not None:
            return
        if not xhs_auth_configured():
            raise NotFoundException("小红书小程序尚未配置")
        if not self.code:
            raise BadRequestException("缺少小红书登录凭证")
        access_token = self._get_access_token()
        try:
            res = requests.get(
                self.session_url,
                params={
                    "app_id": self.app_id,
                    "access_token": access_token,
                    "code": self.code,
                },
                allow_redirects=False,
                timeout=8,
            )
            if res.status_code != 200:
                raise NotFoundException("小红书登录服务暂时不可用")
            data = res.json()
        except (requests.RequestException, ValueError) as exc:
            raise NotFoundException("小红书登录服务暂时不可用") from exc
        payload = _provider_payload(data)
        if any(
            payload.get(k, self.app_id) != self.app_id
            for k in ("appid", "app_id", "appId")
        ):
            raise NotFoundException("小红书登录凭证无效或已过期")
        openid = payload.get("openid") or payload.get("open_id")
        if not isinstance(openid, str) or not openid.strip():
            raise NotFoundException("小红书登录凭证无效或已过期")
        self.response_data = {**payload, "openid": openid.strip()}

    def get_openid(self) -> str:
        self._fetch_data()
        return self.response_data["openid"]

    def get_session_key(self) -> str:
        self._fetch_data()
        key = self.response_data.get("session_key")
        return key if isinstance(key, str) else ""


def _registration_nickname(body, fallback):
    nickname = str(body.get("nickname") or "").strip() or fallback
    return nickname[: UserInfo._meta.get_field("nickname").max_length]


class XhsLogin(View):
    """小红书小程序一键登录（支持未绑定时零摩擦自动建号）"""

    def post(self, request):
        body = _decode_json_body(request)
        code = _extract_code(body)
        auto_register = body.get("auto_register") is True
        openid = XhsOpenId(code).get_openid()
        info = UserInfo.objects.select_related("user").filter(xhs=openid).first()
        if info is not None:
            user = info.user
            require_xhs_allowed(user)
            if not user.is_active:
                return JsonResponse({"msg": "此账号无法登录"}, status=403)
            user.last_login = timezone.now()
            user.save(update_fields=["last_login"])
            return JsonResponse(
                {"id": user.id, "token": generate_token(user), "is_new": False},
                status=200,
            )
        if not auto_register:
            return JsonResponse(
                {"msg": "当前小红书未绑定账号", "reason": "xhs_unbound"}, status=404
            )
        try:
            with transaction.atomic():
                username = f"xhs_{secrets.token_hex(16)}"
                user = User(username=username, email="")
                user.set_unusable_password()
                user.last_login = timezone.now()
                user.save()
                UserInfo.objects.create(
                    user=user,
                    xhs=openid,
                    nickname=_registration_nickname(body, f"乡友 {user.pk}"),
                )
        except IntegrityError:
            existing = (
                UserInfo.objects.select_related("user").filter(xhs=openid).first()
            )
            if existing is None:
                raise
            user = existing.user
            require_xhs_allowed(user)
            if not user.is_active:
                return JsonResponse({"msg": "此账号无法登录"}, status=403)
            user.last_login = timezone.now()
            user.save(update_fields=["last_login"])
            return JsonResponse(
                {"id": user.id, "token": generate_token(user), "is_new": False},
                status=200,
            )
        return JsonResponse(
            {"id": user.id, "token": generate_token(user), "is_new": True},
            status=200,
        )


class XhsRegister(View):
    """使用指定用户名注册并绑定小红书小程序"""

    def post(self, request):
        body = _decode_json_body(request)
        code = _extract_code(body)
        user_form = UserFormByWechat(body)
        openid = XhsOpenId(code).get_openid()
        if UserInfo.objects.filter(xhs=openid).exists():
            return JsonResponse({"msg": "该小红书已绑定账户"}, status=409)
        if not user_form.is_valid():
            if user_form["username"].errors:
                return JsonResponse({"msg": "用户名重复"}, status=409)
            error_details = [
                f"{field}: {', '.join(errors)}"
                for field, errors in user_form.errors.items()
            ]
            return JsonResponse(
                {"msg": "表单验证失败", "errors": error_details}, status=400
            )
        user = user_form.save(commit=False)
        user.set_unusable_password()
        if not user.email:
            user.email = ""
        try:
            with transaction.atomic():
                user.save()
                # The XHS code verifies only the openid. Phone binding requires SMS verification.
                user_info = UserInfo(
                    user=user,
                    xhs=openid,
                    nickname=_registration_nickname(body, user.username),
                )
                if "avatar" in body:
                    user_info.avatar = upload_avatar(
                        user.id, body["avatar"], suffix="png"
                    )
                user_info.save()
        except IntegrityError:
            if UserInfo.objects.filter(xhs=openid).exists():
                return JsonResponse({"msg": "该小红书已绑定账户"}, status=409)
            raise
        return JsonResponse({"id": user.id, "token": generate_token(user)}, status=200)


def bind_verified_xhs(user, openid, *, overwrite=False):
    require_xhs_allowed(user)
    bindings = UserInfo.objects.filter(user=user)
    try:
        with transaction.atomic():
            info = UserInfo.objects.filter(xhs=openid).first()
            if info is not None and info.pk != user.pk:
                return "该小红书已绑定其他账号"
            if not overwrite:
                bindings = bindings.filter(xhs__in=["", openid])
            updated = bindings.update(xhs=openid)
    except IntegrityError:
        return "该小红书已绑定其他账号"
    return None if updated else "该账户已绑定小红书"


class BindXhs(View):
    """绑定或解绑小红书小程序账号"""

    def put(self, request, id) -> JsonResponse:
        user = check_request_user(request, id)
        if user.pk != id or not user.is_active:
            raise ForbiddenException
        require_xhs_allowed(user)
        body = _decode_json_body(request)
        code = _extract_code(body)
        openid = XhsOpenId(code).get_openid()
        conflict = bind_verified_xhs(
            user, openid, overwrite=body.get("overwrite") is True
        )
        if conflict:
            return JsonResponse({"msg": conflict}, status=409)
        return JsonResponse({}, status=200)

    @transaction.atomic
    def delete(self, request, id) -> JsonResponse:
        user = check_request_user(request, id)
        if user.pk != id or not user.is_active:
            raise ForbiddenException
        require_xhs_allowed(user)
        user = User.objects.select_for_update().get(pk=id)
        info = UserInfo.objects.select_for_update().get(user=user)
        if not info.xhs:
            raise NotBoundXhs(info.nickname)
        if not len(user.email):
            return JsonResponse({"msg": "未绑定邮箱，无法解绑小红书"}, status=403)
        if not user.username.strip() or re.fullmatch(AUTO, user.username, re.I):
            return JsonResponse({"msg": "请先设置可用于登录的用户名"}, status=403)
        if not user.has_usable_password():
            return JsonResponse({"msg": "请先设置登录密码"}, status=403)
        info.xhs = ""
        info.save(update_fields=["xhs"])
        return JsonResponse({}, status=200)
