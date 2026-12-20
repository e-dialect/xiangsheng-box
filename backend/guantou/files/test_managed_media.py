import csv
import gzip
import hashlib
import json
import sqlite3
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from guantou.models import Dialect, Recording
from siteconfig.models import RegionalGrant
from user.models import UserInfo
from user.tokens import generate_token

from .assets import AssetConflict, quarantine_asset
from .models import MediaAsset, MediaObject, MediaReference, MediaUsageDaily
from .private_storage import MediaStorageError


class FakePrivateStorage:
    def __init__(self):
        self.contents = {}
        self.writes = 0
        self.deletes = 0
        self.fail_delete = False

    def write(self, obj, body):
        self.contents[obj.pk] = body
        self.writes += 1

    def read(self, obj, byte_range=None):
        content = self.contents[obj.pk]
        if byte_range:
            return content[byte_range[0] : byte_range[1] + 1]
        return content

    def delete(self, obj):
        self.contents.pop(obj.pk, None)
        self.deletes += 1
        if self.fail_delete:
            raise MediaStorageError("deletion acknowledgment lost")


@override_settings(
    HINGHWA_MANAGED_MEDIA_ENABLED=True, PUBLIC_BACKEND_URL="https://box.example.test"
)
class ManagedMediaTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="owner")
        self.other = get_user_model().objects.create_user(username="other")
        UserInfo.objects.create(user=self.owner)
        UserInfo.objects.create(user=self.other)
        self.store = FakePrivateStorage()
        for location in (
            "files.assets.private_media_storage",
            "files.asset_views.private_media_storage",
        ):
            manager = patch(location, return_value=self.store)
            manager.start()
            self.addCleanup(manager.stop)

    @staticmethod
    def headers(user):
        return {"HTTP_AUTHORIZATION": "Bearer " + generate_token(user)}

    def picture(self, user, color="blue"):
        image = BytesIO()
        Image.new("RGB", (320, 200), color).save(image, format="PNG")
        response = self.client.post(
            "/files",
            {
                "file": SimpleUploadedFile("avatar.png", image.getvalue(), "image/png"),
                "purpose": "avatar",
            },
            **self.headers(user),
        )
        self.assertEqual(response.status_code, 200, response.content)
        url = response.json()["url"]
        self.assertEqual(urlsplit(url).hostname, "box.example.test")
        self.assertNotIn("managed-media/", url)
        return url

    def put_avatar(self, user, url):
        return self.client.put(
            f"/users/{user.pk}",
            {"user": {"avatar": url}},
            content_type="application/json",
            **self.headers(user),
        )

    def delete(self, user, url):
        return self.client.delete(
            "/files",
            {"url": url},
            content_type="application/json",
            **self.headers(user),
        )

    def test_slash_upload_and_avatar_publication_with_an_extensionless_upload(self):
        image = BytesIO()
        Image.new("RGB", (10, 10), "blue").save(image, format="PNG")
        response = self.client.post(
            "/files/",
            {
                "file": SimpleUploadedFile(
                    "blob", image.getvalue(), "application/octet-stream"
                ),
                "purpose": "avatar",
            },
            **self.headers(self.owner),
        )
        self.assertEqual(response.status_code, 200, response.content)
        url = response.json()["url"]
        path = urlsplit(url).path
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.get(path, **self.headers(self.owner)).status_code, 200
        )
        self.assertEqual(self.put_avatar(self.owner, url).status_code, 200)
        public = self.client.get(path)
        self.assertEqual(public.status_code, 200)
        self.assertEqual(public["Content-Type"], "image/png")

    def test_same_bytes_keep_separate_access_and_reference_state(self):
        first = self.picture(self.owner)
        second = self.picture(self.other)
        self.assertNotEqual(first, second)
        self.assertEqual(MediaObject.objects.count(), 1)
        self.assertEqual(self.store.writes, 1)
        self.assertEqual(self.client.get(urlsplit(first).path).status_code, 404)
        self.assertEqual(
            self.client.get(
                urlsplit(second).path, **self.headers(self.owner)
            ).status_code,
            404,
        )
        self.assertEqual(self.put_avatar(self.owner, second).status_code, 400)
        self.assertEqual(self.put_avatar(self.owner, first).status_code, 200)
        self.assertEqual(self.client.get(urlsplit(first).path).status_code, 200)
        self.assertEqual(self.client.get(urlsplit(second).path).status_code, 404)
        self.assertEqual(self.delete(self.owner, first).status_code, 409)
        self.assertEqual(self.put_avatar(self.owner, "").status_code, 200)
        self.assertEqual(self.client.get(urlsplit(first).path).status_code, 404)
        self.assertEqual(
            MediaAsset.objects.get(owner=self.owner).state, MediaAsset.State.RETAINED
        )
        self.assertEqual(MediaReference.objects.count(), 0)
        self.assertEqual(MediaUsageDaily.objects.get().requests, 1)

    def test_image_validation_quota_and_admin_preview(self):
        invalid = self.client.post(
            "/files",
            {"file": SimpleUploadedFile("x.png", b"fake", "image/png")},
            **self.headers(self.owner),
        )
        self.assertEqual(invalid.status_code, 400)
        with override_settings(HINGHWA_MEDIA_USER_QUOTA_BYTES=1):
            image = BytesIO()
            Image.new("RGB", (4, 4)).save(image, format="PNG")
            result = self.client.post(
                "/files",
                {"file": SimpleUploadedFile("x.png", image.getvalue(), "image/png")},
                **self.headers(self.owner),
            )
            self.assertEqual(result.status_code, 400)
            self.assertEqual(MediaObject.objects.count(), 0)
        self.picture(self.owner)
        asset = MediaAsset.objects.get()
        url = reverse("managed-media-preview", args=[asset.pk])
        self.assertEqual(
            self.client.get(url, **self.headers(self.owner)).status_code, 404
        )
        admin = get_user_model().objects.create_superuser(
            username="admin", password="pw"
        )
        with Image.open(
            BytesIO(self.client.get(url, **self.headers(admin)).content)
        ) as thumbnail:
            self.assertEqual(thumbnail.size, (240, 150))

    def test_regional_admin_grant_filters_lists_previews_and_actions(self):
        region = Dialect.objects.create(name="授权地区", code="managed-region")
        child = Dialect.objects.create(name="下级", code="managed-child", parent=region)
        other_region = Dialect.objects.create(name="站外地区", code="unmanaged-region")
        self.picture(self.owner, "red")
        self.picture(self.owner, "green")
        self.picture(self.owner, "blue")
        first, second, unassigned = MediaAsset.objects.order_by("created_at", "id")
        MediaAsset.objects.filter(pk=first.pk).update(dialect=child)
        MediaAsset.objects.filter(pk=second.pk).update(dialect=other_region)
        admin = get_user_model().objects.create_user(
            username="regional-media", is_staff=True
        )
        RegionalGrant.objects.create(
            user=admin,
            dialect=region,
            role=RegionalGrant.Role.MEDIA,
            valid_until=timezone.now() + timedelta(days=1),
            reason="合成测试",
        )
        site = Client()
        site.force_login(admin)
        listing = reverse("admin:files_mediaasset_changelist")
        results = site.get(listing)
        self.assertEqual(results.status_code, 200)
        self.assertContains(results, str(first.pk))
        self.assertNotContains(results, str(second.pk))
        self.assertNotContains(results, str(unassigned.pk))
        self.assertEqual(
            site.get(reverse("admin:files_mediaobject_changelist")).status_code, 403
        )
        self.assertEqual(
            site.get(reverse("managed-media-preview", args=[first.pk])).status_code, 200
        )
        self.assertEqual(
            site.get(reverse("managed-media-preview", args=[second.pk])).status_code,
            404,
        )
        self.assertEqual(
            site.get(
                reverse("managed-media-preview", args=[unassigned.pk])
            ).status_code,
            404,
        )
        selection = [str(first.pk), str(second.pk), str(unassigned.pk)]
        self.assertEqual(
            site.post(
                listing, {"action": "quarantine", "_selected_action": selection}
            ).status_code,
            302,
        )
        self.assertEqual(
            MediaAsset.objects.get(pk=first.pk).state, MediaAsset.State.QUARANTINED
        )
        self.assertEqual(
            MediaAsset.objects.get(pk=second.pk).state, MediaAsset.State.PENDING
        )
        self.assertEqual(
            MediaAsset.objects.get(pk=unassigned.pk).state, MediaAsset.State.PENDING
        )
        with override_settings(
            BOX_STATION_HOSTS={"other.example.test": "other"},
            BOX_STATION_ROOTS={"other": other_region.qualified_code},
        ):
            blocked = site.post(
                listing,
                {"action": "restore", "_selected_action": selection},
                HTTP_HOST="other.example.test",
            )
            self.assertEqual(blocked.status_code, 403)
            self.assertEqual(
                site.get(
                    reverse("managed-media-preview", args=[first.pk]),
                    HTTP_HOST="other.example.test",
                ).status_code,
                404,
            )
        self.assertEqual(
            MediaAsset.objects.get(pk=first.pk).state, MediaAsset.State.QUARANTINED
        )
        observer = get_user_model().objects.create_user(
            username="global-media-reader", is_staff=True
        )
        observer.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="files", codename="view_mediaasset"
            )
        )
        site.force_login(observer)
        self.assertContains(site.get(listing), str(unassigned.pk))
        self.assertEqual(
            site.get(reverse("managed-media-preview", args=[second.pk])).status_code,
            200,
        )
        site.post(listing, {"action": "restore", "_selected_action": selection})
        self.assertEqual(
            MediaAsset.objects.get(pk=first.pk).state, MediaAsset.State.QUARANTINED
        )

    def test_recording_draft_reference_publication_and_scoped_range(self):
        def encode(_, path):
            Path(path).write_bytes(b"sample audio")
            return 850

        region = Dialect.objects.create(name="Fixture region", code="fixture")
        excluded = Dialect.objects.create(name="Other region", code="other")
        with patch("files.views.normalize_audio_to_mp3", side_effect=encode):
            upload = self.client.post(
                "/files",
                {"file": SimpleUploadedFile("a.wav", b"fixture", "audio/wav")},
                **self.headers(self.owner),
            )
        self.assertEqual(upload.status_code, 200, upload.content)
        managed = MediaAsset.objects.get()
        self.assertEqual(managed.recording_media.content, b"")
        url = upload.json()["url"]
        path = urlsplit(url).path
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.get(path, **self.headers(self.owner)).content, b"sample audio"
        )
        response = self.client.post(
            "/recordings/",
            {
                "audio_url": url,
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
                "usage_dialect_id": region.pk,
                "original_gloss": "示例",
                "original_writing": "字",
                "original_pronunciation": "li2",
            },
            content_type="application/json",
            **self.headers(self.owner),
        )
        self.assertEqual(response.status_code, 201, response.content)
        managed.refresh_from_db()
        self.assertEqual(managed.dialect_id, region.pk)
        self.assertEqual(managed.references.get().kind, MediaReference.Kind.RECORDING)
        with self.assertRaises(AssetConflict):
            quarantine_asset(managed.pk)
        recording = response.json()
        self.assertEqual(self.client.get(path).status_code, 404)
        reviewer = get_user_model().objects.create_superuser(username="media-reviewer")
        review = self.client.post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "recording",
                "target_id": recording["id"],
                "reason": "核对合成录音与公开授权",
                "changes": {
                    "status": Recording.Status.PUBLISHED,
                    "revision": recording["updated_at"],
                },
            },
            content_type="application/json",
            **self.headers(reviewer),
        )
        self.assertEqual(review.status_code, 201, review.content)
        response = self.client.get(path, HTTP_RANGE="bytes=0-5")
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, b"sample")
        self.assertEqual(response["Content-Range"], "bytes 0-5/12")
        with override_settings(
            BOX_STATION_HOSTS={"scoped.example.test": "scope"},
            BOX_STATION_ROOTS={"scope": excluded.qualified_code},
        ):
            response = self.client.get(path, HTTP_HOST="scoped.example.test")
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.head(path)["Content-Length"], "12")
        removed = self.client.post(
            f"/recordings/{recording['id']}/withdraw/", **self.headers(self.owner)
        )
        self.assertEqual(removed.status_code, 200, removed.content)
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_purge_preserves_a_shared_object_and_previously_referenced_files(self):
        attached_url = self.picture(self.owner)
        duplicate_url = self.picture(self.other)
        self.assertEqual(self.put_avatar(self.owner, attached_url).status_code, 200)
        self.assertEqual(self.delete(self.other, duplicate_url).status_code, 200)
        cutoff = timezone.now() - timedelta(days=31)
        MediaAsset.objects.filter(owner=self.other).update(quarantined_at=cutoff)
        call_command("cleanup_managed_media", apply=True, purge=True, stdout=StringIO())
        self.assertEqual(
            MediaAsset.objects.get(owner=self.other).state, MediaAsset.State.PURGED
        )
        self.assertEqual(self.store.deletes, 0)
        self.assertEqual(self.client.get(urlsplit(attached_url).path).status_code, 200)
        self.assertEqual(self.put_avatar(self.owner, "").status_code, 200)
        self.assertEqual(self.delete(self.owner, attached_url).status_code, 200)
        MediaAsset.objects.filter(owner=self.owner).update(quarantined_at=cutoff)
        call_command("cleanup_managed_media", apply=True, purge=True, stdout=StringIO())
        self.assertEqual(
            MediaAsset.objects.get(owner=self.owner).state, MediaAsset.State.QUARANTINED
        )
        self.assertEqual(self.store.deletes, 0)

    def test_expiration_dry_run_restore_and_retry_safe_purge(self):
        url = self.picture(self.owner)
        asset = MediaAsset.objects.get()
        self.assertEqual(
            self.client.get("/files/assets/", **self.headers(self.owner)).json()[
                "results"
            ][0]["id"],
            str(asset.pk),
        )
        MediaAsset.objects.filter(pk=asset.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        call_command("cleanup_managed_media", stdout=StringIO())
        asset.refresh_from_db()
        self.assertEqual(asset.state, MediaAsset.State.PENDING)
        call_command("cleanup_managed_media", apply=True, stdout=StringIO())
        asset.refresh_from_db()
        self.assertEqual(asset.state, MediaAsset.State.QUARANTINED)
        response = self.client.post(
            reverse("managed-media-restore", args=[asset.pk]),
            **self.headers(self.owner),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.delete(self.owner, url).status_code, 200)
        call_command("cleanup_managed_media", apply=True, purge=True, stdout=StringIO())
        self.assertEqual(self.store.deletes, 0)
        MediaAsset.objects.filter(pk=asset.pk).update(
            quarantined_at=timezone.now() - timedelta(days=31)
        )
        self.store.fail_delete = True
        with self.assertRaises(CommandError):
            call_command(
                "cleanup_managed_media", apply=True, purge=True, stdout=StringIO()
            )
        self.assertIsNotNone(MediaObject.objects.get().purge_pending_at)
        self.store.fail_delete = False
        self.picture(self.other)
        call_command("cleanup_managed_media", apply=True, purge=True, stdout=StringIO())
        self.assertEqual(self.store.writes, 2)
        self.assertEqual(self.store.deletes, 1)
        self.assertEqual(
            MediaObject.objects.get()
            .assets.exclude(state=MediaAsset.State.PURGED)
            .count(),
            1,
        )


@override_settings(
    HINGHWA_MANAGED_MEDIA_ENABLED=True,
    HINGHWA_MEDIA_COS_BUCKET="",
    PUBLIC_BACKEND_URL="https://box.example.test",
)
class PrivateVolumeFileFlowTests(TestCase):
    def test_real_app_routes_move_a_private_avatar_to_public_profile_use(self):
        owner = get_user_model().objects.create_user(username="volume-owner")
        UserInfo.objects.create(user=owner)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(owner)}"}
        image = BytesIO()
        Image.new("RGB", (8, 8), "blue").save(image, format="PNG")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            private = root / "private"
            public = root / "public"
            with override_settings(
                HINGHWA_MEDIA_PRIVATE_ROOT=private, MEDIA_ROOT=public
            ):
                response = self.client.post(
                    "/files/",
                    {
                        "file": SimpleUploadedFile(
                            "blob", image.getvalue(), "application/octet-stream"
                        ),
                        "purpose": "avatar",
                    },
                    **headers,
                )
                self.assertEqual(response.status_code, 200, response.content)
                url = response.json()["url"]
                path = urlsplit(url).path
                obj = MediaAsset.objects.get().object
                stored = private / "managed-media" / obj.sha256[:2] / obj.sha256
                self.assertTrue(stored.is_file())
                self.assertFalse(public.exists())
                self.assertEqual(self.client.get(path).status_code, 404)
                self.assertEqual(
                    self.client.get(path, **headers).content, stored.read_bytes()
                )
                binding = self.client.put(
                    f"/users/{owner.pk}",
                    {"user": {"avatar": url}},
                    content_type="application/json",
                    **headers,
                )
                self.assertEqual(binding.status_code, 200, binding.content)
                self.assertEqual(self.client.get(path).content, stored.read_bytes())


