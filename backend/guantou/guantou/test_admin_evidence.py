from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from utils.admin.review_diff import review_diff
from .models import (
    CuratorGrant,
    Dialect,
    Entry,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)


class EvidenceWorkbenchTests(TestCase):
    def setUp(self):
        self.local = Dialect.objects.create(code="desk-a", name="本地")
        self.away = Dialect.objects.create(code="desk-b", name="外地")
        self.editor = User.objects.create_user("editor", is_staff=True)
        CuratorGrant.objects.create(
            user=self.editor, role="regional_curator", dialect=self.local
        )
        self.client.force_login(self.editor)
        self.entry = Entry.objects.create(
            status="reviewed", usage_dialect=self.local, summary="例词", visibility=True
        )

    def test_front_page_counts_only_eligible_recordings_and_links(self):
        for dialect in (self.local, self.away):
            clip = Recording.objects.create(
                usage_dialect=dialect, original_gloss="合成示例"
            )
            RecordingEntryLink.objects.create(
                recording=clip, entry=self.entry, status="suggested"
            )
        home = self.client.get("/admin/")
        self.assertNotContains(home, "app_label")
        module = self.client.get("/admin/guantou/")
        self.assertNotContains(module, "app_label")
        self.assertContains(module, "乡音反馈分歧")
        self.assertContains(home, '审核录音 <span class="has-tasks">1</span>')
        self.assertContains(home, '审核录音与词条 <span class="has-tasks">1</span>')
        self.assertContains(home, "乡音反馈分歧 <span>0</span>")
        self.assertNotContains(home, "?kind=entry")
        CuratorGrant.objects.filter(user=self.editor).delete()
        self.assertNotContains(self.client.get("/admin/"), "直接处理待办")

    def test_entry_inlines_only_show_viewable_audio_and_readings(self):
        self.editor.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="guantou",
                codename__in=["view_entry", "view_recordingentrylink"],
            )
        )
        for dialect in (self.local, self.away):
            PronunciationVariant.objects.create(
                entry=self.entry,
                dialect=dialect,
                base_romanization=f"reading-{dialect.code}",
            )
            clip = Recording.objects.create(
                usage_dialect=dialect,
                status="published",
                visibility=True,
                audio_url=f"https://example.test/{dialect.code}.wav",
                publication_consent="public-display-v1",
            )
            RecordingEntryLink.objects.create(
                recording=clip, entry=self.entry, status="accepted"
            )
        path = reverse("admin:guantou_entry_change", args=[self.entry.pk])
        page = self.client.get(path)
        self.assertContains(page, "reading-desk-a")
        self.assertContains(page, "desk-a.wav")
        self.assertNotContains(page, "reading-desk-b")
        self.assertNotContains(page, "desk-b.wav")
        self.assertNotContains(page, 'name="recording_links-0-status"')
        self.assertEqual(
            self.client.post(path, {"summary": "未授权修改"}).status_code, 403
        )
        CuratorGrant.objects.filter(user=self.editor).delete()
        page = self.client.get(path)
        self.assertNotContains(page, "desk-a.wav")
        self.assertNotContains(page, "reading-desk-a")

    def test_diff_only_compares_matching_text_fields_and_escapes_input(self):
        shown = review_diff(
            {"plan_romanization": "gi2", "summary": "<甲>", "speaker_label": "private"},
            {
                "plan_romanization": "gi4",
                "summary": "<乙>",
                "speaker_label": "new private",
            },
        )
        self.assertIn("gi<del>2</del><ins>4</ins>", shown)
        self.assertIn("&lt;<del>甲</del><ins>乙</ins>&gt;", shown)
        self.assertNotIn("private", shown)
        self.assertEqual(review_diff({"summary": "old"}, {}), "—")
        self.assertEqual(review_diff([], {}), "—")
        self.assertNotIn(
            "<script>", review_diff({"writing": ""}, {"writing": "<script>"})
        )
