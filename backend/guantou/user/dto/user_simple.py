from ..models import User
from django.conf import settings
from user.public_identity import public_name


# 返回用户最简单的信息
def user_simple(user: User) -> dict:
    if user is None:
        return {
            "id": None,
            "nickname": "已注销用户",
            "avatar": settings.DEFAULT_AVATAR_URL,
        }
    # Imported and admin-created accounts can lack a profile. Never substitute
    # the login identifier or create a profile during a read.
    info = getattr(user, "user_info", None)
    response = {
        "id": user.id,
        "nickname": public_name(user) if info else f"乡友 {user.pk}",
        "avatar": getattr(info, "avatar", None) or settings.DEFAULT_AVATAR_URL,
    }
    return response
