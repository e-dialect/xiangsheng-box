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

    def test_station_workbench_and_history_are_not_public_staff_lists(self):
        from django.urls import reverse

        queue = reverse("admin:guantou_curation_workbench")
        self.assertNotContains(self.client.get("/admin/"), queue)
        for path in [
            queue,
            "/admin/guantou/curationaction/",
            "/admin/guantou/curatorapplication/",
        ]:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(queue).status_code, 302)

    def test_admin_workbench_audits_only_granted_recordings(self):
        from django.urls import reverse
        from guantou.models import CuratorGrant, CurationAction, Recording, Dialect
        from siteconfig.models import SiteSettings

        queue = reverse("admin:guantou_curation_workbench")
        grant = CuratorGrant.objects.create(
            user=self.staff,
            role=CuratorGrant.Role.REGIONAL,
            dialect=self.root,
            granted_by=User.objects.create_superuser("grantor"),
            reason="地区审核",
        )
        own = Recording.objects.create(
            usage_dialect=self.root, original_gloss="站内草稿"
        )
        outside = Recording.objects.create(
            usage_dialect=Dialect.objects.create(name="远方", code="station-outside"),
            original_gloss="外地草稿",
        )
        self.assertContains(self.client.get("/admin/"), queue)
        response = self.client.get(queue)
        self.assertContains(response, "站内草稿")
        self.assertNotContains(response, "外地草稿")
        self.assertEqual(self.client.get(queue + "?kind=entry").status_code, 403)
        self.assertContains(self.client.get("/curation/"), queue)
        decision = dict(
            status="rejected",
            target_id=outside.pk,
            reason="需要再行确认",
            revision=response.context["rows"][0]["revision"],
        )
        self.assertEqual(self.client.post(queue, decision).status_code, 403)
        self.assertFalse(CurationAction.objects.exists())
        # Two valid regional grants still cannot widen a pinned station.
        CuratorGrant.objects.create(
            user=self.staff,
            role=CuratorGrant.Role.REGIONAL,
            dialect=outside.usage_dialect,
            granted_by=grant.granted_by,
            reason="第二个授权区",
        )
        listing = reverse("admin:guantou_recording_changelist")
        self.assertContains(self.client.get(listing), "外地草稿")
        with self.settings(
            BOX_STATION_HOSTS={"testserver": "pxm"},
            BOX_PRODUCT_PROFILE_ORIGINS={"https://example.org": "pxm"},
        ):
            self.assertContains(
                self.client.get(queue), "https://example.org/pages/curation/index"
            )
            self.assertNotContains(self.client.get(queue), "外地草稿")
            self.assertNotContains(self.client.get(listing), "外地草稿")
            self.assertEqual(
                self.client.get("/curation/").json()["pending"]["recordings"], 1
            )
            tasks = self.client.get("/curation/tasks/").json()["results"]
            self.assertEqual(
                [row["id"] for row in tasks if row["kind"] == "recording"], [own.pk]
            )
            self.assertEqual(self.client.post(queue, decision).status_code, 403)
        decision["target_id"] = own.pk
        self.assertEqual(self.client.post(queue, decision).status_code, 302)
        own.refresh_from_db()
        self.assertEqual(own.status, "rejected")
        self.assertEqual(
            CurationAction.objects.get(actor=self.staff).grant_id, grant.pk
        )
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"remote_capabilities": {"curation_workbench": False}}
        )
        self.assertEqual(self.client.get(queue).status_code, 403)
        self.assertNotContains(self.client.get("/admin/"), queue)

    def test_admin_has_all_queues_and_returns_from_lists(self):
        from django.urls import reverse
        from guantou.models import Entry, PronunciationVariant

        self.client.force_login(User.objects.create_superuser("admin-queue-test"))
        queue = reverse("admin:guantou_curation_workbench")
        entry = Entry.objects.create(usage_dialect=self.root, summary="测试条目")
        PronunciationVariant.objects.create(entry=entry, dialect=self.root, ipa="a")
        for kind in [
            "entry",
            "sense",
            "legacy_candidate",
            "pronunciation",
            "recording",
            "recording_link",
        ]:
            self.assertContains(self.client.get(queue + "?kind=" + kind), "整理工作台")
        self.assertContains(self.client.get("/admin/guantou/entry/"), queue)
        self.assertEqual(
            self.client.get("/admin/guantou/curationaction/add/").status_code, 403
        )

    def test_lexical_queue_visible_without_direct_model_grants(self):
        from django.urls import reverse
        from guantou.models import CuratorGrant

        queue = reverse("admin:guantou_curation_workbench")
        grant = CuratorGrant.objects.create(
            user=self.staff,
            role=CuratorGrant.Role.LEXICAL,
            granted_by=User.objects.create_superuser("lexical-grantor"),
            reason="词条审核",
        )
        home = self.client.get("/admin/")
        self.assertContains(home, queue + "?kind=entry")
        self.assertNotContains(home, "当前没有可用模块")
        self.assertEqual(self.client.get(queue + "?kind=recording").status_code, 403)
        grant.revoked_at = timezone.now()
        grant.save(update_fields=["revoked_at"])
        self.assertEqual(self.client.get(queue).status_code, 403)
        self.assertNotContains(self.client.get("/admin/"), queue)
