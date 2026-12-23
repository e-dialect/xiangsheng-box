import os
import tempfile
from pathlib import Path

import demjson3
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_safe

from guantou.models import RecordingMedia
from files.recording_media import media_url, recording_url_id
from user.tokens import get_authorization_token, token_check
from utils.exceptions.types.bad_request import BadRequestException
from utils.exceptions.types.service_unavailable import ServiceUnavailableException

from .assets import (
    AssetConflict,
    InvalidUpload,
    asset_url,
    create_asset,
    managed_upload_enabled,
    managed_url_id,
    normalized_image,
    quarantine_asset,
    scope_allows,
)
from .models import MediaAsset
from .private_storage import MediaStorageError
from .audio_processing import (
    AudioCapabilityUnavailable,
    AudioDecodeError,
    AudioProcessingError,
    normalize_audio_to_mp3,
)
from .storage import (
    delete_file,
    legacy_public_file_path,
    logical_key_from_url,
    random_str,
    upload_file,
)

ALLOWED_AUDIO_CONTENT_TYPES = frozenset(
    {
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/wave",
        "audio/x-wav",
        "audio/mp4",
        "audio/x-m4a",
        "audio/m4a",
        "audio/webm",
        "audio/ogg",
    }
)

ALLOWED_AUDIO_EXTENSIONS = frozenset({"mp3", "wav", "m4a", "webm", "ogg"})

GENERIC_BINARY_CONTENT_TYPES = frozenset({"", "application/octet-stream"})

MAX_AUDIO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


def file_extension(uploaded_file, file_type):
    name = getattr(uploaded_file, "name", "")
    if "." in name:
        return name.rsplit(".", 1)[-1]
    if file_type == "image":
        return "png"
    if file_type == "video":
        return "mp4"
    return "mp3"


def validate_audio_format(uploaded_file):
    content_type = (
        str(uploaded_file.content_type or "").split(";", 1)[0].strip().lower()
    )
    ext = file_extension(uploaded_file, "audio").lower()
    if content_type not in ALLOWED_AUDIO_CONTENT_TYPES | GENERIC_BINARY_CONTENT_TYPES:
        raise BadRequestException("不支持的音频格式")
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise BadRequestException("不支持的音频格式")
    if uploaded_file.size > MAX_AUDIO_SIZE_BYTES:
        raise BadRequestException("音频文件大小不能超过 5 MB")


def is_audio_upload(uploaded_file, file_type):
    ext = file_extension(uploaded_file, file_type).lower()
    return file_type == "audio" or ext in ALLOWED_AUDIO_EXTENSIONS


