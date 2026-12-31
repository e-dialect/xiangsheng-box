"""Safe attribution for recordings, replies, profiles and recipient search.

Login identifiers are not public names. Keep the stored value intact so an old
account can still sign in and an owner can edit their own profile.
"""

import re
import unicodedata

from django.db.models import Q

# Old mini-program users have shorter alphanumeric handles. The preview and
# newer WeChat accounts have opaque hex IDs. Never use the phone suffix as a name.
AUTO = (
    r"^(?:preview_(?:wx|archive)_[0-9a-f]{32}|wx_(?:[a-z0-9_-]{8}|[0-9a-f]{32})"
    r"|xhs_[0-9a-f]{32}|phone_(?:[0-9]{4}_[0-9a-f]{8}|[0-9a-f]{14}|[0-9a-f]{32}))$"
)
CONTACT = r"@|https?[:：]|www\.|[0-9](?:[ .()+-]*[0-9]){5,}"
HIDDEN = re.compile(AUTO + "|" + CONTACT, re.I)
OLD_PHONE = re.compile(r"phone_([0-9]{4})_[0-9a-f]{8}", re.I)


def _safe(label):
    text = (label or "").strip()
    normalized = unicodedata.normalize("NFKC", text)
    if HIDDEN.search(normalized):
        return ""
    return text


def public_username(user):
    return _safe(user.username)


def public_name(user):
    if not user:
        return "已注销用户"
    info = getattr(user, "user_info", None)
    candidate = _safe(getattr(info, "nickname", ""))
    phone = OLD_PHONE.fullmatch(user.username or "")
    if phone and candidate == f"乡友{phone[1]}":
        candidate = ""
    if candidate:
        return candidate
    return public_username(user) or f"乡友 {user.pk}"


def visible_search_field(field):
    # Apply before matching, ranking and limiting, so even a partial search
    # cannot match the hidden part of an otherwise public identity.
    allowed = ~Q(**{field + "__iregex": HIDDEN.pattern})
    if field == "user_info__nickname":
        allowed &= ~Q(
            username__iregex=r"^phone_[0-9]{4}_[0-9a-f]{8}$",
            user_info__nickname__regex=r"^乡友[0-9]{4}$",
        )
    return allowed
