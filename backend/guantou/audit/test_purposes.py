from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from files.recording_media import media_url
from guantou.models import Dialect, Recording, RecordingMedia
from .purposes import VERSION, require_recording_purpose


class PurposeFixture(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("synthetic-recorder")
        self.other = User.objects.create_user("synthetic-listener")
        self.member = APIClient()
        self.member.force_authenticate(self.owner)
        dialect = Dialect.objects.create(code="synthetic-purpose", name="合成示例")
        media = RecordingMedia.objects.create(
            owner=self.owner, content=b"fixture", duration_ms=900
        )
        response = self.member.post(
            "/recordings/",
            {
                "usage_dialect_id": dialect.pk,
                "audio_url": media_url(media.pk),
                "publication_consent": "public-display-v1",
                "original_gloss": "测试",
                "speaker_consent_source": "self",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.recording = Recording.objects.get(pk=response.data["id"])
        self.path = f"/recordings/{self.recording.pk}/"
        self.revision = self.recording.purpose_events.get().pk

    def post(self, selected, **extras):
        return self.member.post(
            self.path + "purposes/",
            {
                "selected": selected,
                "version": VERSION,
                "revision": self.revision,
                **extras,
            },
            format="json",
        )

    def publish(self):
        self.recording.visibility = True
        self.recording.status = Recording.Status.PUBLISHED
        self.recording.save()


@override_settings(RECORDING_OPTIONAL_PURPOSES=[])
class ClosedPurposeTests(PurposeFixture):
    def test_declining_extra_uses_preserves_public_access_until_withdrawal(self):
        self.publish()
        anonymous = APIClient()
        other = APIClient()
        other.force_authenticate(self.other)
        self.assertEqual(self.post(["research"]).status_code, 403)
        decision = self.post([])
        self.assertEqual(decision.status_code, 200)
        self.assertEqual(decision.data["offered"], [])
        self.assertEqual(decision.data["effective"], [])
        self.assertEqual(self.recording.purpose_events.last().operation, "decline")
        for viewer in (anonymous, other):
            detail = viewer.get(self.path)
            self.assertEqual(detail.status_code, 200)
            self.assertTrue(detail.data["visibility"])
            self.assertNotIn("purpose_receipt", detail.data)
        self.assertEqual(self.member.post(self.path + "withdraw/").status_code, 200)
        for viewer in (anonymous, other):
            self.assertEqual(viewer.get(self.path).status_code, 404)
        owner = self.member.get(self.path)
        self.assertEqual(owner.data["status"], "withdrawn")
        self.assertEqual(owner.data["purpose_receipt"]["effective"], [])
        self.assertIn("no-store", owner["Cache-Control"])


@override_settings(
    RECORDING_OPTIONAL_PURPOSES=["research", "training", "synthesis", "commercial"]
)
class PurposeTests(PurposeFixture):
    def test_owner_decisions_are_versioned_private_and_effective_only_while_published(
        self,
    ):
        self.assertEqual(self.post(["research"], version="obsolete").status_code, 409)
        self.assertEqual(self.post("training").status_code, 400)
        self.assertEqual(self.post([], revision=True).status_code, 400)
        self.assertEqual(self.post(["research", "research"]).status_code, 400)
        first = self.post(["research"])
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data["effective"], [])
        self.assertEqual(self.post(["training"]).status_code, 409)
        self.revision = first.data["revision"]
        self.publish()
        for item in ("training", "synthesis", "commercial", "derivatives"):
            with self.assertRaises(PermissionDenied):
                require_recording_purpose(self.recording.pk, item)
        self.assertEqual(
            require_recording_purpose(self.recording.pk, "research").pk,
            self.recording.pk,
        )
        self.assertNotIn("purpose_receipt", APIClient().get(self.path).data)
        detail = self.member.get(self.path)
        self.assertIn("no-store", detail["Cache-Control"])
        self.assertEqual(detail.data["purpose_receipt"]["effective"], ["research"])
        self.member.force_authenticate(self.other)
        self.assertEqual(self.post(["research"]).status_code, 404)
        self.member.force_authenticate(self.owner)
        self.assertEqual(self.post([]).status_code, 200)
        with self.assertRaises(PermissionDenied):
            require_recording_purpose(self.recording.pk, "research")
        self.assertEqual(
            list(
                self.recording.purpose_events.order_by("pk").values_list(
                    "operation", flat=True
                )
            ),
            ["submit", "select", "decline"],
        )

    def test_withdraw_and_unknown_versions_stop_new_processing(self):
        self.publish()
        self.assertEqual(self.post(["training", "research"]).status_code, 200)
        prior = self.recording.purpose_events.last()
        prior.version = "old"
        prior.save()
        self.assertTrue(
            self.member.get(self.path).data["purpose_receipt"]["needs_review"]
        )
        with self.assertRaises(PermissionDenied):
            require_recording_purpose(self.recording.pk, "training")
        self.revision = prior.pk
        self.assertEqual(self.post(["training"]).status_code, 200)
        self.assertEqual(self.member.post(self.path + "withdraw/").status_code, 200)
        self.assertEqual(self.member.post(self.path + "withdraw/").status_code, 200)
        self.assertEqual(
            self.recording.purpose_events.filter(operation="withdraw").count(), 1
        )
        self.assertEqual(APIClient().get(self.path).status_code, 404)
        with self.assertRaises(PermissionDenied):
            require_recording_purpose(self.recording.pk, "training")

    def test_partial_withdrawal_preserves_paused_choice_without_enabling_it(self):
        response = self.post(["training", "research"])
        self.revision = response.data["revision"]
        with override_settings(RECORDING_OPTIONAL_PURPOSES=["research"]):
            response = self.post(["training"])
            self.assertEqual(response.data["selected"], ["training"])
            self.assertEqual(response.data["effective"], [])
            self.revision = response.data["revision"]
            self.revision = self.post([]).data["revision"]
            self.assertEqual(self.post(["training"]).status_code, 403)

    def test_legal_gate_and_delegated_speaker_never_acquire_extra_permissions(self):
        for purpose in ("commercial", "derivatives", "synthesis"):
            self.assertEqual(self.post([purpose]).status_code, 403)
        with override_settings(RECORDING_OPTIONAL_PURPOSES=[]):
            self.assertEqual(self.post(["research"]).status_code, 403)
        self.assertEqual(self.post(["training"]).status_code, 200)
        self.recording.status = Recording.Status.REJECTED
        self.recording.save()
        response = self.member.post(
            self.path + "resubmit/",
            {
                "original_gloss": "改录",
                "speaker_consent_source": "speaker_oral",
                "publication_consent": "public-display-v1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        receipt = self.member.get(self.path).data["purpose_receipt"]
        self.assertEqual(receipt["offered"], [])
        self.assertEqual(receipt["selected"], [])
        self.revision = receipt["revision"]
        self.assertEqual(self.post(["training"]).status_code, 403)
