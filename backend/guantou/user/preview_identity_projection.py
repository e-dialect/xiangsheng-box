"""Small, strict contract for an approved legacy account projection."""

import json
import re
import unicodedata
from urllib.parse import urlsplit

from user.archive_settings import archive_media_host, archive_source_ids

FORMAT = "hinghwa-test-account-projection-v1"
APP_ID = re.compile(r"wx[0-9a-f]{16}")
OPENID = re.compile(r"[A-Za-z0-9_-]{28}")
SHA = re.compile(r"[0-9a-f]{64}")
SENSITIVE_NICKNAME = re.compile(
    r"@|https?[:：]|www\.|\d(?:[ .()-]*\d){5,}|^[0-9_+-]+$", re.IGNORECASE
)
IMAGE_PATH = re.compile(
    r"/files/(?:image|download)/[0-9]+/(?:[0-9]{4}/[0-9]{2}/[0-9]{2}/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:png|jpe?g|webp|gif)",
    re.IGNORECASE,
)
AVATAR_HOST = archive_media_host()
AVATAR_DEFAULT = f"https://{AVATAR_HOST}/website/默认头像.jpg"
CONTRIBUTION_TABLES = {"word_word", "word_pronunciation", "article_article"}
MAX_BYTES = 4 * 1024 * 1024


def nickname(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if (
        not value
        or len(value) > 100
        or SENSITIVE_NICKNAME.search(unicodedata.normalize("NFKC", value))
        or any(unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in value)
    ):
        return ""
    return value


def avatar(value):
    if (
        not isinstance(value, str)
        or len(value) > 200
        or any(c.isspace() for c in value)
    ):
        return ""
    if value == AVATAR_DEFAULT:
        return value
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    if (
        parsed.scheme == "https"
        and parsed.netloc == AVATAR_HOST
        and not parsed.query
        and not parsed.fragment
        and IMAGE_PATH.fullmatch(parsed.path)
    ):
        return value
    return ""


def _unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("投影包含重复字段")
    return value


def _source_id(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError("投影来源编号无效")
    return value


def parse(raw):
    book_source, _ = archive_source_ids()
    if len(raw) > MAX_BYTES:
        raise ValueError("投影文件过大")
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_fields)
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise ValueError("投影必须是合法 JSON") from error
    if not isinstance(obj, dict) or set(obj) != {
        "format",
        "source_app_id",
        "snapshot_sha256",
        "accounts",
        "contributions",
    }:
        raise ValueError("投影字段不符合最小身份格式")
    if (
        obj["format"] != FORMAT
        or not isinstance(obj["source_app_id"], str)
        or not APP_ID.fullmatch(obj["source_app_id"])
        or not isinstance(obj["snapshot_sha256"], str)
        or not SHA.fullmatch(obj["snapshot_sha256"])
        or not isinstance(obj["accounts"], list)
        or not isinstance(obj["contributions"], list)
    ):
        raise ValueError("身份投影版次或结构无效")
    owners, openids = {}, set()
    allowed = {
        "source_id",
        "binding",
        "openid",
        "nickname",
        "nickname_visibility",
        "avatar",
        "primary_dialect",
    }
    for row in obj["accounts"]:
        if not isinstance(row, dict) or row.keys() - allowed or "source_id" not in row:
            raise ValueError("账户投影含有不允许的字段")
        key = _source_id(row["source_id"])
        binding = row.get("binding", "wechat")
        openid = row.get("openid")
        if key == book_source or key in owners or binding not in ("wechat", "unbound"):
            raise ValueError("账户投影含机构、重复或不规范的绑定记录")
        if binding == "wechat":
            if (
                not isinstance(openid, str)
                or not OPENID.fullmatch(openid)
                or openid in openids
            ):
                raise ValueError("账户投影含重复或不规范的微信标识")
            openids.add(openid)
        elif "openid" in row:
            raise ValueError("未绑定档案不能传入微信标识")
        region = row.get("primary_dialect")
        if region is not None and (
            not isinstance(region, str)
            or len(region) > 128
            or not region.startswith("闽.莆仙.")
        ):
            raise ValueError("主方言必须是明确的莆仙口音限定码")
        visibility = row.get("nickname_visibility", "private")
        if visibility not in ("public", "private"):
            raise ValueError("昵称公开范围无效")
        owners[key] = {
            "source_id": key,
            "binding": binding,
            "openid": openid,
            "nickname": nickname(row.get("nickname")) if visibility == "public" else "",
            "avatar": avatar(row.get("avatar")),
            "primary_dialect": region,
        }
    claims = set()
    for row in obj["contributions"]:
        if not isinstance(row, dict) or set(row) != {
            "table",
            "source_id",
            "creator_source_id",
        }:
            raise ValueError("公共贡献投影含有不允许的字段")
        key, user = _source_id(row["source_id"]), _source_id(row["creator_source_id"])
        table = row["table"]
        if (
            not isinstance(table, str)
            or table not in CONTRIBUTION_TABLES
            or user not in owners
            or (table, key) in claims
        ):
            raise ValueError("公开贡献投影包含未知来源、无权属或重复条目")
        claims.add((table, key))
    obj["accounts"] = sorted(owners.values(), key=lambda row: row["source_id"])
    obj["contributions"].sort(key=lambda row: (row["table"], row["source_id"]))
    return obj