@csrf_exempt
def files(request):
    user = token_check(get_authorization_token(request))
    if not user or not user.is_active:
        return JsonResponse({}, status=401)
    enabled = managed_upload_enabled()
    if request.method == "POST":
        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            return JsonResponse({"msg": "缺少文件"}, status=400)
        purpose = request.POST.get("purpose", "general")
        if enabled and purpose not in {"general", "avatar", "recording", "collection"}:
            return JsonResponse({"msg": "不支持的媒体用途"}, status=400)
        file_type = str(uploaded_file.content_type or "application/octet-stream").split(
            "/"
        )[0]
        audio_upload = (
            purpose == "recording"
            if enabled and purpose != "general"
            else is_audio_upload(uploaded_file, file_type)
        )
        suffix = file_extension(uploaded_file, file_type).lower()
        if audio_upload:
            validate_audio_format(uploaded_file)
            # A temporary file is required by the encoder. Never write new audio
            # under MEDIA_ROOT or send it to the publicly served COS namespace.
            # The encoder reopens the path on Windows. Unlink it on context exit.
            with tempfile.NamedTemporaryFile(
                suffix=".mp3", delete_on_close=False
            ) as normalized:
                try:
                    duration_ms = normalize_audio_to_mp3(uploaded_file, normalized.name)
                except AudioDecodeError as exc:
                    raise BadRequestException("无法解析音频文件") from exc
                except AudioCapabilityUnavailable as exc:
                    raise ServiceUnavailableException(str(exc)) from exc
                except AudioProcessingError as exc:
                    raise ServiceUnavailableException("音频处理服务暂不可用") from exc
                if os.path.getsize(normalized.name) > MAX_AUDIO_SIZE_BYTES:
                    raise BadRequestException("转码后的音频不能超过 5 MB")
                body = Path(normalized.name).read_bytes()
                if enabled:
                    try:
                        managed = create_asset(
                            owner=user,
                            duration_ms=duration_ms,
                            body=body,
                            kind=MediaAsset.Kind.AUDIO,
                            content_type="audio/mpeg",
                        )
                    except InvalidUpload as exc:
                        raise BadRequestException(str(exc)) from exc
                    except (MediaStorageError, ImproperlyConfigured) as exc:
                        raise ServiceUnavailableException(
                            "私有媒体存储暂不可用"
                        ) from exc
                    asset = managed.recording_media
                else:
                    asset = RecordingMedia.objects.create(
                        owner=user,
                        duration_ms=duration_ms,
                        content=body,
                    )
            return JsonResponse(
                {"url": media_url(asset.id), "duration_ms": duration_ms}
            )
        if enabled:
            try:
                body, content_type = normalized_image(uploaded_file)
                asset = create_asset(
                    owner=user,
                    body=body,
                    content_type=content_type,
                    kind=MediaAsset.Kind.IMAGE,
                )
            except InvalidUpload as exc:
                raise BadRequestException(str(exc)) from exc
            except (MediaStorageError, ImproperlyConfigured) as exc:
                raise ServiceUnavailableException("私有媒体存储暂不可用") from exc
            return JsonResponse({"url": asset_url(asset.id)})
        day = timezone.now().strftime("%Y/%m/%d")
        key = f"files/{file_type}/{user.id}/{day}/{random_str(15)}.{suffix}"
        try:
            path = legacy_public_file_path(key, for_upload=True)
        except (RuntimeError, ValueError):
            raise BadRequestException("文件名称或类型无效")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            for chunk in uploaded_file.chunks():
                f.write(chunk)
        return JsonResponse({"url": upload_file(str(path), key)}, status=200)
    if request.method == "DELETE":
        try:
            body = demjson3.decode(request.body)
            url = body.get("url")
            managed_id = managed_url_id(url)
            recording_id = recording_url_id(url)
            if managed_id or recording_id:
                try:
                    asset = (
                        MediaAsset.objects.get(pk=managed_id)
                        if managed_id
                        else MediaAsset.objects.get(recording_media_id=recording_id)
                    )
                    if asset.owner_id != user.id or not scope_allows(
                        request, asset.dialect_id
                    ):
                        raise MediaAsset.DoesNotExist
                    quarantine_asset(asset.id, owner_id=user.id)
                except MediaAsset.DoesNotExist:
                    return JsonResponse({}, status=404)
                except AssetConflict as exc:
                    return JsonResponse({"message": str(exc)}, status=409)
                return JsonResponse({}, status=200)
            if enabled:
                return JsonResponse(
                    {"msg": "历史文件需要在管理后台核验引用"}, status=409
                )
            file_key = logical_key_from_url(url)
        except (AttributeError, KeyError, TypeError, ValueError):
            return JsonResponse({"msg": "文件地址无效"}, status=400)
        user_id = file_key.split("/")[2]
        if user.id != int(user_id) and not user.is_superuser:
            return JsonResponse({}, status=401)
        try:
            path = legacy_public_file_path(file_key)
        except (OSError, RuntimeError, ValueError):
            return JsonResponse({}, status=404)
        path.unlink()
        delete_file(file_key)
        return JsonResponse({}, status=200)
    return JsonResponse({}, status=405)


FILE_CONTENT_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "mp3": "audio/mpeg",
}


@require_safe
def open_file_url(request, type, id, Y, M, D, X):
    try:
        path = legacy_public_file_path(f"files/{type}/{id}/{Y}/{M}/{D}/{X}")
        body = path.read_bytes() if request.method == "GET" else b""
        size = len(body) if request.method == "GET" else path.stat().st_size
    except (OSError, RuntimeError, ValueError):
        return JsonResponse({}, status=404)
    ext = X.rsplit(".", 1)[-1].lower() if "." in X else ""
    content_type = FILE_CONTENT_TYPES.get(ext, "application/octet-stream")
    response = HttpResponse(body, content_type=content_type)
    response["Content-Length"] = size
    response["X-Content-Type-Options"] = "nosniff"
    if not content_type.startswith("image/"):
        response["Content-Disposition"] = f"attachment; filename={X}"
    return response
