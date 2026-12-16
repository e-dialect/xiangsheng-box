from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from exams.models import Certificate
from siteconfig.models import RegionalGrant
from siteconfig.stations import root_for


class StationAdminWorkbenchTests(TestCase):
    def setUp(self):
        self.root = root_for("pxm")
        self.staff = User.objects.create_user(
            "station-issuer", password="local-test-password", is_staff=True
        )
        self.client.force_login(self.staff)

    def grant(self, role):
        RegionalGrant.objects.create(
            dialect=self.root,
            role=role,
            user=self.staff,
            valid_until=timezone.now() + timedelta(days=1),
            reason="admin workbench test",
        )

    def test_admin_theme_allows_only_same_origin_history_frames(self):
        admin = User.objects.create_superuser(username="history-frame-test")
        self.client.force_login(admin)
        for path in ("/admin/", "/site-settings/capabilities"):
            self.assertEqual(self.client.get(path).get("X-Frame-Options"), "DENY")
        history = self.client.get(f"/admin/auth/user/{admin.pk}/history/")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.get("X-Frame-Options"), "SAMEORIGIN")
        self.client.logout()
        self.assertEqual(
            self.client.get("/admin/login/").get("X-Frame-Options"), "DENY"
        )

    def test_home_shows_only_station_modules_current_user_can_open(self):
        self.grant("issuer")

        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "管理工作入口")
        self.assertContains(response, "PLPT 正式证书")
        self.assertNotContains(response, "莆仙话题库")
        self.assertContains(response, "admin/hinghwa/admin.css")
        self.assertContains(response, "当前账号获准访问")

    def test_home_has_clear_empty_state_without_regional_roles(self):
        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "当前没有可用模块")
        self.assertNotContains(response, "PLPT 正式证书")

    def test_issue_form_posts_in_django_admin_and_can_revoke_afterward(self):
        self.grant("issuer")

        add_response = self.client.post(
            "/admin/exams/certificate/add/",
            {
                "name": "测试持有人",
                "user": "",
                "place": "测试考点",
                "level": "1",
                "sequence": "1",
                "grade": "合格",
                "scores": "[20, 20, 20, 20]",
                "confirm": "on",
                "_save": "保存",
            },
            follow=True,
        )

        self.assertEqual(add_response.status_code, 200)
        cert = Certificate.objects.get(name="测试持有人")
        self.assertEqual(cert.issuer, self.staff)

        edit_form = self.client.get(f"/admin/exams/certificate/{cert.pk}/change/")
        self.assertEqual(edit_form.status_code, 200)
        self.assertContains(edit_form, "确认签发新证书")

        change_response = self.client.post(
            f"/admin/exams/certificate/{cert.pk}/change/",
            {"reason": "证书信息录入有误", "confirm": "on", "_save": "保存"},
            follow=True,
        )

        self.assertEqual(change_response.status_code, 200)
        cert.refresh_from_db()
        self.assertEqual(cert.reason, "证书信息录入有误")
        self.assertIsNotNone(cert.revoked_at)
        self.assertEqual(cert.revoked_by, self.staff)
