from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from user.models import UserInfo

from .models import (
    CuratorGrant,
    Dialect,
    Entry,
    Recording,
    RecordingEntryLink,
    RecordingMedia,
    UsageSignal,
    UsageSignalGroup,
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
