from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.contrib.admin.models import LogEntry
from django.test import TestCase
from django.urls import reverse

from files.models import MediaAsset, MediaObject
from user.models import UserInfo

from .models import (
    CuratorGrant,
    CurationAction,
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    Recording,
    RecordingEntryLink,
    RecordingMedia,
    UsageSignal,
    UsageSignalGroup,
    WritingForm,
)


class AdminAudioTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("audio-reviewer", is_staff=True)
        self.area = Dialect.objects.create(code="local-audio", name="合成口音")
        CuratorGrant.objects.create(
            user=self.staff, role=CuratorGrant.Role.REGIONAL, dialect=self.area
        )
        self.client.force_login(self.staff)
        self.entry = Entry.objects.create(
            usage_dialect=self.area, visibility=True, status=Entry.Status.REVIEWED
        )

    def assert_player(self, response, clip, source):
        self.assertContains(response, "admin/hinghwa/review-audio.js", count=1)
        self.assertContains(response, "admin/hinghwa/review-audio.css", count=1)
        self.assertContains(response, '<audio controls preload="none"')
        self.assertContains(response, f'aria-label="试听录音 {clip.pk}"')
        self.assertContains(response, f'src="{source}"')

    def test_list_and_task_queues_keep_the_scoped_media_route(self):
        media = RecordingMedia.objects.create(content=b"synthetic", duration_ms=500)
        clip = Recording.objects.create(
            usage_dialect=self.area,
            media=media,
            publication_consent="public-display-v1",
        )
        RecordingEntryLink.objects.create(recording=clip, entry=self.entry)
        source = reverse("recording-media", args=[media.pk])
        Recording.objects.create(
            usage_dialect=self.area, audio_url="https://example.test/hidden.wav"
        )
        Recording.objects.create(
            usage_dialect=Dialect.objects.create(code="other-audio", name="其他口音"),
            audio_url="https://example.test/out-of-scope.wav",
            status=Recording.Status.PUBLISHED,
            visibility=True,
        )
        listing = self.client.get(reverse("admin:guantou_recording_changelist"))
        self.assert_player(listing, clip, source)
        self.assertContains(listing, "app-guantou model-recording change-list")
        self.assertContains(listing, "未开放试听")
        self.assertNotContains(listing, "out-of-scope.wav")
        self.assertNotContains(listing, "hidden.wav")
        for kind in ("recording", "recording_link"):
            queue = self.client.get(
                reverse("admin:guantou_curation_workbench"), {"kind": kind}
            )
            self.assert_player(queue, clip, source)
            self.assertContains(queue, "data-review-audio-row")
            self.assertNotContains(queue, "hidden.wav")

    def test_recording_link_decisions_bind_current_material_and_scope(self):
        media = RecordingMedia.objects.create(content=b"fixture-a", duration_ms=500)
        clip = Recording.objects.create(
            usage_dialect=self.area,
            media=media,
            publication_consent="public-display-v1",
            original_gloss="合成稿一",
        )
        sense = EntrySense.objects.create(entry=self.entry, gloss="合成义项")
        link = RecordingEntryLink.objects.create(
            recording=clip, entry=self.entry, sense=sense
        )
        writing = WritingForm.objects.create(text="甲")
        EntryWriting.objects.create(
            entry=self.entry, writing=writing, relation_type="primary"
        )
        evidence = EvidenceRecord.objects.create(
            source_type="other", original_text="合成依据"
        )
        attachment = EvidenceLink.objects.create(
            evidence=evidence, recording_entry_link=link
        )
        queue = reverse("admin:guantou_curation_workbench") + "?kind=recording_link"

        def form():
            (row,) = self.client.get(queue).context["rows"]
            return {
                "target_id": link.pk,
                "revision": row["revision"],
                "status": "accepted",
                "reason": "合成资料核对",
            }

        def reject_old(change):
            old = form()
            change()
            self.assertNotEqual(form()["revision"], old["revision"])
            response = self.client.post(queue, old, follow=True)
            self.assertIn(
                "未保存，请核对当前状态、授权与审核理由后重新处理。",
                [str(m) for m in get_messages(response.wsgi_request)],
            )
            link.refresh_from_db()
            self.assertTrue(link.is_current)
            self.assertEqual(link.status, RecordingEntryLink.Status.SUGGESTED)
            self.assertFalse(CurationAction.objects.exists())
            self.assertFalse(LogEntry.objects.exists())

        # QuerySet.update also exercises historical records without touching timestamps.
        mutations = (
            (clip, {"original_gloss": "合成稿二"}),
            (media, {"content": b"fixture-b"}),
            (writing, {"text": "乙"}),
            (self.entry, {"summary": "合成新词义"}),
            (sense, {"gloss": "合成义项二"}),
            (link, {"role": RecordingEntryLink.Role.MENTION}),
            (attachment, {"relation_type": EvidenceLink.RelationType.DISPUTES}),
        )
        for obj, fields in mutations:
            with self.subTest(model=obj._meta.label, fields=tuple(fields)):
                reject_old(lambda: type(obj).objects.filter(pk=obj.pk).update(**fields))
        blob = MediaObject.objects.create(
            sha256="a" * 64, size=9, content_type="audio/mpeg"
        )
        reject_old(
            lambda: MediaAsset.objects.create(
                recording_media=media, object=blob, kind="audio", state="attached"
            )
        )
        reject_old(
            lambda: MediaAsset.objects.filter(recording_media=media).update(
                state="quarantined"
            )
        )
        MediaAsset.objects.filter(recording_media=media).update(state="attached")
        reject_old(
            lambda: Recording.objects.filter(pk=clip.pk).update(
                media=None,
                audio_url="https://example.test/fixture-a.wav",
                status=Recording.Status.PUBLISHED,
                visibility=True,
            )
        )
        reject_old(
            lambda: Recording.objects.filter(pk=clip.pk).update(
                audio_url="https://example.test/fixture-b.wav",
            )
        )
        current = form()
        self.client.force_login(
            User.objects.create_user("other-reviewer", is_staff=True)
        )
        self.assertEqual(self.client.post(queue, current).status_code, 403)
        self.assertFalse(CurationAction.objects.exists())
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(queue, current).status_code, 302)
        self.assertEqual(
            link.successors.get().status, RecordingEntryLink.Status.ACCEPTED
        )
        self.assertEqual(CurationAction.objects.get().actor_id, self.staff.pk)

    def test_feedback_only_plays_evidence_still_available(self):
        UserInfo.objects.update_or_create(
            user=self.staff, defaults={"primary_dialect": self.area}
        )
        group = UsageSignalGroup.objects.create(
            entry=self.entry, area=self.area, decision=UsageSignalGroup.Decision.COEXIST
        )
        clip = Recording.objects.create(
            usage_dialect=self.area,
            visibility=True,
            status=Recording.Status.PUBLISHED,
            publication_consent="public-display-v1",
            audio_url="https://example.test/sample.wav",
        )
        link = RecordingEntryLink.objects.create(
            recording=clip, entry=self.entry, status=RecordingEntryLink.Status.ACCEPTED
        )
        UsageSignal.objects.create(
            group=group,
            user=self.staff,
            dialect=self.area,
            link=link,
            kind=UsageSignal.Kind.SAME,
        )
        path = reverse("admin:guantou_usagesignalgroup_changelist")
        page = self.client.get(path, {"closed": "1"})
        self.assert_player(page, clip, clip.audio_url)
        self.assertContains(page, "data-review-audio-row")
        clip.visibility = False
        clip.save(update_fields=["visibility"])
        self.assertNotContains(self.client.get(path, {"closed": "1"}), clip.audio_url)
