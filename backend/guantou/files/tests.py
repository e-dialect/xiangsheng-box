import json
import os
import shutil
import tempfile
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from PIL import Image
from files.storage import upload_file

from files.audio_processing import (
    AudioCapabilityUnavailable,
    AudioDecodeError,
    missing_audio_binaries,
    normalize_audio_to_mp3,
    probe_audio_capability,
)

from user.tokens import generate_token


def bearer(user):
    return f"Bearer {generate_token(user)}"


class FileApiTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.user = User.objects.create_user(username="collector", password="pw")
        self.client = Client()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def _auth_headers(self):
        return {"HTTP_AUTHORIZATION": bearer(self.user)}

    @patch("files.views.upload_file")
    def test_upload_requires_auth_and_returns_url(self, upload_file):
        upload_file.return_value = (
            "https://cos.test.example.invalid/files/image/1/x.png"
        )
        file = SimpleUploadedFile("cover.png", b"image", content_type="image/png")
        response = self.client.post("/files", {"file": file})
        self.assertEqual(response.status_code, 401)
        response = self.client.post(
            "/files",
            {"file": file},
            **self._auth_headers(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["url"], upload_file.return_value)

    @patch("files.views.upload_file")
    def test_upload_rejects_legacy_token_header(self, upload_file):
        upload_file.return_value = (
            "https://cos.test.example.invalid/files/image/1/x.png"
        )
        file = SimpleUploadedFile("cover.png", b"image", content_type="image/png")

        response = self.client.post(
            "/files",
            {"file": file},
            HTTP_TOKEN=generate_token(self.user),
        )

        self.assertEqual(response.status_code, 401)

    # --- Audio validation tests ---

    def test_reject_non_whitelist_content_type(self):
        file = SimpleUploadedFile("song.flac", b"fake-audio", content_type="audio/flac")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 400)

    def test_reject_non_whitelist_extension(self):
        file = SimpleUploadedFile("song.exe", b"fake-audio", content_type="audio/mpeg")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 400)

    @patch("files.views.upload_file")
    @patch("files.views.normalize_audio_to_mp3", return_value=5000)
    def test_browser_recording_formats_are_normalized(
        self, normalize_audio, upload_file
    ):
        upload_file.return_value = "https://example.test/voice.mp3"
        for name, mime in (
            ("voice.webm", "audio/webm;codecs=opus"),
            ("blob", "audio/webm"),
            ("voice.ogg", "audio/ogg;codecs=opus"),
        ):
            with self.subTest(name=name, mime=mime):
                file = SimpleUploadedFile(name, b"browser-audio", content_type=mime)
                response = self.client.post(
                    "/files", {"file": file}, **self._auth_headers()
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["duration_ms"], 5000)
        self.assertEqual(normalize_audio.call_count, 3)

    @patch(
        "files.views.normalize_audio_to_mp3", side_effect=AudioDecodeError("invalid")
    )
    def test_browser_recording_still_requires_decodable_audio(self, normalize_audio):
        file = SimpleUploadedFile("voice.webm", b"not-audio", content_type="audio/webm")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "无法解析音频文件")
        normalize_audio.assert_called_once()

    def test_normalized_audio_bytes_only_use_the_protected_endpoint(self):
        # Exercise the actual upload / byte-serving boundary with a deterministic encoder.
        # The codec capability/format contract is covered independently below.
        def encode(source, destination):
            with open(destination, "wb") as output:
                output.write(b"normalized fixture")
            return 750

        with patch("files.views.normalize_audio_to_mp3", side_effect=encode), patch(
            "files.views.upload_file"
        ) as public_upload:
            upload = self.client.post(
                "/files",
                {
                    "file": SimpleUploadedFile(
                        "recording.wav",
                        b"test source",
                        content_type="audio/wav",
                    )
                },
                **self._auth_headers(),
            )
        self.assertEqual(upload.status_code, 200)
        from urllib.parse import urlsplit

        path = urlsplit(upload.json()["url"]).path
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.get(path, **self._auth_headers()).content, b"normalized fixture"
        )
        public_upload.assert_not_called()
        self.assertEqual(os.listdir(self.media_root), [])

    def test_reject_oversized_audio(self):
        big_data = b"x" * (5 * 1024 * 1024 + 1)  # just over 5 MB
        file = SimpleUploadedFile("big.mp3", big_data, content_type="audio/mpeg")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 400)

    @patch(
        "files.views.normalize_audio_to_mp3",
        side_effect=AudioDecodeError("invalid"),
    )
    def test_reject_undecodable_audio_with_validation_error(self, normalize_audio):
        file = SimpleUploadedFile("fake.mp3", b"not-audio", content_type="audio/mpeg")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "无法解析音频文件")
        normalize_audio.assert_called_once()

    @patch("files.views.upload_file")
    @patch(
        "files.views.normalize_audio_to_mp3",
        side_effect=AudioCapabilityUnavailable(("ffmpeg", "ffprobe")),
    )
    def test_audio_upload_reports_missing_server_capability(
        self, normalize_audio, upload_file
    ):
        file = SimpleUploadedFile("voice.mp3", b"fake-audio", content_type="audio/mpeg")

        response = self.client.post("/files", {"file": file}, **self._auth_headers())

        self.assertEqual(response.status_code, 503)
        payload = response.json()
        self.assertEqual(
            payload["message"],
            "音频处理服务暂不可用（缺少 ffmpeg、ffprobe）",
        )
        self.assertEqual(payload["code"], 503)
        self.assertEqual(payload["data"], {})
        self.assertTrue(payload["request_id"])
        normalize_audio.assert_called_once()
        upload_file.assert_not_called()

    @patch("files.views.upload_file")
    @patch("files.views.normalize_audio_to_mp3", return_value=1250)
    def test_generic_mime_mp3_is_still_validated_as_audio(
        self, normalize_audio, upload_file
    ):
        upload_file.return_value = "https://cos.example.com/x.mp3"

        file = SimpleUploadedFile(
            "voice.mp3", b"fake-audio", content_type="application/octet-stream"
        )
        response = self.client.post("/files", {"file": file}, **self._auth_headers())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["duration_ms"], 1250)
        normalize_audio.assert_called_once()

    def test_reject_audio_extension_with_disguised_image_mime(self):
        file = SimpleUploadedFile("voice.mp3", b"fake-audio", content_type="image/png")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 400)

    def test_image_upload_not_subject_to_audio_validation(self):
        file = SimpleUploadedFile("photo.png", b"image-data", content_type="image/png")
        with patch("files.views.upload_file") as upload_file:
            upload_file.return_value = "https://cos.example.com/x.png"
            response = self.client.post(
                "/files", {"file": file}, **self._auth_headers()
            )
        self.assertEqual(response.status_code, 200)

    @patch("files.views.upload_file")
    @patch("files.views.normalize_audio_to_mp3", return_value=3456)
    def test_audio_upload_returns_duration_ms(self, normalize_audio, upload_file):
        upload_file.return_value = "https://cos.example.com/x.mp3"

        file = SimpleUploadedFile("voice.mp3", b"fake-audio", content_type="audio/mpeg")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("/recording-media/", data["url"])
        upload_file.assert_not_called()
        self.assertEqual(data["duration_ms"], 3456)
        normalize_audio.assert_called_once()

    @patch("files.views.upload_file")
    @patch("files.views.normalize_audio_to_mp3", return_value=1000)
    def test_audio_upload_accepts_wav(self, normalize_audio, upload_file):
        upload_file.return_value = "https://cos.example.com/x.mp3"

        file = SimpleUploadedFile("voice.wav", b"fake-audio", content_type="audio/wav")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["duration_ms"], 1000)
        normalize_audio.assert_called_once()

    @patch("files.views.upload_file")
    @patch("files.views.normalize_audio_to_mp3", return_value=2500)
    def test_audio_upload_accepts_m4a(self, normalize_audio, upload_file):
        upload_file.return_value = "https://cos.example.com/x.mp3"

        file = SimpleUploadedFile("voice.m4a", b"fake-audio", content_type="audio/mp4")
        response = self.client.post("/files", {"file": file}, **self._auth_headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["duration_ms"], 2500)
        normalize_audio.assert_called_once()