class LegacyMediaAuditTests(SimpleTestCase):
    def test_audit_correlates_local_cos_references_and_traffic_without_disclosing_inputs(
        self,
    ):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / "media"
            assets = media / "image" / "9001"
            assets.mkdir(parents=True)
            (assets / "2026_08_01_sensitive.png").write_bytes(b"same")
            (assets / "2026_08_02_duplicate.png").write_bytes(b"same")
            material = root / "material"
            (material / "audio" / "submit").mkdir(parents=True)
            (material / "audio" / "submit" / "syllable-private.wav").write_bytes(
                b"syllable"
            )
            sqlite_path = root / "fixture.sqlite3"
            reference = "files/image/9001/2026/08/01/sensitive.png"
            with sqlite3.connect(sqlite_path) as conn:
                conn.executescript(
                    "CREATE TABLE article_article (body text); CREATE TABLE user_userinfo (avatar varchar(255), email varchar(255));"
                )
                conn.execute(
                    "INSERT INTO article_article VALUES (?)",
                    (
                        f'<img src="https://cos.example.invalid/{reference}?privateToken=secret">',
                    ),
                )
                conn.execute(
                    "INSERT INTO user_userinfo VALUES (?, ?)",
                    (
                        "https://cos.example.invalid/files/image/missing.png",
                        "secret@example.test",
                    ),
                )
            original_db = sqlite_path.read_bytes()
            csv_path = root / "cos.csv.gz"
            with gzip.open(csv_path, "wt") as stream:
                writer = csv.writer(stream)
                writer.writerow(("Bucket", "Key", "Size", "ETag", "SHA256"))
                writer.writerow(
                    (
                        "private-bucket-name",
                        reference,
                        4,
                        "fake-etag",
                        hashlib.sha256(b"same").hexdigest(),
                    )
                )
                writer.writerow(
                    (
                        "private-bucket-name",
                        "unknown-unverified.jpg",
                        100,
                        "another-etag",
                        "",
                    )
                )
            log_path = root / "access.jsonl"
            log_path.write_text(
                json.dumps(
                    {
                        "path": "/" + reference + "?privateToken=secret",
                        "time_iso8601": "2026-08-01T15:00:00+08:00",
                        "status": 206,
                        "body_bytes_sent": 1234,
                        "remote_addr": "192.0.2.8",
                    }
                )
                + "\n"
            )
            output = root / "report.json"
            call_command(
                "audit_legacy_media",
                "--sqlite",
                str(sqlite_path),
                "--media",
                str(media),
                "--material",
                str(material),
                "--cos-inventory",
                str(csv_path),
                "--access-log",
                str(log_path),
                "--observed-since",
                "2026-08-01",
                "--observed-through",
                "2026-08-31",
                "--burst-bytes",
                "100",
                "--output",
                str(output),
                stdout=StringIO(),
            )
            text = output.read_text()
            report = json.loads(text)
            for sensitive in (
                reference,
                "privateToken",
                "secret@example.test",
                "192.0.2.8",
                "private-bucket-name",
                "syllable-private.wav",
                "fake-etag",
            ):
                self.assertNotIn(sensitive, text)
            self.assertEqual(sqlite_path.read_bytes(), original_db)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                report["status_counts"],
                {
                    "referenced": 2,
                    "missing_in_supplied_inventory": 1,
                    "idle_candidate": 2,
                },
            )
            self.assertEqual(report["evidence"]["anomalous_object_days"], 1)
            self.assertEqual(len(report["duplicate_content"][0]["objects"]), 2)
            verified = next(
                row
                for row in report["objects"]
                if row["same_key_copies"] == "verified_same"
            )
            self.assertEqual(verified["references"], {"article_text": 1})
            self.assertEqual(
                {copy["source"] for copy in verified["copies"]}, {"media", "cos"}
            )
