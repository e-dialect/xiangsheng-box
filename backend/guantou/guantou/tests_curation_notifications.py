from django.contrib.auth.models import User
from django.test import Client
from rest_framework import serializers
from rest_framework.test import APIClient, APITestCase

from files.recording_media import media_url
from inbox.models import Notification
from user.models import UserInfo
from user.tokens import generate_token

from .models import (
    CuratorGrant,
    Dialect,
    Entry,
    EvidenceLink,
    EvidenceRecord,
    CurationAction,
    Recording,
    RecordingMedia,
)


def bearer(user):
    return f"Bearer {generate_token(user)}"


class CurationReviewNotificationTests(APITestCase):
    def setUp(self):
        self.root = Dialect.objects.create(name="闽语", code="notif-min")
        self.puxian = Dialect.objects.create(
            name="莆仙方言", code="notif-puxian", parent=self.root
        )
        self.putian = Dialect.objects.create(
            name="莆田", code="notif-putian", parent=self.puxian
        )
        self.contributor = User.objects.create_user("contributor", password="secret")
        self.regional = User.objects.create_user("regional_curator", password="secret")
        self.lexical = User.objects.create_user("lexical_curator", password="secret")
        self.staff = User.objects.create_user(
            "staff_admin", password="secret", is_staff=True, is_superuser=True
        )
        for user, nickname in (
            (self.contributor, "投稿同乡"),
            (self.regional, "莆仙整理员"),
            (self.lexical, "词条整理员"),
            (self.staff, "站点管理员"),
        ):
            UserInfo.objects.create(user=user, nickname=nickname)
        CuratorGrant.objects.create(
            user=self.regional,
            role=CuratorGrant.Role.REGIONAL,
            dialect=self.puxian,
            granted_by=self.staff,
            reason="熟悉莆仙各片区口音",
        )
        CuratorGrant.objects.create(
            user=self.lexical,
            role=CuratorGrant.Role.LEXICAL,
            granted_by=self.staff,
            reason="核对词条释义与本字",
        )

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def create_draft_recording(self, recorder=None, gloss="落大雨"):
        owner = recorder or self.contributor
        media = RecordingMedia.objects.create(
            owner=owner, content=b"wav-bytes", duration_ms=1200
        )
        return Recording.objects.create(
            media=media,
            audio_url=f"/files/recording-media/{media.id}/",
            status=Recording.Status.DRAFT,
            visibility=False,
            publication_consent="public-display-v1",
            speaker_consent_source=Recording.SpeakerConsent.SELF,
            recorder=owner,
            original_gloss=gloss,
            usage_dialect=self.puxian,
        )

    def revision_for(self, recording):
        return serializers.DateTimeField().to_representation(recording.updated_at)

    def test_recording_approval_sends_curation_review_notification_with_voice_card_tip(
        self,
    ):
        recording = self.create_draft_recording(gloss="食早饭")
        response = self.client_for(self.regional).post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "recording",
                "target_id": recording.id,
                "reason": "经人工核对，同意公开此录音",
                "changes": {
                    "status": "published",
                    "revision": self.revision_for(recording),
                },
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

        notification = Notification.objects.get()
        self.assertEqual(notification.verb, Notification.Verb.CURATION_REVIEW)
        self.assertEqual(notification.recipient_id, self.contributor.id)
        self.assertEqual(notification.actor_id, self.regional.id)
        self.assertEqual(notification.related_object, recording)
        self.assertIn(
            "你的乡音投稿已通过审核并公开，快去生成有声卡片分享给同乡吧",
            notification.description,
        )

        inbox_response = Client().get(
            "/notifications",
            HTTP_AUTHORIZATION=bearer(self.contributor),
        )
        self.assertEqual(inbox_response.status_code, 200)
        payload = inbox_response.json()["notifications"][0]
        self.assertEqual(payload["verb"], "curation.review")
        self.assertIn("食早饭", payload["title"])
        self.assertEqual(
            payload["target"],
            {
                "type": "recording",
                "id": recording.id,
                "url": f"/pages/recordings/details?id={recording.id}",
                "comment_id": None,
                "parent_comment_id": None,
            },
        )

    def test_recording_rejection_includes_reason_and_detail_link(self):
        recording = self.create_draft_recording(gloss="月亮光光")
        reason = "录音环境杂音较大，请在安静处重录"
        response = self.client_for(self.regional).post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "recording",
                "target_id": recording.id,
                "reason": reason,
                "changes": {
                    "status": "rejected",
                    "revision": self.revision_for(recording),
                },
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

        notification = Notification.objects.get()
        self.assertEqual(notification.verb, Notification.Verb.CURATION_REVIEW)
        self.assertEqual(notification.recipient_id, self.contributor.id)
        self.assertIn(reason, notification.description)
        self.assertEqual(
            notification.metadata["target_url"],
            f"/pages/recordings/details?id={recording.id}",
        )

    def test_entry_review_approval_and_dispute_notify_contributor_only_on_change(
        self,
    ):
        entry = Entry.objects.create(
            summary="红团",
            usage_dialect=self.puxian,
            created_by=self.contributor,
            status=Entry.Status.DRAFT,
            visibility=True,
        )
        client = self.client_for(self.lexical)
        approved = client.post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "entry",
                "target_id": entry.id,
                "reason": "词义核对无误",
                "changes": {"status": "reviewed"},
            },
            format="json",
        )
        self.assertEqual(approved.status_code, 201, approved.data)
        self.assertEqual(Notification.objects.count(), 1)
        first = Notification.objects.first()
        self.assertEqual(first.verb, Notification.Verb.CURATION_REVIEW)
        self.assertEqual(
            first.metadata["target_url"],
            f"/pages/entries/details?id={entry.id}",
        )

        # Reviewing to the same status does not send a duplicate notification.
        unchanged = client.post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "entry",
                "target_id": entry.id,
                "reason": "再次确认词义无误",
                "changes": {"status": "reviewed"},
            },
            format="json",
        )
        self.assertEqual(unchanged.status_code, 201, unchanged.data)
        self.assertEqual(Notification.objects.count(), 1)

        disputed = client.post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "entry",
                "target_id": entry.id,
                "reason": "释义与词面不符，需补充本字证据",
                "changes": {"status": "disputed"},
            },
            format="json",
        )
        self.assertEqual(disputed.status_code, 201, disputed.data)
        self.assertEqual(Notification.objects.count(), 2)
        latest = Notification.objects.order_by("-id").first()
        self.assertIn("释义与词面不符", latest.description)

    def test_self_review_never_sends_notification_to_self(self):
        own_recording = self.create_draft_recording(
            recorder=self.regional, gloss="自录样本"
        )
        response = self.client_for(self.regional).post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "recording",
                "target_id": own_recording.id,
                "reason": "整理员自测核对通过",
                "changes": {
                    "status": "published",
                    "revision": self.revision_for(own_recording),
                },
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

        own_entry = Entry.objects.create(
            summary="自建词条",
            usage_dialect=self.puxian,
            created_by=self.lexical,
            status=Entry.Status.DRAFT,
            visibility=True,
        )
        entry_response = self.client_for(self.lexical).post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "entry",
                "target_id": own_entry.id,
                "reason": "词条整理员自建核对",
                "changes": {"status": "reviewed"},
            },
            format="json",
        )
        self.assertEqual(entry_response.status_code, 201, entry_response.data)
        self.assertFalse(Notification.objects.exists())

    def submit_audio(self, recording_id=None):
        asset = RecordingMedia.objects.create(
            owner=self.contributor,
            content=b"new" if recording_id else b"first",
            duration_ms=500,
        )
        payload = {
            "original_gloss": "原始词义",
            "audio_url": media_url(asset.pk),
            "publication_consent": "public-display-v1",
            "speaker_consent_source": "self",
        }
        if recording_id:
            url = f"/recordings/{recording_id}/resubmit/"
        else:
            url = "/recordings/"
            payload["usage_dialect_id"] = self.puxian.pk
        response = self.client_for(self.contributor).post(url, payload, format="json")
        self.assertEqual(
            response.status_code, 200 if recording_id else 201, response.data
        )
        return Recording.objects.get(pk=recording_id or response.data["id"])

    def narrow_audio(self, recording, **changes):
        return self.client_for(self.regional).post(
            "/curation/actions/",
            {
                "action_type": "narrow_scope",
                "target_type": "recording",
                "target_id": recording.id,
                "reason": "经本地听辨核对，口音归属细分为莆田",
                "changes": {"dialect_id": self.putian.id, **changes},
            },
            format="json",
        )

    def test_recording_narrow_scope_records_independent_curator_judgement(self):
        recording = self.submit_audio()
        original = EvidenceLink.objects.get(
            recording=recording, relation_type=EvidenceLink.RelationType.SUBMITTED
        )
        version = self.revision_for(recording)
        response = self.narrow_audio(recording, revision=version)
        self.assertEqual(response.status_code, 201, response.data)
        recording.refresh_from_db()
        self.assertEqual(recording.usage_dialect_id, self.putian.id)
        link = EvidenceLink.objects.get(
            recording=recording, relation_type=EvidenceLink.RelationType.SUPPORTS
        )
        proof = link.evidence
        self.assertEqual(response.data["evidence_ids"], [proof.pk])
        self.assertNotEqual(proof.pk, original.evidence_id)
        self.assertEqual(proof.contributor, self.regional)
        self.assertEqual(proof.original_text, response.data["reason"])
        self.assertEqual(proof.source_metadata["recording_revision"], version)
        self.assertEqual(proof.source_metadata["target_dialect"]["id"], self.putian.pk)
        self.assertEqual(original.evidence.original_gloss, "原始词义")

    def test_quick_narrow_requires_current_draft_after_replacement(self):
        recording = self.submit_audio()
        version = self.revision_for(recording)
        self.assertEqual(self.narrow_audio(recording).status_code, 400)
        response = self.client_for(self.regional).post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "recording",
                "target_id": recording.pk,
                "reason": "请更换录音后重新提交",
                "changes": {"status": "rejected", "revision": version},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        recording.refresh_from_db()
        self.assertEqual(
            self.narrow_audio(
                recording, revision=self.revision_for(recording)
            ).status_code,
            400,
        )
        fresh = self.submit_audio(recording.pk)
        self.assertNotEqual(fresh.media_id, recording.media_id)
        count = EvidenceRecord.objects.count()
        stale = self.narrow_audio(fresh, revision=version)
        self.assertEqual(stale.status_code, 400, stale.data)
        self.assertIn("changes.revision", stale.data["data"])
        fresh.refresh_from_db()
        self.assertEqual(fresh.usage_dialect_id, self.puxian.pk)
        self.assertEqual(EvidenceRecord.objects.count(), count)
        self.assertFalse(
            CurationAction.objects.filter(action_type="narrow_scope").exists()
        )
        self.assertEqual(
            self.narrow_audio(fresh, revision=self.revision_for(fresh)).status_code, 201
        )

    def test_miniprogram_superuser_without_grants_gets_explicit_review_capability(
        self,
    ):
        superuser = User.objects.create_superuser(
            username="mp-super",
            email="mp-super@example.com",
            password="test-password-123",
        )
        recording = self.create_draft_recording(gloss="小程序超管待审样本")
        client = self.client_for(superuser)
        summary = client.get("/curation/", HTTP_X_BOX_PLATFORM="mp-weixin")
        self.assertEqual(summary.status_code, 200, summary.data)
        self.assertEqual(summary.data["admin_links"], [])
        self.assertEqual(summary.data["grants"], [])
        self.assertTrue(summary.data["can_review_all_regions"])

        detail = client.get(
            f"/recordings/{recording.id}/", HTTP_X_BOX_PLATFORM="mp-weixin"
        )
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertNotIn("admin_url", detail.data)
        self.assertTrue(detail.data["can_review"])

        contributor_detail = self.client_for(self.contributor).get(
            f"/recordings/{recording.id}/", HTTP_X_BOX_PLATFORM="mp-weixin"
        )
        self.assertEqual(contributor_detail.status_code, 200)
        self.assertFalse(contributor_detail.data["can_review"])
