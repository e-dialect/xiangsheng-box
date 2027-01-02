from django.contrib.auth.models import User
from unittest.mock import patch

from django.test import TestCase
from django.core.exceptions import ValidationError
from lexicon.models import RegisterSuggestion
from .register_review import review_suggestion
from django.urls import reverse
from rest_framework.test import APIClient

from lexicon.models import BookDisplay, ConceptProfile, DictionaryEdition, SourceRecord

from .models import (
    AdministrativePlace,
    Concept,
    CuratorGrant,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    WritingForm,
)
from .pronunciation_register import REGISTER_KEY, reading_register_annotations


class PronunciationRegisterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor = User.objects.create_user(
            "register-editor", is_staff=True, is_superuser=True
        )
        cls.owner = User.objects.create_user("register-owner")
        cls.scope = Dialect.objects.get(code="莆仙")
        cls.point = Dialect.objects.create(
            code="合成点",
            name="合成点",
            parent=cls.scope.children.get(code="莆田"),
        )
        cls.writing = "甲乙"
        cls.entry = Entry.objects.create(
            usage_dialect=cls.point,
            status="reviewed",
            visibility=True,
            created_by=cls.owner,
        )
        cls.sense = EntrySense.objects.create(
            entry=cls.entry, gloss="测试释义", status="reviewed"
        )
        EntryWriting.objects.create(
            entry=cls.entry,
            writing=WritingForm.objects.create(text=cls.writing),
            relation_type="primary",
        )
        concept = Concept.objects.create(code="register-example", label=cls.writing)
        ConceptProfile.objects.create(concept=concept, scope=cls.scope, public=True)
        EntrySenseConcept.objects.create(sense=cls.sense, concept=concept)
        cls.concept = concept
        place = AdministrativePlace.objects.create(
            code="register-place",
            name="合成乡",
            full_name="合成县合成乡",
            level=AdministrativePlace.Level.TOWN,
            coverage=cls.scope,
            longitude=0.5,
            latitude=0.25,
        )
        place.dialects.add(cls.point)
        cls.variant = PronunciationVariant.objects.create(
            entry=cls.entry, dialect=cls.point, ipa="a33 b33", status="reviewed"
        )
        cls.second = PronunciationVariant.objects.create(
            entry=cls.entry, dialect=cls.point, ipa="a33 c33", status="reviewed"
        )
        cls.proof = EvidenceRecord.objects.create(
            source_type="book",
            citation="只在后台保留的原证据",
            source_metadata={"unrelated": "original"},
        )
        cls.edition = DictionaryEdition.objects.create(
            scope=cls.scope,
            source="register-test",
            title="测试辞书",
            edition="first",
            checksum="test",
            public=True,
        )
        SourceRecord.objects.create(
            edition=cls.edition,
            evidence=cls.proof,
            entry=cls.entry,
            source_key="甲乙",
            locator="PDF 第 1 页",
            headword=cls.writing,
            kind="entry",
            raw={},
        )
        for variant in (cls.variant, cls.second):
            EvidenceLink.objects.create(
                evidence=cls.proof,
                pronunciation_variant=variant,
                relation_type="supports",
            )

    def path(self, variant=None):
        return f"/pronunciation-variants/{(variant or self.variant).pk}/"

    def data(self, labels=("colloquial", "literary")):
        return {
            "evidence_id": self.proof.pk,
            "writing": self.writing,
            "units": [
                {"character": character, "stratum": label}
                for character, label in zip(self.writing, labels)
            ],
        }

    def patch(self, value, *, variant=None, actor=None, **fields):
        client = APIClient()
        client.force_authenticate(actor or self.editor)
        return client.patch(
            self.path(variant), {"register_annotation": value, **fields}, format="json"
        )

    def test_variant_form_and_atlas_serialize_the_same_anonymous_reading(self):
        BookDisplay.objects.create(
            scope=self.scope, source=self.edition.source, anonymous=True
        )
        annotation = self.data()
        expected = {
            "writing": self.writing,
            "units": annotation["units"],
            "citation": "网友根据资料整理",
        }
        response = self.patch(annotation)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["register_annotation"], expected)

        detail = self.client.get(self.path()).json()
        self.assertEqual(detail["register_annotation"], expected)
        for path in ("/entries/", "/entries/suggestions/"):
            with self.subTest(path=path):
                data = self.client.get(path, {"q": self.writing}).json()
                rows = data if isinstance(data, list) else data["results"]
                card = next(row for row in rows if row["id"] == self.entry.pk)
                self.assertEqual(
                    {
                        item["id"]: item["register_annotation"]
                        for item in card["pronunciation_variants"]
                    },
                    {self.variant.pk: expected, self.second.pk: None},
                )
        forms = self.client.get("/lexicon/forms/", {"writing": self.writing})
        self.assertEqual(forms.status_code, 200, forms.content)
        pronunciations = forms.json()["results"][0]["pronunciations"]
        self.assertEqual(pronunciations[0]["register_annotation"], expected)
        self.assertIsNone(pronunciations[1]["register_annotation"])
        atlas = self.client.get(
            "/lexicon/atlas/", {"concept": self.concept.pk, "layer": "dialect"}
        )
        self.assertEqual(atlas.status_code, 200, atlas.content)
        self.assertEqual(
            atlas.json()["points"][0]["expressions"][0]["register_annotation"],
            expected,
        )

    def test_public_recording_card_uses_only_exact_reading_and_batches_marks(self):
        self.assertEqual(self.patch(self.data()).status_code, 200)
        clips = []
        for suffix in ("a", "b"):
            clip = Recording.objects.create(
                usage_dialect=self.point,
                recording_type="word",
                audio_url=f"https://example.test/{suffix}.mp3",
                status="published",
                visibility=True,
                publication_consent="public-display-v1",
            )
            RecordingEntryLink.objects.create(
                entry=self.entry,
                recording=clip,
                role="primary",
                is_current=True,
                status="accepted",
            )
            clips.append(clip)
        url = f"/recordings/{clips[0].pk}/"
        self.assertIsNone(self.client.get(url).json()["pronunciation"])
        self.second.status = "rejected"
        self.second.save(update_fields=["status"])
        expected = {"writing": self.writing, "units": self.data()["units"]}
        match = self.client.get(url).json()["pronunciation"]
        self.assertEqual(match["register_annotation"], expected)
        with patch(
            "guantou.v2_serializers.reading_register_annotations",
            wraps=reading_register_annotations,
        ) as marks:
            rows = self.client.get("/recordings/").json()["results"]
            self.assertEqual(len(rows), 2)
            self.assertEqual(marks.call_count, 1)
            for row in rows:
                self.assertEqual(row["pronunciation"]["register_annotation"], expected)
        self.variant.ipa = "a33 d33"
        self.variant.save(update_fields=["ipa"])
        self.assertNotIn(
            "register_annotation", self.client.get(url).json()["pronunciation"]
        )
        self.variant.reading_type = "literary"
        self.variant.save(update_fields=["reading_type"])
        self.assertEqual(
            self.client.get(url).json()["pronunciation"]["reading_type"], "literary"
        )

    def test_changes_are_append_only_and_scoped_to_one_variant(self):
        self.assertEqual(self.patch(self.data()).status_code, 200)
        self.assertEqual(
            self.patch(self.data((None, "literary")), variant=self.second).status_code,
            200,
        )
        self.assertEqual(self.patch(None).status_code, 200)
        values = reading_register_annotations([self.variant, self.second])
        self.assertNotIn(self.variant.pk, values)
        self.assertEqual(values[self.second.pk]["units"][0]["stratum"], None)
        self.proof.refresh_from_db()
        self.assertEqual(self.proof.source_metadata, {"unrelated": "original"})
        self.assertEqual(
            EvidenceRecord.objects.filter(
                **{f"source_metadata__{REGISTER_KEY}__isnull": False}
            ).count(),
            3,
        )

    def test_stale_or_disputed_evidence_and_unauthorized_edits_do_not_publish(self):
        self.assertEqual(self.patch(self.data(), actor=self.owner).status_code, 400)
        self.assertEqual(
            self.patch(self.data((None, None)), ipa="edited").status_code, 400
        )
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.ipa, "a33 b33")
        self.assertEqual(self.patch(self.data()).status_code, 200)
        self.variant.ipa = "a33 x33"
        self.variant.save(update_fields=["ipa"])
        self.assertEqual(reading_register_annotations([self.variant]), {})

        EvidenceLink.objects.create(
            evidence=self.proof,
            pronunciation_variant=self.variant,
            relation_type="disputes",
        )
        self.assertEqual(self.patch(self.data()).status_code, 400)

    def test_admin_editor_selects_proof_saves_and_withdraws_inside_regional_scope(self):
        region_editor = User.objects.create_user("register-region", is_staff=True)
        CuratorGrant.objects.create(
            user=region_editor, role=CuratorGrant.Role.REGIONAL, dialect=self.point
        )
        self.client.force_login(region_editor)
        url = reverse(
            "admin:guantou_pronunciationvariant_register_edit", args=(self.variant.pk,)
        )
        page = self.client.get(url)
        self.assertContains(page, "测试辞书")
        self.assertContains(page, "第 1 字 · 甲")
        snapshot = page.context["form"]["snapshot"].value()
        payload = {
            "snapshot": snapshot,
            "evidence_id": self.proof.pk,
            "stratum_0": "colloquial",
            "stratum_1": "literary",
        }
        self.assertRedirects(self.client.post(url, payload), url)
        self.assertEqual(
            reading_register_annotations([self.variant])[self.variant.pk]["units"],
            self.data()["units"],
        )
        self.assertContains(
            self.client.post(url, {"snapshot": snapshot, "intent": "withdraw"}),
            "刷新后重新核对",
        )
        snapshot = self.client.get(url).context["form"]["snapshot"].value()
        self.assertRedirects(
            self.client.post(url, {"snapshot": snapshot, "intent": "withdraw"}), url
        )
        self.assertEqual(reading_register_annotations([self.variant]), {})

        elsewhere = PronunciationVariant.objects.create(
            entry=self.entry, dialect=self.scope, ipa="x33", status="reviewed"
        )
        outside = reverse(
            "admin:guantou_pronunciationvariant_register_edit", args=(elsewhere.pk,)
        )
        self.assertEqual(self.client.get(outside).status_code, 404)

    def test_root_dictionary_single_supplies_first_page_exact_reading_only(self):
        support = Entry.objects.create(
            usage_dialect=self.scope, visibility=True, status="reviewed"
        )
        writing = WritingForm.objects.create(text="甲")
        for entry in (self.entry, support):
            entry.entry_writings.all().delete()
            EntryWriting.objects.create(
                entry=entry, writing=writing, relation_type="primary", status="reviewed"
            )
        book = PronunciationVariant.objects.create(
            entry=support,
            dialect=self.scope,
            reading_type="colloquial",
            status="reviewed",
            base_romanization="gia2",
            plan_romanization="gia2",
        )
        proof = EvidenceRecord.objects.create(source_type="book")
        SourceRecord.objects.create(
            edition=self.edition,
            entry=support,
            source_key="single",
            headword="甲",
            evidence=proof,
            kind="reading",
            raw={},
        )
        EvidenceLink.objects.create(
            evidence=proof, pronunciation_variant=book, relation_type="submitted"
        )
        self.variant.plan_romanization = "gia2"
        self.second.plan_romanization = "giaⁿ2"
        result = reading_register_annotations([self.variant, self.second])
        self.assertEqual(
            result[self.variant.pk]["units"],
            [{"character": "甲", "stratum": "colloquial"}],
        )
        self.assertNotIn(self.second.pk, result)
        self.assertEqual(self.variant.reading_type, "general")
        book.status = "disputed"
        book.save(update_fields=["status"])
        self.assertFalse(reading_register_annotations([self.variant]))

    def test_suggestion_private_scoped_review_and_per_character_publication(self):
        api = APIClient()
        api.force_authenticate(self.owner)
        path = self.path() + "register-suggestions/"
        payload = self.data()
        payload.pop("evidence_id")
        payload["reason"] = "私人建议，不出现在书证"
        result = api.post(path, payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(api.post(path, payload, format="json").status_code, 400)
        self.assertEqual(reading_register_annotations([self.variant]), {})
        review_id = result.data["id"]
        admin_url = reverse("admin:lexicon_registersuggestion_changelist")
        region_editor = User.objects.create_user("region-suggestions", is_staff=True)
        self.client.force_login(region_editor)
        self.assertEqual(self.client.get(admin_url).status_code, 403)
        CuratorGrant.objects.create(
            user=region_editor, role=CuratorGrant.Role.REGIONAL, dialect=self.point
        )
        self.assertContains(self.client.get(admin_url), "私人建议")
        response = self.client.post(
            admin_url, {"action": "approve", "_selected_action": [review_id]}
        )
        self.assertEqual(response.status_code, 302)
        suggestion = RegisterSuggestion.objects.get(pk=review_id)
        self.assertEqual(suggestion.reviewer, region_editor)
        self.assertEqual(suggestion.status, "accepted")
        current = reading_register_annotations([self.variant])[self.variant.pk]
        self.assertEqual(
            current,
            {
                "writing": self.writing,
                "units": payload["units"],
                "citation": "管理员核定",
            },
        )
        self.assertEqual(api.post(path, payload, format="json").status_code, 400)
        with self.assertRaises(ValidationError):
            review_suggestion(review_id, region_editor, True)

    def test_stale_suggestion_cannot_be_accepted(self):
        api = APIClient()
        api.force_authenticate(self.owner)
        payload = self.data()
        payload.pop("evidence_id")
        response = api.post(
            self.path() + "register-suggestions/", payload, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.variant.ipa = "x42 y33"
        self.variant.save()
        with self.assertRaises(ValidationError):
            review_suggestion(response.data["id"], self.editor, True)
        self.assertFalse(reading_register_annotations([self.variant]))
