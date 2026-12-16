from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from guantou.models import (
    AdministrativePlace,
    Concept,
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
    RecordingLocation,
    WritingForm,
)

from .models import ConceptProfile, DictionaryEdition, ExpressionSource, SourceRecord


class AtlasTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.root = Dialect.objects.get(code="莆仙", parent__code="闽")
        self.putian = Dialect.objects.get(code="莆田", parent=self.root)
        self.city = Dialect.objects.create(name="合成点", code="合成点", parent=self.putian)
        self.xianyou = Dialect.objects.get(code="仙游", parent=self.root)
        self.other = Dialect.objects.create(code="atlas-other", name="其他方言")
        self.place = self.make_place("atlas-city", self.root, [self.putian, self.city])
        self.collecting = self.make_place("atlas-away", self.root, [self.xianyou])
        self.foreign = self.make_place("atlas-other", self.other, [self.other])
        self.concept = Concept.objects.create(code="atlas-concept", label="合成词义")
        ConceptProfile.objects.create(
            concept=self.concept, scope=self.root, public=True
        )

    def make_place(self, code, coverage, dialects=(), **extra):
        place = AdministrativePlace.objects.create(
            code=code,
            name=code,
            full_name=f"行政地名 {code}",
            level="town",
            longitude=0.7,
            latitude=0.2,
            coverage=coverage,
            source="internal source path must stay private",
            **extra,
        )
        place.dialects.set(dialects)
        return place

    def entry(
        self,
        dialect=None,
        *,
        concept=True,
        visible=True,
        status="reviewed",
        gloss="合成词义",
        writing="合成词形",
    ):
        entry = Entry.objects.create(
            usage_dialect=dialect or self.root,
            visibility=visible,
            status=status,
        )
        sense = EntrySense.objects.create(entry=entry, gloss=gloss, status="reviewed")
        form = WritingForm.objects.create(text=writing, normalized_text=writing)
        EntryWriting.objects.create(
            entry=entry, writing=form, status="reviewed", relation_type="primary"
        )
        if concept:
            EntrySenseConcept.objects.create(
                sense=sense, concept=self.concept, relation_type="exact"
            )
        return entry, sense

    def audio(
        self,
        entry=None,
        sense=None,
        *,
        dialect=None,
        place=None,
        status="published",
        visible=True,
        consent="public-display-v1",
        current=True,
        link_status="accepted",
    ):
        recording = Recording.objects.create(
            usage_dialect=dialect or self.city,
            recorded_place=place,
            audio_url="https://example.test/audio.mp3",
            status=status,
            visibility=visible,
            publication_consent=consent,
        )
        if entry:
            RecordingEntryLink.objects.create(
                entry=entry,
                sense=sense,
                recording=recording,
                is_current=current,
                status=link_status,
            )
        return recording

    def result(self, *, concept=True, layer="dialect", **query):
        params = {"layer": layer, **query}
        if concept:
            params["concept"] = self.concept.pk
        response = self.client.get("/lexicon/atlas/", params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_exact_mapping_deduplicates_entries_without_guessing_a_root_default(self):
        placed, _ = self.entry(self.putian)
        broad, _ = self.entry(self.root)
        PronunciationVariant.objects.create(
            entry=placed, dialect=self.city, ipa="a", status="reviewed"
        )
        PronunciationVariant.objects.create(
            entry=broad, dialect=self.city, ipa="b", status="draft"
        )
        result = self.result()
        self.assertEqual(len(result["points"]), 1)
        point = result["points"][0]
        self.assertEqual(point["id"], self.place.pk)
        self.assertEqual(point["entry_ids"], [placed.pk])
        self.assertEqual(point["entry_count"], 1)
        self.assertEqual(result["unplaced_entry_ids"], [broad.pk])
        self.assertNotIn("source", point)
        self.assertIn("basemap", result)
        self.assertIn("attribution", result)

    def test_reviewed_reading_can_place_a_broad_entry_without_rewriting_it(self):
        entry, _ = self.entry(self.root)
        PronunciationVariant.objects.create(
            entry=entry, dialect=self.city, ipa="a", status="reviewed"
        )
        result = self.result()
        self.assertEqual(result["points"][0]["entry_ids"], [entry.pk])
        entry.refresh_from_db()
        self.assertEqual(entry.usage_dialect_id, self.root.pk)

    def test_broad_entry_with_two_explicit_accents_appears_at_both_points(self):
        entry, _ = self.entry(self.root, writing="样本甲", gloss="样本甲")
        for dialect in (self.putian, self.xianyou):
            PronunciationVariant.objects.create(
                entry=entry, dialect=dialect, ipa="fixture", status="reviewed"
            )
        result = self.result()
        self.assertEqual(
            {point["id"] for point in result["points"]},
            {self.place.pk, self.collecting.pk},
        )
        self.assertTrue(
            all(point["entry_ids"] == [entry.pk] for point in result["points"])
        )
        self.assertEqual(result["unplaced_entry_ids"], [])

    def test_concept_recordings_require_correct_sense_and_actual_administrative_place(
        self,
    ):
        entry, moon = self.entry(self.city)
        month = EntrySense.objects.create(
            entry=entry, sense_number=2, gloss="月份", status="reviewed"
        )
        good = self.audio(entry, moon, place=self.collecting)
        self.audio(entry, month, place=self.collecting)
        self.audio(entry, None, place=self.collecting)
        self.audio(entry, moon, place=self.collecting, current=False)
        self.audio(entry, moon, place=self.collecting, link_status="suggested")
        self.audio(
            entry, moon, place=self.collecting, status="withdrawn", visible=False
        )
        self.audio(entry, moon, place=self.collecting, consent="")
        result = self.result(layer="recording")
        self.assertEqual(len(result["points"]), 1)
        point = result["points"][0]
        self.assertEqual(point["id"], self.collecting.pk)
        self.assertEqual(point["recording_ids"], [good.pk])
        self.assertEqual(point["entry_count"], 1)
        # The collection location's representative accent is not the clip's accent.
        self.assertEqual([d["id"] for d in point["dialects"]], [self.city.pk])
        dialect_result = self.result()
        self.assertEqual(dialect_result["points"][0]["id"], self.place.pk)

    def test_concept_keeps_unplaced_entry_ids_unique_across_matching_senses(self):
        entry, _ = self.entry(self.root)
        sense = EntrySense.objects.create(
            entry=entry, sense_number=2, gloss="月球", status="reviewed"
        )
        EntrySenseConcept.objects.create(
            sense=sense, concept=self.concept, relation_type="exact"
        )
        result = self.result()
        self.assertEqual(result["unplaced_entry_ids"], [entry.pk])
        self.assertEqual(result["unplaced_entry_count"], 1)

    def test_related_concepts_and_cross_entry_sense_links_do_not_prove_identity(self):
        first, first_sense = self.entry(self.city)
        second, _ = self.entry(self.city)
        related, related_sense = self.entry(self.city, concept=False)
        EntrySenseConcept.objects.create(
            sense=related_sense, concept=self.concept, relation_type="related"
        )
        self.audio(second, first_sense, place=self.collecting)
        result = self.result()
        self.assertEqual(result["points"][0]["entry_ids"], [first.pk, second.pk])
        self.assertEqual(result["points"][0]["recording_count"], 0)
        self.assertNotIn(related.pk, result["points"][0]["entry_ids"])

    def test_missing_collection_place_never_uses_the_accent_representative_point(self):
        entry, sense = self.entry(self.city)
        recording = self.audio(entry, sense)
        self.assertEqual(self.result()["points"][0]["recording_ids"], [recording.pk])
        result = self.result(layer="recording")
        self.assertEqual(result["points"], [])
        self.assertEqual(result["unplaced_entry_ids"], [entry.pk])

    def test_unsplit_numbered_legacy_meanings_do_not_make_audio_monosemous(self):
        entry, sense = self.entry(self.city, gloss="①合成词义。②月份。")
        self.audio(entry, place=self.collecting)
        self.audio(entry, sense, place=self.collecting)
        point = self.result()["points"][0]
        self.assertEqual(point["entry_ids"], [entry.pk])
        self.assertEqual(point["recording_count"], 0)

    def test_overview_caps_details_but_concept_ids_are_complete(self):
        entries = [self.entry(self.city)[0] for _ in range(6)]
        for entry in entries:
            self.audio(entry, place=self.collecting)
        overview = self.result(concept=False)
        point = overview["points"][0]
        self.assertEqual(point["entry_count"], 6)
        self.assertEqual(point["recording_count"], 6)
        for field in ("entry_ids", "recording_ids", "entries", "recordings"):
            self.assertEqual(len(point[field]), 3)
        detailed = self.result()["points"][0]
        self.assertEqual(detailed["entry_ids"], [entry.pk for entry in entries])
        self.assertEqual(len(detailed["recording_ids"]), 6)
        self.assertEqual(len(detailed["entries"]), 3)

    def test_large_overview_pass_still_excludes_private_and_unreviewed_entries(self):
        entries = Entry.objects.bulk_create(
            [
                Entry(usage_dialect=self.city, status="reviewed", visibility=True)
                for _ in range(501)
            ]
        )
        EntrySense.objects.bulk_create(
            [
                EntrySense(entry=entry, gloss="合成词义", status="reviewed")
                for entry in entries
            ]
        )
        hidden, _ = self.entry(self.root, visible=False, concept=False)
        draft, _ = self.entry(self.root, status="draft", concept=False)
        PronunciationVariant.objects.bulk_create(
            [
                PronunciationVariant(
                    entry=entry, dialect=self.xianyou, ipa="private", status="reviewed"
                )
                for entry in (hidden, draft)
            ]
        )
        with CaptureQueriesContext(connection) as queries:
            result = self.result(concept=False)
        self.assertLess(len(queries), 25)
        self.assertEqual([point["id"] for point in result["points"]], [self.place.pk])
        self.assertEqual(result["points"][0]["entry_count"], 501)
        self.assertEqual(len(result["points"][0]["entry_ids"]), 3)

    def test_withdrawn_source_draft_and_hidden_entries_do_not_leak_counts(self):
        visible, sense = self.entry(self.city)
        self.entry(self.city, visible=False)
        self.entry(self.city, status="draft", concept=False)
        edition = DictionaryEdition.objects.create(
            source="atlas-book",
            title="测试书",
            edition="test",
            checksum="0" * 64,
            scope=self.root,
            public=True,
        )
        record = SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            locator="第1页",
            headword="合成词形",
            raw={},
            entry=visible,
            evidence=EvidenceRecord.objects.create(original_gloss="合成词义"),
        )
        link = EntrySenseConcept.objects.get(sense=sense, concept=self.concept)
        ExpressionSource.objects.create(link=link, record=record)
        self.assertEqual(self.result(concept=False)["points"][0]["entry_count"], 1)
        edition.public = False
        edition.save()
        self.assertEqual(self.result(concept=False)["points"], [])
        self.assertEqual(
            self.client.get(
                "/lexicon/atlas/", {"concept": self.concept.pk}
            ).status_code,
            404,
        )

    def test_station_directory_and_explicit_dialect_filter_cannot_widen_scope(self):
        self.make_place("atlas-no-coverage", None)
        self.make_place("atlas-inactive", self.root, is_active=False)
        response = self.client.get("/lexicon/places/", HTTP_X_BOX_STATION="pxm")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {p["id"] for p in response.json()["results"]},
            {self.place.pk, self.collecting.pk},
        )
        self.entry(self.city)
        self.entry(self.other)
        response = self.client.get(
            "/lexicon/atlas/", {"dialect_id": self.other.pk}, HTTP_X_BOX_STATION="pxm"
        )
        self.assertEqual(response.status_code, 404)
        result = self.result(dialect_id=self.city.pk)
        self.assertEqual([p["id"] for p in result["points"]], [self.place.pk])
        self.assertEqual(result["unplaced_entry_ids"], [])

    def test_private_device_locations_are_never_queried_or_serialized(self):
        entry, sense = self.entry(self.city)
        recording = self.audio(entry, sense, place=self.collecting)
        owner = User.objects.create_user(username="atlas-location-owner")
        RecordingLocation.objects.create(
            recording=recording, owner=owner, ciphertext=b"encrypted exact coordinate"
        )
        with CaptureQueriesContext(connection) as queries:
            result = self.result(layer="recording")
        self.assertLess(len(queries), 25)
        self.assertTrue(
            all(
                "guantou_recordinglocation" not in q["sql"]
                and "guantou_locationaccess" not in q["sql"]
                for q in queries
            )
        )
        self.assertEqual(result["points"][0]["longitude"], self.collecting.longitude)
        payload = str(result)
        self.assertNotIn("ciphertext", payload)
        self.assertNotIn("audio_url", payload)
        self.assertNotIn("private_observation", payload)

    def test_public_legacy_recordings_survive_unreviewed_words_without_exposing_them(
        self,
    ):
        entry, sense = self.entry(
            self.city, status="draft", concept=False, writing="未审旧词"
        )
        sense.status = "draft"
        sense.save()
        recording = self.audio(entry, place=self.collecting, consent="")
        recording.metadata = {
            "legacy": {
                "system": "hinghwa-dict-backend",
                "table": "word_pronunciation",
                "id": 7,
            }
        }
        recording.save()
        evidence = EvidenceRecord.objects.create(
            source_type="legacy",
            source_metadata={
                "system": "hinghwa-dict-backend",
                "table": "word_pronunciation",
                "id": 7,
                "visibility": True,
            },
        )
        EvidenceLink.objects.create(recording=recording, evidence=evidence)
        for layer, place in (("dialect", self.place), ("recording", self.collecting)):
            point = self.result(concept=False, layer=layer)["points"][0]
            self.assertEqual(point["id"], place.pk)
            self.assertEqual(point["entry_count"], 0)
            self.assertEqual(point["entries"], [])
            self.assertEqual(point["recording_ids"], [recording.pk])
            self.assertEqual(point["recordings"][0]["label"], f"录音 {recording.pk}")
        # A historical editorial link alone does not approve its draft meaning.
        link = EntrySenseConcept.objects.create(
            sense=sense, concept=self.concept, relation_type="exact"
        )
        self.assertEqual(
            self.client.get(
                "/lexicon/atlas/", {"concept": self.concept.pk}
            ).status_code,
            404,
        )
        entry.summary = sense.gloss
        entry.save()
        edition = DictionaryEdition.objects.create(
            source="hinghwa-legacy",
            title="兴化语记旧词条",
            edition="test",
            checksum="1" * 64,
            scope=self.root,
            public=True,
        )
        record = SourceRecord.objects.create(
            edition=edition,
            source_key="7",
            locator="word_word #7",
            kind=SourceRecord.Kind.ENTRY,
            headword="未审旧词",
            raw={},
            entry=entry,
            owns_entry=False,
            evidence=EvidenceRecord.objects.create(original_gloss=sense.gloss),
        )
        ExpressionSource.objects.create(link=link, record=record)
        result = self.result()
        self.assertEqual(result["points"][0]["entry_ids"], [entry.pk])
        self.assertEqual(result["points"][0]["recording_ids"], [recording.pk])
        # Forged metadata without the matching immutable legacy evidence fails.
        recording.metadata["legacy"]["id"] = 8
        recording.save()
        self.assertEqual(self.result(concept=False)["points"], [])
        sense.gloss = "变动后的释义"
        sense.save()
        self.assertEqual(
            self.client.get(
                "/lexicon/atlas/", {"concept": self.concept.pk}
            ).status_code,
            404,
        )

    def test_bad_queries_return_400_and_missing_points_do_not_fall_back(self):
        self.entry(self.root)
        for query in (
            {"layer": "gps"},
            {"concept": "bad"},
            {"dialect_id": "bad"},
            {"dialect_scope": "bad"},
        ):
            self.assertEqual(self.client.get("/lexicon/atlas/", query).status_code, 400)
        result = self.result(layer="recording")
        self.assertEqual(result["points"], [])
        self.assertEqual(result["unplaced_entry_count"], 1)
