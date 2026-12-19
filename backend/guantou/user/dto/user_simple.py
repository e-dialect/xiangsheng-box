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
    # 获取用户信息
    info = user.user_info
    response = {
        "id": user.id,
        "nickname": public_name(user),
        "avatar": info.avatar or settings.DEFAULT_AVATAR_URL,
    }
    return response
