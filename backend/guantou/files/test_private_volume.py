import hashlib
import tempfile
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from .models import MediaObject
from .private_storage import private_media_storage, MediaStorageError, PrivateVolume


@override_settings(HINGHWA_MEDIA_COS_BUCKET="")
class PrivateVolumeTests(SimpleTestCase):
    def test_opaque_storage_read_seek_and_cleanup(self):
        body = b"abc123"
        obj = MediaObject(sha256=hashlib.sha256(body).hexdigest(), size=len(body))
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            HINGHWA_MEDIA_PRIVATE_ROOT=tmp
        ):
            storage = private_media_storage()
            for _ in range(2):
                storage.write(obj, body)
            self.assertEqual(storage.read(obj), body)
            self.assertEqual(storage.read(obj, (1, 3)), b"bc1")
            self.assertEqual(storage.path(obj).stat().st_mode & 0o077, 0)
            with self.assertRaises(MediaStorageError):
                storage.write(obj, b"unauthorized")
            storage.delete(obj)
            storage.delete(obj)
            with self.assertRaises(MediaStorageError):
                storage.read(obj)
            obj.sha256 = "../escape"
            with self.assertRaises(MediaStorageError):
                storage.path(obj)
            with override_settings(HINGHWA_MEDIA_COS_BUCKET="other"):
                with self.assertRaises(ImproperlyConfigured):
                    private_media_storage()

    def test_reject_public_and_relative_directories(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            MEDIA_ROOT=Path(tmp) / "public"
        ):
            for name in (tmp, str(Path(tmp) / "public" / "hidden"), "relative"):
                with self.assertRaises(ImproperlyConfigured):
                    PrivateVolume(name)


@override_settings(
    HINGHWA_MEDIA_PRIVATE_ROOT="",
    HINGHWA_MEDIA_COS_BUCKET="fixture-private",
    HINGHWA_MEDIA_COS_REGION="test",
    HINGHWA_MEDIA_COS_SECRET_ID="example",
    HINGHWA_MEDIA_COS_SECRET_KEY="example",
    HINGHWA_MEDIA_COS_PREFIX="managed-media/pxm-test",
)
class PrivateCOSScopeTests(SimpleTestCase):
    def test_all_operations_use_opaque_test_prefix(self):
        from io import BytesIO
        from unittest.mock import patch

        body = b"new asset"
        obj = MediaObject(
            sha256=hashlib.sha256(body).hexdigest(),
            size=len(body),
            content_type="image/png",
        )
        with patch("files.private_storage.CosS3Client") as client:
            storage = private_media_storage()
            storage.write(obj, body)
            api = client.return_value
            stream = api.get_object.return_value.__getitem__.return_value.get_raw_stream
            stream.side_effect = [
                BytesIO(body[2:5]),
                BytesIO(body),
                BytesIO(b"corrupted"),
            ]
            self.assertEqual(storage.read(obj, (2, 4)), body[2:5])
            self.assertEqual(api.get_object.call_args.kwargs["Range"], "bytes=2-4")
            self.assertEqual(storage.read(obj), body)
            with self.assertRaises(MediaStorageError):
                storage.read(obj)
            with self.assertRaises(MediaStorageError):
                storage.read(obj, (0, obj.size))
            storage.delete(obj)
            for method in (api.put_object, api.get_object, api.delete_object):
                self.assertEqual(
                    method.call_args.kwargs["Key"],
                    f"managed-media/pxm-test/{obj.sha256[:2]}/{obj.sha256}",
                )
                self.assertEqual(method.call_args.kwargs["Bucket"], "fixture-private")
            self.assertEqual(api.put_object.call_args.kwargs["ACL"], "private")
            with self.assertRaises(MediaStorageError):
                storage.write(obj, b"corrupted")
            obj.sha256 = "../foreign"
            with self.assertRaises(MediaStorageError):
                storage.delete(obj)

    def test_private_scope_cannot_be_shared_or_escape_to_another_path(self):
        for prefix in (
            "",
            "other",
            "/managed-media",
            "managed-media/../public",
            "managed-media//other",
            "managed-media/pxm*",
        ):
            with self.subTest(prefix=prefix), override_settings(
                HINGHWA_MEDIA_COS_PREFIX=prefix
            ), self.assertRaises(ImproperlyConfigured):
                private_media_storage()
        with override_settings(COS_BUCKET="fixture-private"), self.assertRaises(
            ImproperlyConfigured
        ):
            private_media_storage()
