from django.contrib.auth.models import User
from django.test import override_settings
from inbox.models import Notification
from lexicon.models import RegisterSuggestion
from rest_framework.test import APIClient, APITestCase
from siteconfig.models import ProductProfile, StationRule

from .models import (
    CurationAction,
    CuratorGrant,
    Dialect,
    Entry,
    EntrySuggestion,
    EntryWriting,
    PronunciationVariant,
)
from .orthography import shared_form
from .pronunciation_register import reading_register_annotations


class MobileSuggestionTests(APITestCase):
    def setUp(self):
        self.reader = User.objects.create_user("mobile-reader")
        self.reviewer = User.objects.create_user("mobile-reviewer")
        self.root = Dialect.objects.create(name="测试片", code="mobile")
        self.point = Dialect.objects.create(
            name="测试点", code="point", parent=self.root
        )
        self.other = Dialect.objects.create(name="另一片", code="elsewhere")
        CuratorGrant.objects.create(
            user=self.reviewer, role=CuratorGrant.Role.REGIONAL, dialect=self.root
        )
        self.entry = Entry.objects.create(
            summary="走路", usage_dialect=self.point, status="reviewed"
        )
        self.primary = EntryWriting.objects.create(
            entry=self.entry,
            writing=shared_form("行路"),
            relation_type="primary",
            status="reviewed",
        )
        self.path = f"/entries/{self.entry.pk}/suggestions/"
        self.payload = {
            "dialect_id": self.point.pk,
            "field": "summary",
            "entry_version": self.entry.updated_at.isoformat(),
            "original_value": "走路",
            "proposed_value": "步行",
            "source": "本人日常用语",
            "explanation": "补充释义",
        }
        self.client.force_authenticate(self.reader)
        self.mobile = APIClient()
        self.mobile.force_authenticate(self.reviewer)

    def submit(self, **changes):
        result = self.client.post(self.path, {**self.payload, **changes}, format="json")
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(result.data["status"], "pending")
        return result.data["id"]

    def queue(self, kind):
        result = self.mobile.get("/curation/suggestions/", {"kind": kind})
        self.assertEqual(result.status_code, 200, result.content)
        return [item["id"] for item in result.data["results"]]

    def review(self, pk, kind="entry", status="accepted", reason="核对意见"):
        return self.mobile.post(
            f"/curation/suggestions/{kind}/{pk}/",
            {"status": status, "reason": reason},
            format="json",
        )

    def assert_receipt(self, status):
        action = CurationAction.objects.get(actor=self.reviewer)
        self.assertNotIn("核对意见", action.reason)
        self.assertEqual(action.after_snapshot["suggestion_status"], status)
        notice = Notification.objects.get(verb="curation.review")
        self.assertFalse(notice.public)
        self.assertEqual(notice.recipient, self.reader)
        self.assertEqual(notice.metadata["status"], status)
        self.assertEqual(notice.metadata["reason"], "核对意见")

    @override_settings(
        BOX_STATION_HOSTS={"testserver": "local"},
        BOX_STATION_ROOTS={"local": "mobile"},
    )
    def test_local_station_guards_dialect_and_ancestor_switch(self):
        self.assertIn(
            self.client.post(
                self.path, {**self.payload, "dialect_id": self.other.pk}, format="json"
            ).status_code,
            (400, 403, 404),
        )
        profile, _ = ProductProfile.objects.get_or_create(key="local")
        rule = StationRule.objects.create(
            profile=profile,
            dialect=self.root,
            platform="h5",
            action="correction",
            enabled=False,
        )
        self.assertEqual(
            self.client.post(self.path, self.payload, format="json").status_code, 403
        )
        self.assertFalse(EntrySuggestion.objects.exists())
        rule.delete()
        self.submit()

    def test_private_receipt_duplicate_and_single_review(self):
        self.assertIn(APIClient().get(self.path).status_code, (401, 403))
        pk = self.submit()
        self.assertEqual(
            self.client.post(self.path, self.payload, format="json").status_code, 400
        )
        self.assertEqual(self.queue("entry"), [pk])
        self.assertIn(
            self.client.post(
                f"/curation/suggestions/entry/{pk}/",
                {"status": "accepted", "reason": "尝试自审"},
                format="json",
            ).status_code,
            (403, 404),
        )
        self.assertEqual(self.review(pk, reason=" ").status_code, 400)
        self.assertEqual(self.review(pk).status_code, 200)
        self.assertEqual(self.review(pk).status_code, 409)
        self.assertEqual(self.queue("entry"), [])
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, "步行")
        self.assert_receipt("accepted")
        self.assertEqual(self.mobile.get(self.path).data["results"], [])
        receipt = self.client.get(self.path).data["results"][0]
        self.assertEqual(receipt["id"], pk)
        self.assertEqual(receipt["review_reason"], "核对意见")
        self.assertEqual(receipt["status"], "accepted")

    def test_region_must_cover_both_target_and_suggestion(self):
        pk = self.submit()
        EntrySuggestion.objects.filter(pk=pk).update(dialect=self.other)
        self.assertEqual(self.queue("entry"), [])
        self.assertIn(self.review(pk).status_code, (403, 404))
        EntrySuggestion.objects.filter(pk=pk).update(dialect=self.point)
        Entry.objects.filter(pk=self.entry.pk).update(usage_dialect=self.other)
        self.assertEqual(self.queue("entry"), [])
        self.assertIn(self.review(pk).status_code, (403, 404))
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_timestamp_change_blocks_acceptance_but_allows_return(self):
        pk = self.submit()
        self.entry.identity_note = "已核对词义"
        self.entry.save()
        self.assertEqual(self.review(pk).status_code, 409)
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.review(pk, status="returned").status_code, 200)
        self.assert_receipt("returned")
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, "走路")

    def test_writing_changed_without_advancing_entry_timestamp(self):
        pk = self.submit(field="writing", original_value="行路", proposed_value="行走")
        self.primary.writing = shared_form("走路")
        self.primary.save(update_fields=["writing"])
        self.assertEqual(self.review(pk).status_code, 409)
        self.assertEqual(EntrySuggestion.objects.get(pk=pk).status, "pending")

    def test_writing_acceptance_keeps_shared_spelling_intact(self):
        pk = self.submit(field="writing", original_value="行路", proposed_value="行走")
        old = self.primary.writing
        self.assertEqual(self.review(pk).status_code, 200)
        old.refresh_from_db()
        self.assertEqual(old.text, "行路")
        current = (
            self.entry.entry_writings.filter(is_current=True, relation_type="primary")
            .exclude(status="rejected")
            .get()
        )
        self.assertEqual(current.writing.text, "行走")
        self.assertEqual(current.status, "reviewed")

    def register_suggestion(self):
        self.variant = PronunciationVariant.objects.create(
            entry=self.entry, dialect=self.point, ipa="a33 b33", status="reviewed"
        )
        result = self.client.post(
            f"/pronunciation-variants/{self.variant.pk}/register-suggestions/",
            {
                "writing": "行路",
                "units": [
                    {"character": "行", "stratum": "colloquial"},
                    {"character": "路", "stratum": "literary"},
                ],
                "reason": "私人说明",
            },
            format="json",
        )
        self.assertEqual(result.status_code, 201, result.content)
        return result.data["id"]

    def test_regional_non_staff_can_review_register(self):
        pk = self.register_suggestion()
        self.assertEqual(self.queue("register"), [pk])
        self.assertEqual(self.review(pk, "register").status_code, 200)
        self.assertEqual(self.review(pk, "register").status_code, 409)
        self.assert_receipt("accepted")
        row = RegisterSuggestion.objects.get(pk=pk)
        self.assertEqual(row.reviewer, self.reviewer)
        public = reading_register_annotations([self.variant])[self.variant.pk]
        self.assertEqual(public["units"], row.units)
        self.assertNotIn("私人说明", str(public))

    def test_register_reading_snapshot_prevents_stale_acceptance(self):
        pk = self.register_suggestion()
        self.variant.ipa = "a33 c33"
        self.variant.save(update_fields=["ipa"])
        self.assertEqual(self.review(pk, "register").status_code, 409)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.review(pk, "register", "returned").status_code, 200)
        self.assert_receipt("returned")
        self.assertEqual(reading_register_annotations([self.variant]), {})

    def test_register_scope_cannot_be_bypassed_by_guessing_id(self):
        pk = self.register_suggestion()
        PronunciationVariant.objects.filter(pk=self.variant.pk).update(
            dialect=self.other
        )
        self.assertEqual(self.queue("register"), [])
        self.assertIn(self.review(pk, "register", "returned").status_code, (403, 404))
        self.assertEqual(RegisterSuggestion.objects.get(pk=pk).status, "pending")
        self.assertFalse(Notification.objects.exists())