class AudioProcessingTests(SimpleTestCase):
    @patch("files.audio_processing.shutil.which")
    def test_probe_reports_each_required_binary(self, which):
        which.side_effect = lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None

        capability = probe_audio_capability()

        self.assertEqual(
            capability,
            {"ffmpeg": "/usr/bin/ffmpeg", "ffprobe": None},
        )
        self.assertEqual(missing_audio_binaries(capability), ("ffprobe",))

    @patch("files.audio_processing._pydub_api")
    @patch(
        "files.audio_processing.require_audio_capability",
        side_effect=AudioCapabilityUnavailable(("ffmpeg",)),
    )
    def test_normalizer_checks_tools_before_importing_pydub(
        self, require_capability, pydub_api
    ):
        with self.assertRaises(AudioCapabilityUnavailable):
            normalize_audio_to_mp3(MagicMock(), "/tmp/voice.mp3")

        require_capability.assert_called_once()
        pydub_api.assert_not_called()

    @patch("files.audio_processing._pydub_api")
    @patch("files.audio_processing.require_audio_capability")
    def test_normalizer_preserves_duration_and_mp3_contract(
        self, require_capability, pydub_api
    ):
        class FakeDecodeError(Exception):
            pass

        class FakeEncodeError(Exception):
            pass

        audio_api = MagicMock()
        segment = MagicMock(duration_seconds=3.456)
        segment.set_frame_rate.return_value = segment
        audio_api.from_file.return_value = segment
        pydub_api.return_value = (audio_api, FakeDecodeError, FakeEncodeError)
        uploaded_file = MagicMock()

        duration_ms = normalize_audio_to_mp3(uploaded_file, "/tmp/voice.mp3")

        self.assertEqual(duration_ms, 3456)
        require_capability.assert_called_once()
        audio_api.from_file.assert_called_once_with(uploaded_file)
        segment.set_frame_rate.assert_called_once_with(44100)
        segment.export.assert_called_once_with("/tmp/voice.mp3", format="mp3")


