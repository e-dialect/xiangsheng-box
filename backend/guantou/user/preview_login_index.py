"""Server-local routing hints, never credentials or authorization decisions."""

import json
import os
from pathlib import Path
import stat
import unicodedata

from django.conf import settings
from django.contrib.auth.models import User
from django.utils.crypto import constant_time_compare, salted_hmac

from .preview_wechat import all_imported_bindings, enabled

MAX_BYTES = 16 * 1024 * 1024


def routing_enabled():
    return settings.HINGHWA_ORIGINAL_LOGIN and not settings.DEBUG and enabled()


def index_path():
    db = Path(settings.DATABASES["default"]["NAME"])
    if not db.is_absolute() or settings.SECRET_KEY == "DEFAULT_SECRET_KEY":
        raise ValueError()
    return db.with_name(db.name + ".preview-login.json")


def name_key(username):
    # Reserve spelling variants for registration like the profile editor.
    # The binding below still requires an exact original spelling at login.
    username = unicodedata.normalize("NFKC", username).casefold()
    return salted_hmac(
        "preview-login.name.v1", f"{settings.APP_ID}\0{username}", algorithm="sha256"
    ).hexdigest()


def binding_key(username, source_id, target_id):
    return salted_hmac(
        "preview-login.owner.v1",
        f"{settings.APP_ID}\0{username}\0{source_id}\0{target_id}",
        algorithm="sha256",
    ).hexdigest()


def read_index():
    fd = os.open(index_path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or info.st_size > MAX_BYTES
        ):
            return {}
        data = json.loads(stream.read(MAX_BYTES + 1))
        return data if isinstance(data, dict) else {}


def reserved_login_name(username):
    if not routing_enabled():
        return False
    try:
        return name_key(username) in read_index()
    except (ValueError, OSError, RecursionError):
        return False


def indexed_owner(username):
    # A local account always wins, including on a wrong password or a ban.
    if User.objects.filter(username__iexact=username).exists():
        return None
    key = name_key(username)
    try:
        tag = read_index().get(key)
    except (ValueError, OSError, RecursionError):
        return None
    if not isinstance(tag, list) or not tag:
        return None
    # No names or even numeric source/target IDs on disk. Resolve only on a
    # hit. A copied tag cannot be reassigned to a different name or account.
    rows = all_imported_bindings().filter(metadata__app_id=settings.APP_ID)
    for source, target in rows.values_list("source_id", "target_id").iterator():
        if any(
            constant_time_compare(value, binding_key(username, source, target))
            for value in tag
        ):
            return source, target
    return None
