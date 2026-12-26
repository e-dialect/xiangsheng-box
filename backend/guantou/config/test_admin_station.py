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

    def test_admin_pages_load_responsive_xuan_theme_assets_and_toggle(self):
        self.grant("issuer")
        cert = Certificate.objects.create(
            name="宣纸主题测试",
            place="测试考点",
            level=1,
            sequence=2,
            grade="合格",
            scores=[20, 20, 20, 20],
            issuer=self.staff,
        )
        pages = (
            "/admin/",
            "/admin/exams/certificate/",
            "/admin/exams/certificate/add/",
            f"/admin/exams/certificate/{cert.pk}/change/",
        )
        for path in pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "app_label")
                self.assertContains(response, "admin/hinghwa/responsive-theme.css")
                self.assertContains(response, "admin/hinghwa/responsive-theme.js")
                self.assertContains(
                    response,
                    'content="width=device-width, initial-scale=1, viewport-fit=cover"',
                )
                self.assertContains(response, "xsb_admin_theme")
                self.assertContains(response, "data-admin-theme-toggle")
                self.assertContains(response, 'aria-label="切换后台主题"')
                self.assertContains(response, "主题：跟随系统")

    def test_simpleui_drawers_include_allowed_modules_and_working_list_filters(self):
        self.client.force_login(User.objects.create_superuser(username="drawer-admin"))
        listing = self.client.get("/admin/auth/user/")
        self.assertContains(listing, "data-station-drawers")
        self.assertContains(listing, 'id="nav-sidebar"', count=1)
        self.assertContains(listing, 'id="changelist-filter"', count=1)
        panel = listing.content.decode().split('id="changelist-filter"', 1)[1]
        self.assertIn('href="?is_superuser__exact=1"', panel.split("</aside>", 1)[0])
        filtered = self.client.get("/admin/auth/user/?is_superuser__exact=1")
        self.assertEqual(
            [user.username for user in filtered.context["cl"].result_list],
            ["drawer-admin"],
        )
        self.client.force_login(self.staff)
        self.grant("issuer")
        restricted = self.client.get("/admin/exams/certificate/")
        self.assertContains(restricted, 'id="nav-sidebar"')
        self.assertNotContains(restricted, 'href="/admin/auth/user/"')

    def test_responsive_xuan_theme_static_assets_define_breakpoints_and_palettes(self):
        css_response = self.client.get("/static/admin/hinghwa/responsive-theme.css")
        self.assertEqual(css_response.status_code, 200)
        css = b"".join(css_response.streaming_content).decode("utf-8")

        for breakpoint_rule in (
            "@media (max-width: 767px)",
            "@media (min-width: 768px) and (max-width: 1179px)",
            "@media (min-width: 1180px)",
        ):
            self.assertIn(breakpoint_rule, css)

        for palette_token in (
            "--workbench-bg: #f6f3ec",
            "--body-bg: #faf9f6",
            "--workbench-surface: #ffffff",
            "--workbench-text: #1f1d1a",
            "--workbench-muted: #5c564e",
            "--workbench-border: #e2dcd0",
            "--workbench-accent: #c43c29",
            "--workbench-focus: #b45309",
            "--workbench-bg: #121110",
            "--workbench-surface: #1c1a18",
            "--workbench-text: #f2efe9",
            "--workbench-muted: #b5aea3",
            "--workbench-border: #36322d",
            "--workbench-accent: #e26d54",
            "--workbench-focus: #fbbf24",
        ):
            self.assertIn(palette_token, css)

        for django_var in (
            "--primary:",
            "--secondary:",
            "--accent:",
            "--body-bg:",
            "--body-fg:",
            "--body-quiet-color:",
            "--body-loud-color:",
            "--darkened-bg:",
            "--selected-bg:",
            "--selected-row:",
            "--hairline-color:",
            "--border-color:",
            "--link-fg:",
            "--link-hover-color:",
            "--button-bg:",
            "--button-hover-bg:",
            "--default-button-bg:",
            "--default-button-hover-bg:",
            "--close-button-bg:",
            "--message-success-bg:",
            "--message-warning-bg:",
            "--message-error-bg:",
        ):
            self.assertIn(django_var, css)

        self.assertIn("min-height: 44px", css)
        self.assertIn("font-size: 16px", css)
        self.assertIn("safe-area-inset-bottom", css)
        self.assertIn("max-width: 1440px", css)
        self.assertIn("#result_list thead th", css)

        js_response = self.client.get("/static/admin/hinghwa/responsive-theme.js")
        self.assertEqual(js_response.status_code, 200)
        js = b"".join(js_response.streaming_content).decode("utf-8")
        for token in (
            "xsb_admin_theme",
            "主题：跟随系统",
            "主题：素笺",
            "主题：玄墨",
            "筛选条件",
            "aria-expanded",
            "Escape",
            "Tab",
            "isolateDrawerBackground",
            "inert",
        ):
            self.assertIn(token, js)