class AudioProbeCommandTests(SimpleTestCase):
    @patch("files.management.commands.probe_audio.probe_audio_capability")
    def test_probe_command_reports_available_paths(self, probe):
        probe.return_value = {
            "ffmpeg": "/usr/bin/ffmpeg",
            "ffprobe": "/usr/bin/ffprobe",
        }
        output = StringIO()

        call_command("probe_audio", stdout=output)

        self.assertIn("ffmpeg=/usr/bin/ffmpeg", output.getvalue())
        self.assertIn("ffprobe=/usr/bin/ffprobe", output.getvalue())

    @patch("files.management.commands.probe_audio.probe_audio_capability")
    def test_probe_command_fails_with_missing_binary_names(self, probe):
        probe.return_value = {"ffmpeg": None, "ffprobe": None}

        with self.assertRaisesMessage(CommandError, "ffmpeg、ffprobe"):
            call_command("probe_audio")


class LocalFileStorageTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.override = override_settings(
            MEDIA_ROOT=self.media_root,
            COS_KEY_PREFIX="xiangsheng-box",
            COS_REGION="DEFAULT_COS_REGION",
            COS_SECRET_ID="DEFAULT_COS_SECRET_ID",
            COS_SECRET_KEY="DEFAULT_COS_SECRET_KEY",
            COS_BUCKET="DEFAULT_COS_BUCKET",
            PUBLIC_BACKEND_URL="http://localhost:8000",
        )
        self.override.enable()
        self.user = User.objects.create_user(username="collector", password="pw")
        self.client = Client()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def _auth_headers(self):
        return {"HTTP_AUTHORIZATION": bearer(self.user)}

    def test_upload_falls_back_to_local_url_without_cos(self):
        file = SimpleUploadedFile("photo.png", b"image-data", content_type="image/png")
        with patch("files.storage.cos_client") as cos_client:
            response = self.client.post(
                "/files",
                {"file": file},
                **self._auth_headers(),
            )
        self.assertEqual(response.status_code, 200)
        url = response.json()["url"]
        self.assertTrue(url.startswith("http://localhost:8000/files/image/"))
        cos_client.assert_not_called()

        rel = url.split("http://localhost:8000/", 1)[-1]
        parts = rel.split("/")
        self.assertEqual(parts[0], "files")
        served = self.client.get("/" + rel)
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served.content, b"image-data")
        self.assertEqual(served["Content-Type"], "image/png")
        self.assertNotIn("Content-Disposition", served)

    def test_public_file_route_does_not_expose_files_via_storage_aliases(self):
        with tempfile.TemporaryDirectory() as workspace:
            private = Path(workspace) / "fixture.sqlite3"
            private.write_bytes(b"synthetic database fixture")
            directory = Path(self.media_root) / "image" / str(self.user.pk)
            directory.mkdir(parents=True)
            (directory / "2026_12_15_fixture.png").symlink_to(private)
            path = f"/files/image/{self.user.pk}/2026/12/15/fixture.png"
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.head(path).status_code, 404)

    def test_public_legacy_audio_layout_still_serves_a_regular_media_file(self):
        directory = Path(self.media_root) / "audio" / "public"
        directory.mkdir(parents=True)
        (directory / "2026_12_15_fixture.mp3").write_bytes(b"audio fixture")
        path = "/files/audio/public/2026/12/15/fixture.mp3"
        self.assertEqual(self.client.get(path).content, b"audio fixture")
        self.assertEqual(self.client.head(path)["Content-Length"], "13")

    @patch("files.storage.requests.get")
    def test_legacy_avatar_download_does_not_turn_a_document_into_a_public_file(
        self, fetch
    ):
        from files.storage import download_file

        fetch.return_value.__enter__.return_value.iter_content.return_value = [
            b"<html>fixture document</html>"
        ]
        self.assertIsNone(
            download_file(
                "https://fixture.invalid/document",
                "download",
                str(self.user.pk),
                "2026_12_15_avatar.png",
            )
        )
        self.assertEqual(list(Path(self.media_root).iterdir()), [])

    @patch("files.storage.requests.get")
    def test_legacy_avatar_download_retains_valid_images(self, fetch):
        from files.storage import download_file

        image = BytesIO()
        Image.new("RGB", (10, 10), "blue").save(image, format="JPEG")
        fetch.return_value.__enter__.return_value.iter_content.return_value = [
            image.getvalue()
        ]
        url = download_file(
            "https://fixture.invalid/image",
            "download",
            str(self.user.pk),
            "2026_12_15_avatar.png",
        )
        self.assertTrue(url.endswith("/avatar.jpeg"))
        response = self.client.get(url.removeprefix("http://localhost:8000"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")


@override_settings(COS_PUBLIC_HOST="cos.example.invalid")
class CosNamespaceTests(SimpleTestCase):
    @override_settings(
        COS_KEY_PREFIX="xiangsheng-box",
        COS_REGION="ap-singapore",
        COS_SECRET_ID="secret-id",
        COS_SECRET_KEY="secret-key",
        COS_BUCKET="shared-bucket",
    )
    @patch("files.storage.cos_client")
    def test_upload_prefixes_cos_key_and_returned_url(self, cos_client):
        client = MagicMock()
        cos_client.return_value = client

        url = upload_file("/tmp/image.png", "files/image/17/2026/10/14/photo.png")

        client.upload_file.assert_called_once_with(
            Bucket="shared-bucket",
            LocalFilePath="/tmp/image.png",
            Key="xiangsheng-box/files/image/17/2026/10/14/photo.png",
        )
        self.assertEqual(
            url,
            "https://cos.example.invalid/xiangsheng-box/files/image/17/2026/"
            "10/14/photo.png",
        )

    @override_settings(
        COS_KEY_PREFIX="xiangsheng-box",
        COS_REGION="ap-singapore",
        COS_SECRET_ID="secret-id",
        COS_SECRET_KEY="secret-key",
        COS_BUCKET="shared-bucket",
    )
    @patch("files.storage.cos_client")
    def test_delete_prefixes_only_this_apps_cos_key(self, cos_client):
        from files.storage import delete_file

        client = MagicMock()
        cos_client.return_value = client

        delete_file("files/audio/17/2026/10/14/voice.mp3")

        client.delete_object.assert_called_once_with(
            Bucket="shared-bucket",
            Key="xiangsheng-box/files/audio/17/2026/10/14/voice.mp3",
        )

    @override_settings(
        COS_KEY_PREFIX="",
        COS_REGION="ap-singapore",
        COS_SECRET_ID="secret-id",
        COS_SECRET_KEY="secret-key",
        COS_BUCKET="shared-bucket",
    )
    @patch("files.storage.cos_client")
    def test_empty_prefix_preserves_existing_cos_key_contract(self, cos_client):
        client = MagicMock()
        cos_client.return_value = client

        url = upload_file("/tmp/image.png", "files/image/17/2026/10/14/photo.png")

        client.upload_file.assert_called_once_with(
            Bucket="shared-bucket",
            LocalFilePath="/tmp/image.png",
            Key="files/image/17/2026/10/14/photo.png",
        )
        self.assertEqual(
            url, "https://cos.example.invalid/files/image/17/2026/10/14/photo.png"
        )

    @override_settings(
        COS_KEY_PREFIX="xiangsheng-box",
        COS_REGION="DEFAULT_COS_REGION",
        COS_SECRET_ID="DEFAULT_COS_SECRET_ID",
        COS_SECRET_KEY="DEFAULT_COS_SECRET_KEY",
        COS_BUCKET="DEFAULT_COS_BUCKET",
        PUBLIC_BACKEND_URL="https://files.example.test",
    )
    @patch("files.storage.cos_client")
    def test_local_fallback_does_not_add_cos_namespace(self, cos_client):
        url = upload_file("/tmp/image.png", "files/image/17/2026/10/14/photo.png")

        self.assertEqual(
            url,
            "https://files.example.test/files/image/17/2026/10/14/photo.png",
        )
        cos_client.assert_not_called()

    @override_settings(
        COS_KEY_PREFIX="../bad",
        COS_REGION="ap-singapore",
        COS_SECRET_ID="secret-id",
        COS_SECRET_KEY="secret-key",
        COS_BUCKET="shared-bucket",
    )
    @patch("files.storage.cos_client")
    def test_invalid_prefix_is_rejected_before_cos_upload(self, cos_client):
        for invalid_prefix in (
            "../bad",
            "/leading",
            "trailing/",
            "empty//segment",
            "https://example.test/path",
            "https:example.test",
        ):
            with self.subTest(prefix=invalid_prefix):
                with override_settings(COS_KEY_PREFIX=invalid_prefix):
                    with self.assertRaises(ImproperlyConfigured):
                        upload_file(
                            "/tmp/image.png", "files/image/17/2026/10/14/photo.png"
                        )
        cos_client.assert_not_called()


@override_settings(COS_PUBLIC_HOST="cos.example.invalid")
class NamespacedDeleteApiTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        override = override_settings(
            MEDIA_ROOT=self.media_root,
            COS_KEY_PREFIX="xiangsheng-box",
            COS_REGION="ap-singapore",
            COS_SECRET_ID="secret-id",
            COS_SECRET_KEY="secret-key",
            COS_BUCKET="shared-bucket",
            PUBLIC_BACKEND_URL="https://files.example.test",
        )
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        self.user = User.objects.create_user(
            username="namespace-collector", password="pw"
        )
        self.client = Client()
        self.file_path = os.path.join(
            self.media_root,
            "image",
            str(self.user.id),
            "2026_10_14_photo.png",
        )
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
        with open(self.file_path, "wb") as image:
            image.write(b"synthetic image")

    def _delete(self, url):
        return self.client.delete(
            "/files",
            data=json.dumps({"url": url}),
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(self.user),
        )

    @patch("files.views.delete_file")
    def test_delete_accepts_exact_app_cos_namespace(self, delete_file):
        response = self._delete(
            f"https://cos.example.invalid/xiangsheng-box/files/image/{self.user.id}/"
            "2026/10/14/photo.png"
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(os.path.exists(self.file_path))
        delete_file.assert_called_once_with(
            f"files/image/{self.user.id}/2026/10/14/photo.png"
        )

    @patch("files.views.delete_file")
    def test_delete_accepts_public_backend_url_without_cos_prefix(self, delete_file):
        response = self._delete(
            f"https://files.example.test/files/image/{self.user.id}/"
            "2026/10/14/photo.png"
        )

        self.assertEqual(response.status_code, 200)
        delete_file.assert_called_once_with(
            f"files/image/{self.user.id}/2026/10/14/photo.png"
        )

    @patch("files.views.delete_file")
    def test_delete_rejects_foreign_cos_prefix(self, delete_file):
        response = self._delete(
            f"https://cos.example.invalid/other-app/files/image/{self.user.id}/"
            "2026/10/14/photo.png"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(os.path.exists(self.file_path))
        delete_file.assert_not_called()

    @patch("files.views.delete_file")
    def test_delete_rejects_legacy_unprefixed_cos_url_when_namespace_is_set(
        self, delete_file
    ):
        response = self._delete(
            f"https://cos.example.invalid/files/image/{self.user.id}/"
            "2026/10/14/photo.png"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(os.path.exists(self.file_path))
        delete_file.assert_not_called()

    @patch("files.views.delete_file")
    def test_delete_rejects_foreign_host(self, delete_file):
        response = self._delete(
            f"https://attacker.example/files/image/{self.user.id}/2026/10/14/photo.png"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(os.path.exists(self.file_path))
        delete_file.assert_not_called()

    @patch("files.views.delete_file")
    def test_delete_rejects_path_traversal(self, delete_file):
        response = self._delete(
            f"https://cos.example.invalid/xiangsheng-box/files/image/{self.user.id}/"
            "2026/10/../14/photo.png"
        )

        self.assertEqual(response.status_code, 400)
        self.assertTrue(os.path.exists(self.file_path))
        delete_file.assert_not_called()
