from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.core.exceptions import ValidationError

from announcements.models import Announcement
from guantou.models import Dialect
from user.models import UserInfo
from user.tokens import generate_token

from .models import ProductProfile, SiteSettings, StationRule


def bearer(user):
    return f"Bearer {generate_token(user)}"


class SiteSettingsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", password="pw", email="admin@example.com"
        )
        UserInfo.objects.create(user=self.admin, nickname="管理员")
        self.author = User.objects.create_user(
            username="author", password="pw", email="author@example.com"
        )
        UserInfo.objects.create(user=self.author, nickname="作者")
        self.client = Client()

    def test_singleton_settings_are_reused(self):
        first = SiteSettings.get_solo()
        second = SiteSettings.get_solo()
        self.assertEqual(first.id, 1)
        self.assertEqual(first.id, second.id)

    def test_featured_announcements_keep_configured_order(self):
        first = Announcement.objects.create(
            author=self.author,
            title="第一条",
            description="",
            content="",
            visibility=True,
        )
        second = Announcement.objects.create(
            author=self.author,
            title="第二条",
            description="",
            content="",
            visibility=True,
        )
        response = self.client.put(
            "/site-settings/featured-announcements",
            data='{"featured_announcements": [%d, %d]}' % (second.id, first.id),
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(self.admin),
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.get("/site-settings/featured-announcements")
        self.assertEqual(response.status_code, 200)
        ids = [
            item["announcement"]["id"]
            for item in response.json()["featured_announcements"]
        ]
        self.assertEqual(ids, [second.id, first.id])

    def test_announcement_settings_reject_dangling_hidden_and_duplicate_ids(self):
        visible = Announcement.objects.create(
            author=self.author,
            title="公开",
            content="",
            visibility=True,
        )
        hidden = Announcement.objects.create(
            author=self.author,
            title="未发布",
            content="",
            visibility=False,
        )
        settings = SiteSettings.get_solo()
        settings.featured_announcements = [visible.id]
        settings.save(update_fields=["featured_announcements"])

        for ids in ([hidden.id], [999999], [visible.id, visible.id], ["bad-id"]):
            with self.subTest(ids=ids):
                response = self.client.put(
                    "/site-settings/featured-announcements",
                    data={"featured_announcements": ids},
                    content_type="application/json",
                    HTTP_AUTHORIZATION=bearer(self.admin),
                )
                self.assertEqual(response.status_code, 400)
                settings.refresh_from_db()
                self.assertEqual(settings.featured_announcements, [visible.id])

    def test_retired_featured_cans_endpoint_is_not_public(self):
        self.assertEqual(
            self.client.get("/site-settings/featured-cans").status_code, 404
        )

    def test_public_capabilities_return_complete_boolean_switches(self):
        settings = SiteSettings.get_solo()
        settings.remote_capabilities = {"recording": False}
        settings.save(update_fields=["remote_capabilities"])

        response = self.client.get("/site-settings/capabilities")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["version"], 1)
        self.assertIs(payload["supports_reviewed_writing_types"], True)
        self.assertFalse(payload["capabilities"]["recording"])
        self.assertTrue(payload["capabilities"]["listen_feed"])
        self.assertTrue(payload["capabilities"]["wechat_auth"])
        self.assertFalse(payload["capabilities"]["xhs_auth"])
        self.assertEqual(payload["cache_seconds"], 300)

    @override_settings(
        XHS_MINI_APP_ID="xhs_app_1",
        XHS_MINI_APP_SECRET="xhs_secret_1",
    )
    def test_xhs_auth_capability_requires_both_credentials_and_remote_switch(self):
        settings = SiteSettings.get_solo()
        settings.remote_capabilities = {}
        settings.save(update_fields=["remote_capabilities"])
        enabled = self.client.get("/site-settings/capabilities").json()
        self.assertTrue(enabled["capabilities"]["xhs_auth"])

        settings.remote_capabilities = {"xhs_auth": False}
        settings.full_clean()
        settings.save(update_fields=["remote_capabilities"])
        disabled = self.client.get("/site-settings/capabilities").json()
        self.assertFalse(disabled["capabilities"]["xhs_auth"])

    def test_mp_xhs_platform_header_enforces_mini_program_ceiling_and_station_rules(
        self,
    ):
        dialect = Dialect.objects.create(name="测试点", code="xhs-test-point")
        profile, _ = ProductProfile.objects.get_or_create(pk="general")

        default_xhs = self.client.get(
            "/site-settings/capabilities",
            {"dialect_id": dialect.pk},
            HTTP_X_BOX_PLATFORM="mp-xhs",
        ).json()["actions"]
        self.assertFalse(default_xhs["comment_write"])
        self.assertFalse(default_xhs["article_write"])
        self.assertTrue(default_xhs["recording"])

        StationRule.objects.create(
            profile=profile,
            dialect=dialect,
            platform="mp-xhs",
            action="comment_write",
            enabled=True,
        )
        granted_xhs = self.client.get(
            "/site-settings/capabilities",
            {"dialect_id": dialect.pk},
            HTTP_X_BOX_PLATFORM="mp-xhs",
        ).json()["actions"]
        self.assertTrue(granted_xhs["comment_write"])
        self.assertFalse(granted_xhs["article_write"])

        # Independent from mp-weixin rules on the same dialect.
        default_wechat = self.client.get(
            "/site-settings/capabilities",
            {"dialect_id": dialect.pk},
            HTTP_X_BOX_PLATFORM="mp-weixin",
        ).json()["actions"]
        self.assertFalse(default_wechat["comment_write"])
        with override_settings(BOX_MINI_API_HOSTS={"testserver": "general"}):
            pinned = self.client.get(
                "/site-settings/capabilities",
                {"dialect_id": dialect.pk},
                HTTP_X_BOX_PLATFORM="mp-xhs",
            )
            self.assertEqual(pinned.wsgi_request.station_platform, "mp-weixin")
            self.assertFalse(pinned.json()["actions"]["comment_write"])

        StationRule.objects.create(
            profile=profile,
            dialect=dialect,
            platform="mp-weixin",
            action="article_write",
            enabled=True,
        )
        with override_settings(
            BOX_MINI_API_HOSTS={"wx.example.test": "general"},
            BOX_XHS_API_HOSTS={"xhs.example.test": "general"},
        ):
            for host, platform, hint in (
                ("xhs.example.test", "mp-xhs", "mp-weixin"),
                ("wx.example.test", "mp-weixin", "mp-xhs"),
            ):
                for spoof in (hint, "h5", ""):
                    with self.subTest(host=host, spoof=spoof):
                        response = self.client.get(
                            "/site-settings/capabilities",
                            {"dialect_id": dialect.pk},
                            HTTP_HOST=host,
                            HTTP_X_BOX_PLATFORM=spoof,
                            HTTP_X_BOX_STATION="pxm",
                        )
                        self.assertEqual(response.wsgi_request.station_key, "general")
                        self.assertEqual(
                            response.wsgi_request.station_platform, platform
                        )
                        actions = response.json()["actions"]
                        self.assertEqual(actions["comment_write"], platform == "mp-xhs")
                        self.assertEqual(
                            actions["article_write"], platform == "mp-weixin"
                        )

    def test_remote_capability_validator_rejects_unknown_and_non_boolean_values(self):
        settings = SiteSettings.get_solo()
        for switches in ({"unknown": True}, {"recording": 1}):
            with self.subTest(switches=switches), self.assertRaises(ValidationError):
                settings.remote_capabilities = switches
                settings.full_clean()
