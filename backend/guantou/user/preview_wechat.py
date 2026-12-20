"""App-bound aliases for approved legacy identities on the Hinghwa preview."""

import os

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Q
from django.utils.crypto import salted_hmac

from guantou.models import LegacyImportRecord
from user.models import UserInfo
from user.preview_identity_projection import APP_ID
from utils.exceptions.types.bad_request import BadRequestException
from utils.exceptions.types.forbidden import ForbiddenException

SYSTEM = "hinghwa-preview-identity"


def enabled():
    return (
        os.environ.get("BOX_STATION_ENV") == "test"
        and bool(settings.HINGHWA_PREVIEW_API_ORIGIN)
        and settings.PUBLIC_BACKEND_URL.rstrip("/")
        == settings.HINGHWA_PREVIEW_API_ORIGIN
        and bool(APP_ID.fullmatch(settings.APP_ID or ""))
    )


def digest(app_id, openid):
    return salted_hmac(
        "hinghwa-preview-identity.openid.v1", f"{app_id}\0{openid}", algorithm="sha256"
    ).hexdigest()


def all_imported_bindings():
    return LegacyImportRecord.objects.filter(
        source_system=SYSTEM,
        source_table="auth_user",
        target_model="auth.User",
    )


def is_locked_archive(prior, info):
    """Only a pristine, unclaimed projection can be activated for the first time."""
    if (
        prior.action != "created_locked"
        or prior.metadata.get("locked") is not True
        or prior.metadata.get("binding") != "unbound"
        or prior.fingerprint
        or not info
        or info.wechat
        or info.qq
        or info.telephone
    ):
        return False
    user = info.user
    return (
        not user.is_active
        and not user.is_staff
        and not user.is_superuser
        and not user.email
        and not user.last_login
        and not user.has_usable_password()
        and not user.groups.exists()
        and not user.user_permissions.exists()
    )


def password_activated(prior):
    """A verified original account may have no official mini-program binding."""
    return (
        prior.action == "password_verified"
        and prior.metadata.get("locked") is False
        and prior.metadata.get("binding") == "unbound"
        and not prior.fingerprint
    )


def imported_bindings():
    rows = all_imported_bindings()
    if not enabled():
        return rows.none()
    return rows.filter(
        Q(metadata__disabled=False) | Q(metadata__disabled__isnull=True),
        Q(metadata__wechat_revoked=False) | Q(metadata__wechat_revoked__isnull=True),
        Q(metadata__locked=False) | Q(metadata__locked__isnull=True),
        Q(metadata__binding="wechat") | Q(metadata__binding__isnull=True),
        metadata__app_id=settings.APP_ID,
    ).exclude(fingerprint="")


PASSWORD_LOGIN_REQUIRED = "请使用用户名和密码登录"


def require_wechat_allowed(user):
    from user.preview_staff import is_managed_staff

    if is_managed_staff(user):
        raise ForbiddenException(PASSWORD_LOGIN_REQUIRED)


def check_wechat_owner(openid, native, app_id):
    if native is not None:
        require_wechat_allowed(native.user)
    if not enabled() or app_id != settings.APP_ID:
        return
    # A reserved alias cannot be treated as an unbound identity, even if
    # sign-in via that alias has been disabled. Keep OpenIDs app-scoped.
    targets = (
        all_imported_bindings()
        .filter(metadata__app_id=app_id, fingerprint=digest(app_id, openid))
        .values("target_id")
    )
    for owner in User.objects.filter(pk__in=targets):
        require_wechat_allowed(owner)


def mini_program_identity(openid):
    """Resolve only a server-verified OpenID, and never choose between owners."""
    native = UserInfo.objects.select_related("user").filter(wechat=openid).first()
    check_wechat_owner(openid, native, settings.APP_ID)
    if not enabled():
        return native, False
    aliases = set(
        imported_bindings()
        .filter(fingerprint=digest(settings.APP_ID, openid))
        .values_list("target_id", flat=True)
    )
    if not aliases:
        if (
            native
            and all_imported_bindings()
            .filter(target_id=native.pk, fingerprint=digest(settings.APP_ID, openid))
            .exists()
        ):
            return None, False
        if (
            native
            and all_imported_bindings()
            .filter(target_id=native.pk)
            .exclude(metadata__app_id=settings.APP_ID)
            .exists()
        ):
            raise BadRequestException("微信登录绑定应用已变化，请联系站点管理员")
        return native, False
    if len(aliases) != 1 or (native and native.pk not in aliases):
        raise BadRequestException("微信登录绑定存在冲突，请联系站点管理员")
    # The imported alias can never grant access to administrative accounts.
    info = (
        UserInfo.objects.select_related("user")
        .filter(
            pk=aliases.pop(),
            user__is_staff=False,
            user__is_superuser=False,
            wechat__in=["", openid],
        )
        .first()
    )
    if not info:
        raise BadRequestException("微信登录绑定状态异常，请联系站点管理员")
    return info, True


def authorize_imported_exchange(info, fingerprint):
    return (
        not info.user.is_staff
        and not info.user.is_superuser
        and (not info.wechat or digest(settings.APP_ID, info.wechat) == fingerprint)
        and imported_bindings()
        .filter(target_id=info.pk, fingerprint=fingerprint)
        .exists()
    )


def authorize_native_exchange(info):
    if not enabled():
        return True
    try:
        current, imported = mini_program_identity(info.wechat)
    except (BadRequestException, ForbiddenException):
        return False
    return current is not None and current.pk == info.pk and not imported


def imported_wechat_bound(info):
    return imported_bindings().filter(target_id=info.pk).exists()


def is_original_account(user):
    if not enabled() or not user.is_active or user.is_staff or user.is_superuser:
        return False
    return (
        all_imported_bindings()
        .filter(
            Q(metadata__disabled=False) | Q(metadata__disabled__isnull=True),
            target_id=user.pk,
            metadata__app_id=settings.APP_ID,
            metadata__locked=False,
            action__in=("created", "activated", "password_verified"),
        )
        .exists()
    )


def disable_imported_wechat(info):
    for binding in imported_bindings().select_for_update().filter(target_id=info.pk):
        # The owner revoked only the WeChat method. Account-wide blocks
        # continue to use "disabled" and apply to both entry points.
        binding.metadata = {**binding.metadata, "wechat_revoked": True}
        binding.save(update_fields=["metadata"])
