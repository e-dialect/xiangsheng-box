import re
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone

from utils.exceptions.types.bad_request import BadRequestException
from utils.exceptions.types.not_found import NotFoundException
from user.archive_settings import archive_media_host
from files.assets import managed_upload_enabled, managed_url_id
from files.storage import download_file, logical_key_from_url, random_str

ARCHIVE_HOST = archive_media_host()
DEFAULT_AVATAR = f"https://{ARCHIVE_HOST}/website/默认头像.jpg"
TRUSTED_AVATAR_DOMAINS = {
    "api.pxm.example.invalid",
    ARCHIVE_HOST,
    "cos.test.example.invalid",
    "dummyimage.com",
}
LOCAL_AVATAR_HOSTS = {
    "localhost",
    "127.0.0.1",
}
WECHAT_AVATAR_HOSTS = {"thirdwx.qlogo.cn", "wx.qlogo.cn"}
IMAGE_NAME = r"[A-Za-z0-9_.-]+\.(?:jpe?g|png|gif|webp)"
LEGACY_UPLOAD = re.compile(
    rf"/files/(?:image|download)/[0-9]+/(?P<date>[0-9]{{4}}/[0-9]{{2}}/[0-9]{{2}}/)?{IMAGE_NAME}",
    re.IGNORECASE,
)
WECHAT_AVATAR = re.compile(r"/(?:mmopen|mmhead)/[A-Za-z0-9_/-]+/[0-9]+")
DUMMY_AVATAR = re.compile(
    r"/[0-9]{1,4}x[0-9]{1,4}(?:/[0-9A-Fa-f]{3,8}){0,2}(?:\.(?:jpe?g|png|gif|webp))?"
)


def is_trusted_avatar_url(avatar):
    if not isinstance(avatar, str):
        return False
    try:
        parsed = urlsplit(avatar)
        host = parsed.hostname
        port = parsed.port
        if (
            parsed.scheme not in {"http", "https"}
            or not host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or "%" in parsed.path
            or "\\" in parsed.path
            or "//" in parsed.path
            or (
                host not in LOCAL_AVATAR_HOSTS | WECHAT_AVATAR_HOSTS
                and parsed.scheme != "https"
            )
        ):
            return False
        if host in WECHAT_AVATAR_HOSTS:
            return port is None and bool(WECHAT_AVATAR.fullmatch(parsed.path))
        if host == "dummyimage.com":
            return port is None and bool(DUMMY_AVATAR.fullmatch(parsed.path))

        try:
            key = logical_key_from_url(avatar)
        except ValueError:
            upload = LEGACY_UPLOAD.fullmatch(parsed.path)
            return (
                (
                    host in LOCAL_AVATAR_HOSTS
                    or (host in TRUSTED_AVATAR_DOMAINS and port is None)
                )
                and not parsed.query
                and upload is not None
                and bool(
                    upload.group("date")
                    or host in {ARCHIVE_HOST, "cos.test.example.invalid"}
                )
            )
        _, file_type, *_, filename = key.split("/")
        return file_type in {"image", "download"} and bool(
            re.fullmatch(IMAGE_NAME, filename, re.IGNORECASE)
        )
    except ValueError:
        return False


def upload_avatar(user_id, avatar, suffix="png"):
    if not avatar:
        return ""
    if avatar in (DEFAULT_AVATAR, settings.DEFAULT_AVATAR_URL):
        return avatar
    if managed_url_id(avatar) is not None or is_trusted_avatar_url(avatar):
        return avatar
    try:
        host = urlsplit(avatar).hostname if isinstance(avatar, str) else None
    except ValueError:
        host = None
    known_hosts = TRUSTED_AVATAR_DOMAINS | LOCAL_AVATAR_HOSTS | WECHAT_AVATAR_HOSTS
    known_hosts.add(urlsplit(settings.PUBLIC_BACKEND_URL).hostname)
    if managed_upload_enabled() or not host or host in known_hosts:
        raise BadRequestException("请选择已上传的头像图片")

    filename = f"{timezone.now().strftime('%Y_%m_%d')}_{random_str(15)}.{suffix}"
    url = download_file(avatar, "download", str(user_id), filename)
    if url is None:
        raise NotFoundException("头像上传失败")
    return url
