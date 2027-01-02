from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import RequestFactory, override_settings
from rest_framework.test import APITestCase

from lexicon.credits import ANONYMOUS
from lexicon.models import BookDisplay, DictionaryEdition, SourceRecord
from lexicon.sources import DICTIONARY, SOURCES

from .models import (
    Dialect,
    Entry,
    EntrySense,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)


@override_settings(BOX_STATION_ROOTS={"pxm": "test-local"})
class SenseDetailTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.local = Dialect.objects.create(name="本地", code="test-local")
        cls.other = Dialect.objects.create(name="外地", code="test-other")
        cls.owner = User.objects.create_user("fixture-author")
        cls.entry = Entry.objects.create(
            usage_dialect=cls.local, created_by=cls.owner, status="reviewed"
        )
        cls.sense = EntrySense.objects.create(
            entry=cls.entry, gloss="行走。", status="reviewed", created_by=cls.owner
        )
        cls.reading = PronunciationVariant.objects.create(
            entry=cls.entry,
            dialect=cls.local,
            ipa="a",
            status="reviewed",
            created_by=cls.owner,
        )
        cls.path = f"/entries/{cls.entry.pk}/"

    def details(self, **headers):
        result = self.client.get(self.path, **headers)
        self.assertEqual(result.status_code, 200, result.data)
        return result.data["senses"]

    def claim(self, relation="submitted", **fields):
        proof = EvidenceRecord.objects.create(**fields)
        EvidenceLink.objects.create(
            evidence=proof, sense=self.sense, relation_type=relation
        )
        return proof

    def test_groups_are_distinct_and_no_profile_or_unrelated_text_is_copied(self):
        book = self.claim(
            source_type="book",
            citation="资料甲",
            original_gloss="本义",
            original_text="另一段原文",
            source_metadata={"notes": "私有说明"},
        )
        EvidenceLink.objects.create(
            evidence=book, sense=self.sense, relation_type="supports"
        )
        field = self.claim(
            "supports",
            source_type="oral",
            citation="原始署名",
            contributor=self.owner,
            original_text="当地口述",
        )
        EvidenceLink.objects.create(
            evidence=field, sense=self.sense, relation_type="disputes"
        )
        unrelated = EvidenceRecord.objects.create(
            source_type="book", original_text="词条级"
        )
        EvidenceLink.objects.create(evidence=unrelated, entry=self.entry)
        row = self.details()[0]
        self.assertIsNone(row["bound_pronunciation_id"])
        self.assertEqual(
            row["evidence_summary"],
            {
                "support_count": 1,
                "dispute_count": 1,
                "supports": [
                    {
                        "id": book.pk,
                        "source_type": "book",
                        "citation": "资料甲",
                        "original_text": "本义",
                        "original_writing": "",
                        "contributor_label": None,
                    }
                ],
                "disputes": [
                    {
                        "id": field.pk,
                        "source_type": "oral",
                        "citation": "",
                        "original_text": "当地口述",
                        "original_writing": "",
                        "contributor_label": None,
                    }
                ],
            },
        )
        self.assertEqual(row["gloss"], self.sense.gloss)
        book.refresh_from_db()
        self.assertEqual(book.original_text, "另一段原文")

    def test_numbered_public_book_shows_only_matching_excerpt_and_masked_credit(self):
        second = EntrySense.objects.create(
            entry=self.entry, gloss="跑步。", sense_number=2, status="reviewed"
        )
        proof = self.claim(
            source_type="book",
            original_gloss="①行走。②跑步。",
            citation="资料原版",
            source_metadata={"dictionary_source": DICTIONARY},
        )
        EvidenceLink.objects.create(evidence=proof, sense=second)
        edition = DictionaryEdition.objects.create(
            source=DICTIONARY,
            title=SOURCES[DICTIONARY],
            edition="fixture",
            scope=self.local,
        )
        SourceRecord.objects.create(
            edition=edition,
            source_key="row1",
            locator="PDF 第12页",
            kind="entry",
            headword="走",
            raw={"private": "内部注记"},
            entry=self.entry,
            evidence=proof,
        )
        self.assertEqual(self.details()[0]["evidence_summary"]["support_count"], 0)
        edition.public = True
        edition.save()
        rows = [row["evidence_summary"]["supports"][0] for row in self.details()]
        self.assertEqual([r["original_text"] for r in rows], ["行走。", "跑步。"])
        self.assertEqual(rows[0]["citation"], f"{SOURCES[DICTIONARY]} · 第12页")
        BookDisplay.objects.create(scope=self.local, source=DICTIONARY, anonymous=True)
        self.assertEqual(
            self.details()[0]["evidence_summary"]["supports"][0]["citation"], ANONYMOUS
        )
        edition.scope = self.other
        edition.save()
        self.assertEqual(
            self.details(HTTP_X_BOX_STATION="pxm")[0]["evidence_summary"][
                "support_count"
            ],
            0,
        )

    def test_legacy_claim_cannot_reprint_the_next_reviewed_meaning(self):
        self.sense.gloss = "行走"
        self.sense.examples = ["慢～（慢慢走）"]
        self.sense.save()
        second = EntrySense.objects.create(
            entry=self.entry, sense_number=2, gloss="跑。", status="reviewed"
        )
        self.claim(source_type="legacy", original_gloss="①行走：慢～（慢慢走）②跑。")
        by_id = {row["id"]: row["evidence_summary"] for row in self.details()}
        self.assertEqual(by_id[self.sense.pk]["supports"][0]["original_text"], "行走")
        self.assertEqual(by_id[second.pk]["support_count"], 0)
        second.gloss = "后来的解释。"
        second.save()
        self.assertEqual(self.details()[0]["evidence_summary"]["support_count"], 0)

    def test_legacy_ascii_colon_does_not_attach_a_whole_source_to_a_sense(self):
        self.sense.gloss = "玩具"
        self.sense.examples = ["纸～"]
        self.sense.save()
        second = EntrySense.objects.create(
            entry=self.entry, sense_number=2, gloss="车架。", status="reviewed"
        )
        proof = self.claim(source_type="legacy", original_gloss="①玩具:纸～②车架。")
        EvidenceLink.objects.create(evidence=proof, sense=second)
        by_id = {row["id"]: row["evidence_summary"] for row in self.details()}
        self.assertEqual(by_id[self.sense.pk]["support_count"], 0)
        self.assertEqual(by_id[second.pk]["support_count"], 0)
        # A certified full-width separator with the same reviewed text still
        # exposes the correct sense-specific excerpts rather than the whole.
        certified = self.claim(
            source_type="legacy", original_gloss="①玩具：纸～②车架。"
        )
        EvidenceLink.objects.create(evidence=certified, sense=second)
        by_id = {row["id"]: row["evidence_summary"] for row in self.details()}
        self.assertEqual(by_id[self.sense.pk]["support_count"], 1)
        self.assertEqual(by_id[second.pk]["support_count"], 1)
        self.assertEqual(by_id[self.sense.pk]["supports"][0]["original_text"], "玩具")
        self.assertEqual(by_id[second.pk]["supports"][0]["original_text"], "车架。")

    def test_skip_hidden_claims_even_for_owner(self):
        hidden = Entry.objects.create(visibility=False, created_by=self.owner)
        recording = Recording.objects.create(
            recorder=self.owner,
            usage_dialect=self.local,
            status="withdrawn",
            visibility=False,
        )
        link = RecordingEntryLink.objects.create(entry=self.entry, recording=recording)
        for target in (
            {"entry": hidden},
            {"recording": recording},
            {"recording_entry_link": link},
        ):
            proof = self.claim(original_text="内部依据", source_type="fieldwork")
            EvidenceLink.objects.create(evidence=proof, **target)
        self.claim(
            source_type="legacy",
            source_metadata={"table": "word_pronunciation"},
            original_text="旧录音",
            citation="私有地址",
        )
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.details()[0]["evidence_summary"]["support_count"], 0)
        self.claim(source_type="oral", original_gloss="公开释义")
        self.entry.visibility = False
        self.entry.save()
        self.assertEqual(self.details()[0]["evidence_summary"]["support_count"], 0)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.path).status_code, 404)

    def test_admin_binding_is_scoped_read_only_in_api_and_nullable_on_delete(self):
        form_admin = admin.site.get_model_admin(EntrySense)
        request = RequestFactory().get("/")
        request.user = User.objects.create_superuser("fixture-admin")
        form = form_admin.get_form(request, self.sense)
        values = {
            "entry": self.entry.pk,
            "sense_number": 1,
            "gloss": "行走。",
            "status": "reviewed",
            "bound_pronunciation": self.reading.pk,
        }
        bound = form(values, instance=self.sense)
        self.assertTrue(bound.is_valid(), bound.errors)
        bound.save()
        self.assertEqual(self.details()[0]["bound_pronunciation_id"], self.reading.pk)
        request.station_scope_ids = {self.local.pk}
        self.assertNotIn(
            "bound_pronunciation", form_admin.get_form(request, self.sense).base_fields
        )
        self.client.force_authenticate(request.user)
        result = self.client.patch(
            f"/entry-senses/{self.sense.pk}/",
            {"bound_pronunciation_id": None, "usage_note": "本地"},
            format="json",
        )
        self.assertEqual(result.status_code, 200, result.data)
        self.reading.dialect = self.other
        self.reading.save()
        self.assertIsNone(
            self.details(HTTP_X_BOX_STATION="pxm")[0]["bound_pronunciation_id"]
        )
        self.assertEqual(self.details()[0]["bound_pronunciation_id"], self.reading.pk)
        self.reading.status = "rejected"
        self.reading.save()
        self.assertIsNone(self.details()[0]["bound_pronunciation_id"])
        self.reading.delete()
        self.sense.refresh_from_db()
        self.assertIsNone(self.sense.bound_pronunciation_id)

    def test_binding_must_stay_on_the_same_entry(self):
        other = Entry.objects.create(
            status="reviewed", usage_dialect=self.local, created_by=self.owner
        )
        self.sense.bound_pronunciation = self.reading
        self.sense.save()
        self.client.force_authenticate(self.owner)
        for path in (
            f"/entry-senses/{self.sense.pk}/",
            f"/pronunciation-variants/{self.reading.pk}/",
        ):
            result = self.client.patch(path, {"entry_id": other.pk}, format="json")
            self.assertEqual(result.status_code, 400, result.data)
        self.sense.entry = other
        with self.assertRaises(ValidationError):
            self.sense.full_clean()
        self.reading.entry = other
        with self.assertRaises(ValidationError):
            self.reading.full_clean()

    def test_example_ids_require_explicit_current_public_links_and_available_audio(
        self,
    ):
        def sample(*, sense=self.sense, accepted=True, current=True, **values):
            fields = dict(
                usage_dialect=self.local,
                visibility=True,
                status="published",
                recording_type="example",
                publication_consent="public-display-v1",
                audio_url="https://example.test/synthetic.wav",
                recorder=self.owner,
            )
            recording = Recording.objects.create(**{**fields, **values})
            RecordingEntryLink.objects.create(
                entry=self.entry,
                sense=sense,
                recording=recording,
                is_current=current,
                status="accepted" if accepted else "suggested",
            )
            return recording

        other = EntrySense.objects.create(
            entry=self.entry, status="reviewed", sense_number=2, gloss="奔跑"
        )
        valid = sample()
        elsewhere = sample(usage_dialect=self.other)
        second = sample(sense=other)
        sample(sense=None)
        sample(publication_consent="")
        sample(visibility=False)
        sample(accepted=False)
        sample(current=False)
        sample(audio_url="")
        sample(audio_url="https://")
        sample(recording_type="phrase")
        sample(status="withdrawn")
        self.client.force_authenticate(self.owner)
        first, following = self.details()
        self.assertEqual(
            first["public_example_recording_ids"], [valid.pk, elsewhere.pk]
        )
        self.assertEqual(following["public_example_recording_ids"], [second.pk])
        self.client.force_authenticate(None)

        def local_ids():
            return self.details(HTTP_X_BOX_STATION="pxm")[0][
                "public_example_recording_ids"
            ]

        self.assertEqual(local_ids(), [valid.pk])
        self.assertEqual(
            self.client.get(
                "/recordings/playable/",
                {"ids": f"{valid.pk},{elsewhere.pk}"},
                HTTP_X_BOX_STATION="pxm",
            ).data["ids"],
            [valid.pk],
        )
        self.sense.status = "disputed"
        self.sense.save()
        self.assertEqual(local_ids(), [])
        self.sense.status = "reviewed"
        self.sense.save()
        valid.status = "withdrawn"
        valid.save()
        self.assertEqual(local_ids(), [])
        self.assertEqual(
            self.client.get("/recordings/playable/", {"ids": valid.pk}).data["ids"], []
        )
