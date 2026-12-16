from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    CurationAction,
    CuratorGrant,
    Dialect,
    Entry,
    EntryWriting,
    PronunciationVariant,
    WritingForm,
)


class TonePlanAdminTests(TestCase):
    def setUp(self):
        self.root = Dialect.objects.create(name="闽", code="tone-min")
        self.region = Dialect.objects.create(
            name="莆仙", code="tone-puxian", parent=self.root
        )
        self.town = Dialect.objects.create(
            name="城里", code="tone-city", parent=self.region
        )
        self.other = Dialect.objects.create(name="外地", code="tone-other")
        self.editor = User.objects.create_user(
            "tone-editor", password="pass", is_staff=True
        )
        self.lexical = User.objects.create_user(
            "tone-lexical", password="pass", is_staff=True
        )
        self.superuser = User.objects.create_superuser(
            "tone-superuser", email="superuser@example.test", password="pass"
        )
        self.grant = CuratorGrant.objects.create(
            user=self.editor,
            role=CuratorGrant.Role.REGIONAL,
            dialect=self.region,
            valid_from=timezone.now() - timedelta(minutes=1),
            valid_until=timezone.now() + timedelta(days=2),
            reason="经授权校订本地区读音",
        )
        CuratorGrant.objects.create(
            user=self.lexical,
            role=CuratorGrant.Role.LEXICAL,
            reason="词条范围整理",
        )
        self.local_variant = self.make_variant(self.town, "本地词")
        self.outside_variant = self.make_variant(self.other, "外地词")

    def make_variant(self, dialect, word):
        entry = Entry.objects.create(summary=f"{word}的释义")
        writing = WritingForm.objects.create(
            text=word,
            normalized_text=word,
            form_type=WritingForm.FormType.ORTHOGRAPHIC,
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=writing,
            relation_type=EntryWriting.RelationType.PRIMARY,
            status=EntryWriting.Status.REVIEWED,
        )
        return PronunciationVariant.objects.create(
            entry=entry,
            dialect=dialect,
            ipa="/pue21/",
            base_romanization="pue21",
            surface_romanization="pue21",
            ipa_context=PronunciationVariant.IPAContext.CONNECTED,
            plan_romanization="",
            plan_note="待核",
        )

    def admin_urls(self):
        return (
            reverse("admin:guantou_pronunciationvariant_tone_plan"),
            reverse(
                "admin:guantou_pronunciationvariant_tone_plan_edit",
                args=[self.local_variant.pk],
            ),
        )

    def test_regional_editor_sees_only_authorized_records_and_readonly_source(self):
        self.client.force_login(self.editor)
        list_url, edit_url = self.admin_urls()
        listing = self.client.get(list_url)
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "本地词")
        self.assertNotContains(listing, "外地词")
        changelist = self.client.get(
            reverse("admin:guantou_pronunciationvariant_changelist")
        )
        self.assertRedirects(changelist, list_url)

        page = self.client.get(edit_url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "/pue21/")
        self.assertContains(page, "pue21")

    def test_only_valid_citation_tones_save_and_original_transcription_is_immutable(
        self,
    ):
        self.client.force_login(self.editor)
        list_url, edit_url = self.admin_urls()
        for invalid in ("pue21", "pue55", "pue0", "pue8", "jiao2", "qiao2", "tv5"):
            response = self.client.post(
                edit_url, {"romanization": invalid, "note": "田野核对"}
            )
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "不能作为本调")
        response = self.client.post(
            edit_url,
            {"romanization": "pue5lai2", "note": "来源：城里调查表第 4 页"},
        )
        self.assertRedirects(response, edit_url)

        self.local_variant.refresh_from_db()
        self.assertEqual(self.local_variant.plan_romanization, "pue5 lai2")
        self.assertEqual(self.local_variant.plan_version, "manual-v1")
        self.assertEqual(self.local_variant.plan_search, "puelai")
        self.assertEqual(self.local_variant.base_romanization, "pue21")
        self.assertEqual(self.local_variant.surface_romanization, "pue21")
        self.assertEqual(self.local_variant.ipa, "/pue21/")
        action = CurationAction.objects.get(
            target_type=CurationAction.TargetType.PRONUNCIATION,
            target_id=self.local_variant.pk,
        )
        self.assertEqual(action.actor, self.editor)
        self.assertEqual(action.grant, self.grant)
        self.assertEqual(action.action_type, CurationAction.ActionType.REVIEW)
        self.assertIn("来源", action.reason)
        self.assertEqual(action.after_snapshot["plan_version"], "manual-v1")

    def test_note_required_and_unauthorized_user_cannot_browse_or_edit(self):
        self.client.force_login(self.editor)
        _, edit_url = self.admin_urls()
        missing_note = self.client.post(
            edit_url, {"romanization": "pue5", "note": "   "}
        )
        self.assertEqual(missing_note.status_code, 200)
        self.assertContains(missing_note, "请写明来源或判断理由")

        self.client.force_login(self.lexical)
        list_url, _ = self.admin_urls()
        self.assertEqual(self.client.get(list_url).status_code, 403)
        denied_edit = self.client.get(edit_url)
        self.assertEqual(denied_edit.status_code, 404, denied_edit.content[:2000])
        self.assertEqual(
            self.client.get(
                reverse(
                    "admin:guantou_pronunciationvariant_change",
                    args=[self.local_variant.pk],
                )
            ).status_code,
            403,
        )

    def test_list_filters_cross_book_incomplete_manual_and_plan_spelling(self):
        cross_book = self.make_variant(self.town, "跨书词")
        cross_book.plan_romanization = "pue5"
        cross_book.plan_note = "跨书异注 · 与简明词汇不同"
        cross_book.plan_version = "pxm-plan-test"
        cross_book.save()
        partial = self.make_variant(self.town, "待核词")
        partial.plan_romanization = "□ lai2"
        partial.plan_note = "第1字本调待核"
        partial.plan_version = "pxm-plan-test"
        partial.save()
        manual = self.make_variant(self.town, "人工词")
        manual.plan_romanization = "pue5"
        manual.plan_note = "来源：本地调查表"
        manual.plan_version = "manual-v1"
        manual.save()
        self.client.force_login(self.editor)
        list_url, _ = self.admin_urls()

        response = self.client.get(list_url, {"tone_status": "cross-book"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "跨书词")
        self.assertNotContains(response, "待核词")
        self.assertNotContains(response, "人工词")

        response = self.client.get(list_url, {"tone_status": "incomplete"})
        self.assertContains(response, "待核词")
        self.assertNotContains(response, "跨书词")

        response = self.client.get(list_url, {"tone_status": "manual"})
        self.assertContains(response, "人工词")
        self.assertNotContains(response, "跨书词")

        response = self.client.get(list_url, {"romanization": "pue5"})
        self.assertContains(response, "跨书词")
        self.assertNotContains(response, "人工词")

    def test_list_paginates_and_retains_filters_between_pages(self):
        for index in range(51):
            self.make_variant(self.town, f"分页词{index}")
        self.client.force_login(self.editor)
        list_url, _ = self.admin_urls()
        response = self.client.get(
            list_url,
            {"writing": "分页词", "tone_status": "incomplete", "page": "2"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertEqual(len(response.context["page_obj"].object_list), 1)
        self.assertContains(response, "writing=%E5%88%86%E9%A1%B5%E8%AF%8D")
        self.assertContains(response, "tone_status=incomplete")

    @override_settings(BOX_STATION_ROOTS={"pxm": "tone-min.tone-puxian.tone-city"})
    def test_regional_scope_is_intersected_with_station_scope_but_superuser_is_global(
        self,
    ):
        station_sibling = Dialect.objects.create(
            name="莆仙外片", code="tone-sibling", parent=self.region
        )
        sibling_variant = self.make_variant(station_sibling, "站点外词")
        broad_editor = User.objects.create_user(
            "tone-broad-editor", password="pass", is_staff=True
        )
        CuratorGrant.objects.create(
            user=broad_editor,
            role=CuratorGrant.Role.REGIONAL,
            dialect=self.region,
            valid_from=timezone.now() - timedelta(minutes=1),
            valid_until=timezone.now() + timedelta(days=2),
            reason="跨子片授权用于边界测试",
        )
        list_url, _ = self.admin_urls()
        edit_url = reverse(
            "admin:guantou_pronunciationvariant_tone_plan_edit",
            args=[sibling_variant.pk],
        )

        self.client.force_login(broad_editor)
        station_headers = {
            "HTTP_HOST": "api.pxm.test.example.invalid",
            "HTTP_X_BOX_STATION": "general",
        }
        listing = self.client.get(list_url, **station_headers)
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "本地词")
        self.assertNotContains(listing, "站点外词")
        self.assertEqual(self.client.get(edit_url, **station_headers).status_code, 404)
        denied_update = self.client.post(
            edit_url,
            {"romanization": "pue5", "note": "越站尝试"},
            **station_headers,
        )
        self.assertEqual(denied_update.status_code, 404)
        sibling_variant.refresh_from_db()
        self.assertEqual(sibling_variant.plan_romanization, "")

        self.client.force_login(self.superuser)
        global_listing = self.client.get(list_url, **station_headers)
        self.assertEqual(global_listing.status_code, 200)
        self.assertContains(global_listing, "站点外词")
        self.assertEqual(self.client.get(edit_url, **station_headers).status_code, 200)
        changelist = self.client.get(
            reverse("admin:guantou_pronunciationvariant_changelist"),
            **station_headers,
        )
        self.assertContains(changelist, "莆仙本调校订")
