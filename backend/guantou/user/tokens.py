import datetime

import jwt
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from utils.exceptions.types.forbidden import ForbiddenException, OnlyAdminException
from utils.exceptions.types.unauthorized import (
    InvalidTokenException,
    OutdatedException,
    UnauthorizedException,
)


def get_authorization_token(request):
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return ""
    return token.strip()


def _staff_stamp(user):
    # Keep the password verifier and the Django session hash out of the JWT.
    # A pre-promotion app session cannot inherit a newly issued admin role.
    flags = (int(user.is_staff), int(user.is_superuser))
    return salted_hmac(
        "xiangsheng-box.staff-session.v1",
        f"{user.pk}:{flags}:{user.password}",
        algorithm="sha256",
    ).hexdigest()


def _check_user(token, user_id=0):
    if not token:
        raise UnauthorizedException()

    try:
        info = jwt.decode(token, settings.JWT_KEY, algorithms=["HS256"])
    except Exception as exc:
        raise InvalidTokenException() from exc

    if not {"id", "exp", "username"}.issubset(info):
        raise InvalidTokenException()

    try:
        user = User.objects.get(id=info["id"], is_active=True)
    except User.DoesNotExist as exc:
        raise InvalidTokenException() from exc

    if info["exp"] < timezone.now().timestamp():
        raise OutdatedException()
    if user.username != info["username"]:
        raise InvalidTokenException()
    if user.is_staff or user.is_superuser:
        from user.preview_staff import is_managed_staff, verified_source

        if is_managed_staff(user) and verified_source(user) is None:
            raise InvalidTokenException()
        tag = info.get("staff_session")
        if not isinstance(tag, str) or not constant_time_compare(
            tag, _staff_stamp(user)
        ):
            raise InvalidTokenException()
    elif "staff_session" in info:
        raise InvalidTokenException()
    if user_id == -1 and not user.is_superuser:
        raise OnlyAdminException()
    if user_id > 0 and user.id != user_id and not user.is_superuser:
        raise ForbiddenException()
    return user


def token_pass(token, user_id=0):
    _check_user(token, user_id)
    return token


def token_user(token):
    return _check_user(token)


def token_check(token, required_user_id=0):
    try:
        user = _check_user(token)
        if required_user_id in (0, user.pk) or user.is_superuser:
            return user
        return 0
    except Exception:
        return 0


def generate_token(user: User):
    payload = {
        "username": user.username,
        "id": user.id,
        "exp": (timezone.now() + datetime.timedelta(days=7)).timestamp(),
    }
    if user.is_staff or user.is_superuser:
        payload["staff_session"] = _staff_stamp(user)
    return jwt.encode(payload, settings.JWT_KEY, algorithm="HS256")


def get_request_user(request):
    try:
        request.user = token_user(get_authorization_token(request))
    except Exception:
        request.user = AnonymousUser()
    return request.user


def check_request_user(request, user_id, message="无权操作！"):
    user = get_request_user(request)
    if user.id != user_id and not user.is_superuser:
        raise ForbiddenException(message)
    return user
