from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings

from guantou.models import LegacyImportRecord
from user.models import UserInfo
from user.preview_wechat import SYSTEM
from user.test_hinghwa_preview_identity import APP, ORIGIN, PREVIEW, WEB_API, TEST_API


@override_settings(
    **PREVIEW,
    APP_ID=APP,
    PUBLIC_BACKEND_URL=TEST_API,
    HINGHWA_PREVIEW_API_ORIGIN=TEST_API,
    SECRET_KEY="synthetic-only",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
)
class UnifiedLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.enterContext(
            patch.dict(
                os.environ,
                BOX_STATION_ENV="test",
                HINGHWA_ARCHIVE_BOOK_SOURCE_ID="2",
                HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID="1",
            )
        )
        temp = self.enterContext(TemporaryDirectory())
        self.path = Path(temp) / "synthetic.preview-login.json"
        self.enterContext(
            patch("user.preview_login_index.index_path", return_value=self.path)
        )
        self.upstream = self.enterContext(
            patch("user.view.hinghwa_login._authenticate", return_value=77)
        )
        self.owner = User.objects.create_user(
            "preview_archive_example", is_active=False
        )
        UserInfo.objects.create(user=self.owner, nickname="合成账号")
        self.link = LegacyImportRecord.objects.create(
            source_system=SYSTEM,
            source_table="auth_user",
            source_id="77",
            target_model="auth.User",
            target_id=self.owner.pk,
            action="created_locked",
            metadata={"app_id": APP, "locked": True, "binding": "unbound"},
        )
        self.rows = [
            {"id": 77, "username": "original-example"},
            {"id": 78, "username": "unrelated"},
        ]

    def build(self, apply=True):
        output = StringIO()
        raw = json.dumps(self.rows).encode("utf8")
        with patch("sys.stdin", TextIOWrapper(BytesIO(raw))):
            call_command("build_preview_login_index", apply=apply, stdout=output)
        self.assertNotIn("original-example", output.getvalue())
        self.assertEqual(
            json.loads(output.getvalue()), {"indexed": 1, "applied": apply}
        )

    def login(self, name="original-example", password="synthetic", origin=ORIGIN):
        return self.client.post(
            "/login",
            {"username": name, "password": password},
            content_type="application/json",
            HTTP_HOST=WEB_API,
            secure=True,
            HTTP_ORIGIN=origin,
        )

    def test_independent_person_can_share_the_placeholder_number(self):
        from guantou.legacy_import import SOURCE_SYSTEM

        placeholder = User.objects.create_user("archive-placeholder", is_active=False)
        LegacyImportRecord.objects.create(
            source_system=SOURCE_SYSTEM,
            source_table="auth_user",
            source_id="1",
            target_model="auth.User",
            target_id=placeholder.pk,
            action="created",
            metadata={"locked": True, "book_source": False},
        )
        self.link.source_id = "1"
        self.link.save()
        self.rows[0]["id"] = 1
        self.upstream.return_value = 1
        self.build()
        self.assertEqual(self.login().json()["id"], self.owner.pk)
        placeholder.refresh_from_db()
        self.assertFalse(placeholder.is_active)

    def test_index_is_private_strict_and_dry_run_by_default(self):
        self.build(False)
        self.assertFalse(self.path.exists())
        self.build()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        contents = self.path.read_text()
        self.assertNotIn("original-example", contents)
        self.assertRegex(contents, r'^\{"[a-f0-9]{64}":\["[a-f0-9]{64}"\]\}$')
        self.rows.append(dict(self.rows[0]))
        with self.assertRaises(CommandError):
            self.build()
        self.assertEqual(self.path.read_text(), contents)

    def test_login_routes_only_approved_migration_and_checks_returned_id(self):
        self.assertEqual(self.login().status_code, 401)
        self.build()
        self.assertEqual(self.login("unrelated").status_code, 401)
        self.assertEqual(self.login(origin="https://example.invalid").status_code, 401)
        with self.settings(HINGHWA_ORIGINAL_LOGIN=False):
            self.assertEqual(self.login().status_code, 401)
        self.upstream.assert_not_called()
        self.upstream.return_value = 78
        self.assertEqual(self.login().status_code, 401)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_active)
        self.upstream.return_value = 77
        response = self.login()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["id"], self.owner.pk)
        self.assertIn("no-store", response["Cache-Control"])
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.assertFalse(self.owner.has_usable_password())
        self.upstream.reset_mock()
        self.owner.set_password("new-local")
        self.owner.save()
        self.assertEqual(self.login().status_code, 401)
        self.upstream.assert_not_called()

    def test_local_collision_and_disabled_or_privileged_owners_are_never_forwarded(
        self,
    ):
        self.build()
        self.link.metadata["disabled"] = True
        self.link.save()
        self.assertEqual(self.login().status_code, 401)
        self.link.metadata["disabled"] = False
        self.link.save()
        self.owner.is_staff = True
        self.owner.save()
        self.assertEqual(self.login().status_code, 401)
        self.owner.is_staff = False
        self.owner.save()
        local = User.objects.create_user("original-example", password="local-only")
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login(password="local-only").json()["id"], local.pk)
        self.upstream.assert_not_called()
