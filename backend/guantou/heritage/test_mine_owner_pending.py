from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from guantou.models import Dialect, Recording, RecordingMedia
from heritage.models import LegacyRow
from siteconfig.stations import root_for
from user.models import UserInfo
from user.preview_history import HOLD
from user.tokens import generate_token


def auth_headers(user):
    return {
        "HTTP_AUTHORIZATION": f"Bearer {generate_token(user)}",
        "HTTP_X_BOX_STATION": "pxm",
    }


@override_settings(BOX_STATION_ROOTS={"pxm": "闽.莆仙"})
class HeritageMineOwnerPendingRecordingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = root_for("pxm")
        cls.accent = Dialect.objects.create(
            parent=cls.root, code="待改测试点", name="待改测试点"
        )
        cls.owner = User.objects.create_user("pending_owner")
        cls.stranger = User.objects.create_user("pending_stranger")
        UserInfo.objects.create(user=cls.owner, nickname="投稿同乡")
        UserInfo.objects.create(user=cls.stranger, nickname="路人")

    def create_managed_recording(
        self, *, status, visibility=False, review_reason="", gloss="测试乡音"
    ):
        media = RecordingMedia.objects.create(
            owner=self.owner,
            content=b"synthetic-audio",
            duration_ms=1200,
        )
        return Recording.objects.create(
            usage_dialect=self.accent,
            recorder=self.owner,
            media=media,
            status=status,
            visibility=visibility,
            publication_consent="public-display-v1",
            speaker_consent_source=Recording.SpeakerConsent.SELF,
            review_reason=review_reason,
            original_gloss=gloss,
            audio_url=f"/files/recording-media/{media.pk}/",
        )

    def fetch_mine(self, tab, user=None, **params):
        actor = user or self.owner
        return self.client.get(
            "/heritage/mine/", {"tab": tab, **params}, **auth_headers(actor)
        )

    def test_owner_managed_draft_and_rejected_recordings_expose_recording_id_and_reason(
        self,
    ):
        draft = self.create_managed_recording(
            status=Recording.Status.DRAFT,
            visibility=False,
            gloss="待审核样本",
        )
        rejected = self.create_managed_recording(
            status=Recording.Status.REJECTED,
            visibility=False,
            review_reason="环境杂音较大，请靠近麦克风重录",
            gloss="待重录样本",
        )
        rejected_blank = self.create_managed_recording(
            status=Recording.Status.REJECTED,
            visibility=False,
            review_reason="   ",
            gloss="无说明退回样本",
        )

        for tab in ("recordings", "private"):
            response = self.fetch_mine(tab)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            by_title = {item["title"]: item for item in response.json()["results"]}

            self.assertEqual(by_title["待审核样本"]["recording_id"], draft.pk)
            self.assertNotIn("review_reason", by_title["待审核样本"])

            self.assertEqual(by_title["待重录样本"]["recording_id"], rejected.pk)
            self.assertEqual(
                by_title["待重录样本"]["review_reason"],
                "环境杂音较大，请靠近麦克风重录",
            )

            self.assertEqual(
                by_title["无说明退回样本"]["recording_id"], rejected_blank.pk
            )
            self.assertNotIn("review_reason", by_title["无说明退回样本"])

    def test_unmanaged_legacy_private_records_keep_recording_id_none(self):
        unmanaged_private = Recording.objects.create(
            usage_dialect=self.accent,
            recorder=self.owner,
            media=None,
            visibility=False,
            status=Recording.Status.REJECTED,
            review_reason="旧表未受管记录",
            original_gloss="旧站未受管录音",
            audio_url="https://example.test/legacy-private.mp3",
        )
        LegacyRow.objects.create(
            table=HOLD + "recording",
            source_id="9001",
            payload={
                "owner_id": self.owner.pk,
                "title": "旧站持留录音",
                "detail": "旧库归档",
                "date": "2022-05-01 10:00:00",
            },
        )
        public_legacy = Recording.objects.create(
            usage_dialect=self.accent,
            recorder=self.owner,
            media=None,
            visibility=True,
            status=Recording.Status.PUBLISHED,
            original_gloss="旧站已公开录音",
            audio_url="https://example.test/legacy-public.mp3",
        )

        recordings_payload = self.fetch_mine("recordings").json()["results"]
        by_title = {item["title"]: item for item in recordings_payload}

        self.assertIsNone(by_title["旧站未受管录音"]["recording_id"])
        self.assertEqual(unmanaged_private.media_id, None)
        self.assertIsNone(by_title["旧站持留录音"]["recording_id"])
        self.assertEqual(by_title["旧站已公开录音"]["recording_id"], public_legacy.pk)
        self.assertNotIn("review_reason", by_title["旧站已公开录音"])

    def test_stranger_cannot_list_owner_pending_or_rejected_recordings(self):
        self.create_managed_recording(
            status=Recording.Status.REJECTED,
            visibility=False,
            review_reason="仅投稿人可见的退回原因",
            gloss="私密退回录音",
        )
        for tab in ("recordings", "private"):
            res = self.fetch_mine(
                tab, user=self.stranger, owner=self.owner.pk, user_id=self.owner.pk
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["count"], 0)
