from ..models import User
from django.conf import settings
from django.utils.timezone import localtime

from user.preview_wechat import imported_wechat_bound, is_original_account
from user.public_identity import public_name, public_username


def dialect_ref(dialect):
    if dialect is None:
        return None
    return {
        "id": dialect.id,
        "name": dialect.name,
        "code": dialect.code,
        "qualified_code": dialect.qualified_code,
        "sort_order": dialect.sort_order,
    }


# 返回用户除了 密码 以外的全部信息
def user_all(user: User, *, private=False) -> dict:
    if user is None:
        return {
            "id": None,
            "username": "deleted-user",
            "nickname": "已注销用户",
            "avatar": settings.DEFAULT_AVATAR_URL,
            "primary_dialect": None,
        }
    # 获取用户信息
    info = user.user_info
    response = {
        "id": user.id,
        "username": user.username if private else public_username(user),
        "nickname": info.nickname if private else public_name(user),
        "avatar": info.avatar or settings.DEFAULT_AVATAR_URL,
        "primary_dialect": dialect_ref(info.primary_dialect),
    }

    if private:
        if is_original_account(user):
            response["original_account"] = True
            from guantou.models import LegacyImportRecord
            from user.preview_history import SYSTEM, PROFILE

            receipt = (
                LegacyImportRecord.objects.filter(
                    source_system=SYSTEM,
                    source_table=PROFILE,
                    target_model=info._meta.label,
                    target_id=user.pk,
                    metadata__owner=user.pk,
                )
                .values_list("metadata", flat=True)
                .first()
                or {}
            )
            # These are display hints only. Do not treat an old contact as a
            # verified recovery address or overwrite a new local binding.
            hints = {k: receipt[k] for k in ("mail", "phone") if receipt.get(k)}
            if hints:
                response["original_contact_hint"] = hints
        if info.legacy_location:
            response["original_pronunciation_area"] = "".join(
                str(info.legacy_location.get(key) or "")[:64]
                for key in ("county", "town")
            )
        response.update(
            {
                "email": user.email,
                "telephone": info.telephone,
                "registration_time": localtime(user.date_joined).__format__(
                    "%Y-%m-%d %H:%M:%S"
                ),
                "birthday": info.birthday.isoformat() if info.birthday else None,
                "is_admin": user.is_superuser,
                "is_staff": user.is_staff,
                "wechat": bool(info.wechat) or imported_wechat_bound(info),
                "xhs": bool(info.xhs),
                "has_password": user.has_usable_password(),
                "followed_dialects": [
                    dialect_ref(dialect) for dialect in info.followed_dialects.all()
                ],
                "login_time": (
                    localtime(user.last_login).__format__("%Y-%m-%d %H:%M:%S")
                    if user.last_login
                    else ""
                ),
            }
        )
    return response
