"""Private media. Public URLs and bucket names do not enter API responses."""

import hashlib
import os
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from qcloud_cos import CosConfig, CosS3Client
from qcloud_cos.cos_exception import CosClientError, CosServiceError
from urllib3.exceptions import HTTPError


class MediaStorageError(RuntimeError):
    pass


class PrivateMediaStorage:
    def __init__(self):
        self.bucket = getattr(settings, "HINGHWA_MEDIA_COS_BUCKET", "")
        region = getattr(settings, "HINGHWA_MEDIA_COS_REGION", "")
        secret_id = getattr(settings, "HINGHWA_MEDIA_COS_SECRET_ID", "")
        secret_key = getattr(settings, "HINGHWA_MEDIA_COS_SECRET_KEY", "")
        if not all(
            (self.bucket, region, secret_id, secret_key)
        ) or self.bucket == getattr(settings, "COS_BUCKET", ""):
            raise ImproperlyConfigured("受控媒体需要独立私有 COS 桶")
        self.prefix = getattr(settings, "HINGHWA_MEDIA_COS_PREFIX", "managed-media")
        if not re.fullmatch(
            r"managed-media(?:/[a-z0-9][a-z0-9_-]{0,62})*", self.prefix
        ):
            raise ImproperlyConfigured("受控文件路径必须位于 managed-media 私有目录内")
        self.client = CosS3Client(
            CosConfig(
                Region=region,
                SecretId=secret_id,
                SecretKey=secret_key,
                Scheme="https",
                Timeout=10,
            )
        )

    def key(self, obj):
        if not re.fullmatch("[0-9a-f]{64}", obj.sha256):
            raise MediaStorageError("无效的内容标识")
        return f"{self.prefix}/{obj.sha256[:2]}/{obj.sha256}"

    def write(self, obj, body):
        if len(body) != obj.size or hashlib.sha256(body).hexdigest() != obj.sha256:
            raise MediaStorageError("私有文件内容与标识不符")
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=self.key(obj),
                Body=body,
                ContentType=obj.content_type,
                ACL="private",
                EnableMD5=True,
            )
        except (CosClientError, CosServiceError) as exc:
            raise MediaStorageError("私有媒体写入失败") from exc

    def read(self, obj, byte_range=None):
        if byte_range is not None and not (
            0 <= byte_range[0] <= byte_range[1] < obj.size
        ):
            raise MediaStorageError("私有媒体读取范围无效")
        args = {"Range": f"bytes={byte_range[0]}-{byte_range[1]}"} if byte_range else {}
        try:
            response = self.client.get_object(
                Bucket=self.bucket, Key=self.key(obj), **args
            )
            body = response["Body"].get_raw_stream()
            expected = byte_range[1] - byte_range[0] + 1 if byte_range else obj.size
            try:
                payload = body.read(expected + 1)
            finally:
                body.close()
            if len(payload) != expected:
                raise MediaStorageError("私有媒体内容长度异常")
            if not byte_range and hashlib.sha256(payload).hexdigest() != obj.sha256:
                raise MediaStorageError("私有媒体校验失败")
            return payload
        except (CosClientError, CosServiceError, OSError, HTTPError) as exc:
            raise MediaStorageError("私有媒体读取失败") from exc

    def delete(self, obj):
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self.key(obj))
        except (CosClientError, CosServiceError) as exc:
            raise MediaStorageError("私有媒体清除失败") from exc


def private_media_storage():
    """Never fall back between storage backends after an I/O error."""
    directory = getattr(settings, "HINGHWA_MEDIA_PRIVATE_ROOT", "")
    if not directory:
        return PrivateMediaStorage()
    if settings.HINGHWA_MEDIA_COS_BUCKET:
        raise ImproperlyConfigured("受控媒体只能配置一个写入位置")
    return PrivateVolume(directory)


class PrivateVolume:
    """A separate, non-served RWO directory for an isolated test site."""

    def __init__(self, directory):
        path = Path(directory)
        self.root = path.resolve()
        public_dirs = [
            Path(s).resolve() for s in (settings.MEDIA_ROOT, settings.STATIC_ROOT) if s
        ]
        if not path.is_absolute() or any(
            self.root.is_relative_to(s) or s.is_relative_to(self.root)
            for s in public_dirs
        ):
            raise ImproperlyConfigured("受控媒体目录必须独立于公开目录")

    def path(self, obj):
        if not re.fullmatch("[a-f0-9]{64}", obj.sha256):
            raise MediaStorageError("无效的媒体摘要")
        target = self.root / "managed-media" / obj.sha256[:2] / obj.sha256
        if not target.resolve().is_relative_to(self.root):
            raise MediaStorageError("无效的媒体目录")
        return target

    def write(self, obj, body):
        if len(body) != obj.size or hashlib.sha256(body).hexdigest() != obj.sha256:
            raise MediaStorageError("受控媒体完整性校验失败")
        path = self.path(obj)
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                try:
                    tmp.write(body)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    os.replace(tmp.name, path)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
        except OSError as exc:
            raise MediaStorageError("私有媒体写入失败") from exc

    def read(self, obj, byte_range=None):
        first, last = byte_range or (0, obj.size - 1)
        if not (0 <= first <= last < obj.size):
            raise MediaStorageError("私有媒体读取范围无效")
        try:
            with self.path(obj).open("rb") as f:
                if os.fstat(f.fileno()).st_size != obj.size:
                    raise MediaStorageError("私有媒体内容长度异常")
                f.seek(first)
                data = f.read(last - first + 1)
                if len(data) != last - first + 1:
                    raise MediaStorageError("私有媒体内容长度异常")
                return data
        except OSError as exc:
            raise MediaStorageError("私有媒体读取失败") from exc

    def delete(self, obj):
        try:
            self.path(obj).unlink(missing_ok=True)
        except OSError as exc:
            raise MediaStorageError("私有媒体清除失败") from exc
