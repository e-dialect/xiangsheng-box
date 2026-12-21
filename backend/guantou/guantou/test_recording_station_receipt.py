from datetime import timedelta
from urllib.parse import urlsplit

from django.contrib.auth.models import User
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from files.recording_media import media_url

from .models import CuratorGrant, Dialect, Recording, RecordingMedia


@override_settings(
    BOX_STATION_HOSTS={"general.test": "general", "hill.test": "hill"},
    BOX_STATION_ROOTS={"hill": "hill"},
    BOX_PRODUCT_PROFILE_ORIGINS={},
    BOX_MINI_API_HOSTS={},
)
class RecordingStationReceiptTests(APITestCase):
    def test_station_submission_receipts_and_public_share_follow_the_same_recording(
        self,
    ):
        region = Dialect.objects.create(code="hill", name="合成地区")
        owner = User.objects.create_user("synthetic-collector")
        curator = User.objects.create_user("synthetic-reviewer")
        now = timezone.now()
        CuratorGrant.objects.create(
            user=curator,
            role=CuratorGrant.Role.REGIONAL,
            dialect=region,
            valid_from=now - timedelta(hours=1),
            valid_until=now + timedelta(hours=1),
        )
        collector = APIClient(HTTP_HOST="hill.test")
        collector.force_authenticate(owner)
        reviewer = APIClient(HTTP_HOST="general.test")
        reviewer.force_authenticate(curator)
        visitor = APIClient()
        hosts = ("general.test", "hill.test")

        audio = b"synthetic recording"
        asset = RecordingMedia.objects.create(
            owner=owner, content=audio, duration_ms=300
        )
        url = media_url(asset.pk)
        path = urlsplit(url).path
        submitted = collector.post(
            "/recordings/",
            {
                "audio_url": url,
                "usage_dialect_id": region.pk,
                "original_gloss": "跨站验收合成录音",
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
            },
            format="json",
        )
        self.assertEqual(submitted.status_code, 201, submitted.data)
        self.assertEqual(submitted.data["status"], Recording.Status.DRAFT)
        recording_id = submitted.data["id"]
        detail = f"/recordings/{recording_id}/"
        entry_id = submitted.data["entry_links"][0]["entry"]["id"]

        def assert_public_state(published):
            for host in hosts:
                with self.subTest(host=host, published=published):
                    request = {"HTTP_HOST": host}
                    listing = visitor.get(
                        "/recordings/", {"entry_id": entry_id}, **request
                    )
                    self.assertEqual(listing.status_code, 200)
                    self.assertEqual(
                        [row["id"] for row in listing.data["results"]],
                        [recording_id] if published else [],
                    )
                    shared = visitor.get(detail, **request)
                    self.assertEqual(shared.status_code, 200 if published else 404)
                    playable = visitor.get(
                        "/recordings/playable/", {"ids": str(recording_id)}, **request
                    )
                    self.assertEqual(playable.status_code, 200)
                    self.assertEqual(
                        playable.data["ids"], [recording_id] if published else []
                    )
                    media = visitor.get(path, **request)
                    self.assertEqual(media.status_code, 200 if published else 404)
                    if published:
                        self.assertEqual(
                            shared.data["status"], Recording.Status.PUBLISHED
                        )
                        self.assertNotIn("review_reason", shared.data)
                        self.assertEqual(media.content, audio)
                        self.assertIn("no-store", media["Cache-Control"])

        def assert_owner_receipt(status, reason=None):
            for host in hosts:
                with self.subTest(host=host, owner_status=status):
                    receipt = collector.get(detail, HTTP_HOST=host)
                    self.assertEqual(receipt.status_code, 200)
                    self.assertEqual(receipt.data["status"], status)
                    if reason is not None:
                        self.assertEqual(receipt.data["review_reason"], reason)

        assert_owner_receipt(Recording.Status.DRAFT)
        assert_public_state(False)

        def review(status, reason):
            to_review = reviewer.get(detail)
            self.assertEqual(to_review.status_code, 200)
            reviewed = reviewer.post(
                "/curation/actions/",
                {
                    "action_type": "review",
                    "target_type": "recording",
                    "target_id": recording_id,
                    "reason": reason,
                    "changes": {
                        "status": status,
                        "revision": to_review.data["updated_at"],
                    },
                },
                format="json",
            )
            self.assertEqual(reviewed.status_code, 201, reviewed.data)

        review(Recording.Status.REJECTED, "请补充录音大意")
        assert_owner_receipt(Recording.Status.REJECTED, "请补充录音大意")
        assert_public_state(False)
        resubmitted = collector.post(
            detail + "resubmit/",
            {
                "original_gloss": "合成例词的补充说明",
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
            },
            format="json",
        )
        self.assertEqual(resubmitted.status_code, 200, resubmitted.data)
        assert_owner_receipt(Recording.Status.DRAFT)
        assert_public_state(False)
        reason = "核对合成录音与公开授权"
        review(Recording.Status.PUBLISHED, reason)
        assert_owner_receipt(Recording.Status.PUBLISHED, reason)
        assert_public_state(True)

        withdrawn = collector.post(detail + "withdraw/")
        self.assertEqual(withdrawn.status_code, 200)
        self.assertEqual(withdrawn.data["status"], Recording.Status.WITHDRAWN)
        assert_owner_receipt(Recording.Status.WITHDRAWN, "投稿人已撤回")
        assert_public_state(False)
