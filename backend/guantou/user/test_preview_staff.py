import os
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from guantou.models import LegacyImportRecord
from siteconfig.models import RegionalGrant
from siteconfig.stations import root_for
from user.models import UserInfo
from user.preview_staff import MARKER, is_managed_staff, staff_signature
from user.preview_wechat import SYSTEM
from user.test_hinghwa_preview_identity import APP, ORIGIN, PREVIEW, WEB_API, TEST_API
from user.tokens import token_check


@override_settings(
    **PREVIEW,
    APP_ID=APP,
    PUBLIC_BACKEND_URL=TEST_API,
    HINGHWA_PREVIEW_API_ORIGIN=TEST_API,
    AUTHENTICATION_BACKENDS=["user.preview_staff.PreviewBackend"],
    SECRET_KEY="synthetic-only",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
)
class PreviewStaffTests(TestCase):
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
        self.source = self.enterContext(
            patch("user.view.hinghwa_login._authenticate", return_value=77)
        )
        self.user = User.objects.create_user("test-regional", is_staff=True)
        UserInfo.objects.create(user=self.user, nickname="甲")
        self.link = LegacyImportRecord.objects.create(
            source_system=SYSTEM,
            source_table="auth_user",
            source_id="77",
            target_model="auth.User",
            target_id=self.user.pk,
            action="staff_assigned",
            metadata={"app_id": APP, "locked": False},
        )
        self.sign()
        self.grant = RegionalGrant.objects.create(
            user=self.user,
            dialect=root_for("pxm"),
            role="manager",
            valid_until=timezone.now() + timedelta(days=2),
            reason="测试",
        )
        self.creds = {"username": self.user.username, "password": "synthetic-only"}

    def sign(self):
        self.link.metadata[MARKER] = staff_signature(self.link, self.user)
        self.link.save()

    def api(self, origin=ORIGIN):
        return self.client.post(
            "/login",
            self.creds,
            secure=True,
            HTTP_HOST=WEB_API,
            HTTP_ORIGIN=origin,
            content_type="application/json",
        )

    def admin(self):
        return self.client.post(
            "/admin/login/",
            self.creds,
            secure=True,
            HTTP_HOST=WEB_API,
            HTTP_ORIGIN=TEST_API,
        )

    def test_anonymous_archive_and_person_have_distinct_targets(self):
        from guantou.legacy_import import SOURCE_SYSTEM

        self.link.source_id = "1"
        self.sign()
        self.source.return_value = 1
        self.assertEqual(self.api().status_code, 401)
        placeholder = User.objects.create_user("frozen-example", is_active=False)
        frozen = LegacyImportRecord.objects.create(
            source_system=SOURCE_SYSTEM,
            source_table="auth_user",
            source_id="1",
            target_model="auth.User",
            target_id=placeholder.pk,
            action="created",
            metadata={"locked": True, "book_source": False},
        )
        self.assertEqual(self.api().status_code, 200)
        self.assertEqual(self.admin().status_code, 302)
        frozen.target_id = self.user.pk
        frozen.save()
        self.assertEqual(self.api().status_code, 401)

    def test_same_source_session_and_revocation(self):
        self.assertEqual(self.admin().status_code, 302)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        result = self.api()
        self.assertEqual(result.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())
        token = result.json()["token"]
        self.assertEqual(token_check(token), self.user)
        self.grant.delete()
        self.assertFalse(token_check(token))
        self.assertEqual(self.api().status_code, 401)
        self.assertEqual(
            self.client.get("/admin/", secure=True, HTTP_HOST=WEB_API).status_code, 302
        )
        self.assertTrue(is_managed_staff(self.user))

    def test_mismatched_id_wrong_role_and_local_password_refused(self):
        self.source.return_value = 76
        self.assertEqual(self.admin().status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.api().status_code, 401)
        self.source.reset_mock()
        self.assertEqual(self.api(origin=TEST_API).status_code, 401)
        self.user.is_superuser = True
        self.user.save()
        self.assertEqual(self.api().status_code, 401)
        self.sign()
        self.user.set_password(self.creds["password"])
        self.user.save()
        self.assertEqual(self.api().status_code, 401)
        self.source.assert_not_called()

    def test_binding_revoked_while_source_checks_credentials(self):
        def revoke(*args):
            self.link.metadata["disabled"] = True
            self.link.save()
            return 77

        self.source.side_effect = revoke
        self.assertEqual(self.api().status_code, 401)
        self.source.assert_called_once()

    def test_site_role_requires_signed_assignment_and_no_book_account(self):
        self.user.is_superuser = True
        self.user.save()
        self.sign()
        self.grant.delete()
        self.assertEqual(self.api().status_code, 200)
        self.link.source_id = "2"
        self.sign()
        self.assertEqual(self.api().status_code, 401)
        self.source.assert_called_once()

    def test_ordinary_local_login_does_not_forward_credentials(self):
        self.creds["username"] = "local-example"
        User.objects.create_user(**self.creds)
        self.assertEqual(self.api().status_code, 200)
        self.source.assert_not_called()
