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
        self.city = Dialect.objects.create(
            name="合成点", code="合成点", parent=self.putian
        )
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

    def test_playable_is_public_station_scoped_and_bounded(self):
        path = "/recordings/playable/"
        first = self.audio()
        second = self.audio()
        other = self.audio(dialect=self.other)
        missing = self.audio()
        Recording.objects.filter(pk=missing.pk).update(audio_url="null")
        rows = [
            second,
            other,
            self.audio(visible=False),
            self.audio(status="draft"),
            self.audio(consent=""),
            missing,
            first,
            second,
        ]
        query = {"ids": ",".join(str(item.pk) for item in rows)}
        result = self.client.get(path, query, HTTP_X_BOX_STATION="pxm")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"ids": [second.pk, first.pk]})
        self.assertEqual(
            self.client.get(path, query).json(),
            {"ids": [second.pk, other.pk, first.pk]},
        )
        for invalid in ("", "3,0", "a", "1,-1", "9" * 21, ",".join(["1"] * 51)):
            self.assertEqual(self.client.get(path, {"ids": invalid}).status_code, 400)

    def test_playable_excludes_unavailable_media_without_url_fallback(self):
        from django.utils import timezone
        from files.models import MediaAsset, MediaObject
        from guantou.models import RecordingMedia

        def clip(body=b""):
            media = RecordingMedia.objects.create(content=body, duration_ms=1000)
            recording = self.audio()
            Recording.objects.filter(pk=recording.pk).update(media=media)
            return recording.pk, media

        inline, _ = clip(b"audio")
        empty, _ = clip()
        managed, media = clip()
        obj = MediaObject.objects.create(
            size=5, sha256="1" * 64, content_type="audio/mpeg"
        )
        asset = MediaAsset.objects.create(
            object=obj, recording_media=media, kind="audio", state="attached"
        )

        def check(*expected):
            result = self.client.get(
                "/recordings/playable/", {"ids": f"{inline},{empty},{managed}"}
            )
            self.assertEqual(result.json(), {"ids": list(expected)})

        check(inline, managed)
        for state in ("quarantined", "purged"):
            MediaAsset.objects.filter(pk=asset.pk).update(state=state)
            check(inline)
        MediaAsset.objects.filter(pk=asset.pk).update(state="attached")
        for fields in (
            {"size": 0},
            {"purged_at": timezone.now()},
            {"purge_pending_at": timezone.now()},
        ):
            MediaObject.objects.filter(pk=obj.pk).update(**fields)
            check(inline)
            MediaObject.objects.filter(pk=obj.pk).update(
                size=5, purged_at=None, purge_pending_at=None
            )

    def result(self, *, concept=True, layer="dialect", **query):
        params = {"layer": layer, **query}
        if concept:
            params["concept"] = self.concept.pk
        response = self.client.get("/lexicon/atlas/", params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_dialect_comparisons_show_one_reference_per_accent(self):
        first, _ = self.entry(self.city)
        self.entry(self.xianyou)
        other = self.make_place("another", self.root, [self.city])
        self.place.name = self.city.name + "街道"
        self.place.save(update_fields=["name"])
        matrix = self.result()
        self.assertEqual(
            {p["id"] for p in matrix["points"]}, {self.place.pk, self.collecting.pk}
        )
        self.assertTrue(any(first.pk in row["entry_ids"] for row in matrix["points"]))
        directory = self.result(concept=False, reference=1)
        self.assertNotIn(other.pk, [p["id"] for p in directory["points"]])
        self.assertTrue(
            all(
                "entries" not in p and "recording_ids" not in p and "source" not in p
                for p in directory["points"]
            )
        )
        self.assertIn(other.pk, [p["id"] for p in self.result(concept=False)["points"]])
        self.assertEqual(
            self.client.get(
                "/lexicon/atlas/", {"reference": "1", "layer": "recording"}
            ).status_code,
            400,
        )

    def test_feedback_only_decorates_a_known_silent_accent_with_the_matching_entry(
        self,
    ):
        from guantou.models import UsageSignal, UsageSignalGroup
        from user.models import UserInfo

        entry, sense = self.entry(self.city)
        unrelated, other_sense = self.entry(self.city, writing="另一词形")
        clip = self.audio(entry, sense, dialect=self.xianyou)
        self.audio(unrelated, other_sense, dialect=self.city)
        link = RecordingEntryLink.objects.get(recording=clip)

        def markers():
            return {
                row["id"]: row.get("community_entry_ids", [])
                for row in self.result()["points"]
            }

        original = markers()
        group = UsageSignalGroup.objects.create(entry=entry, area=self.city)
        for i in range(3):
            self.assertEqual(markers(), original)
            user = User.objects.create_user(username=f"map-voter-{i}")
            UserInfo.objects.update_or_create(
                user=user, defaults={"primary_dialect": self.city}
            )
            UsageSignal.objects.create(
                link=link,
                group=group,
                user=user,
                dialect=self.city,
                kind=UsageSignal.Kind.SAME,
            )
        self.assertEqual(markers(), {**original, self.place.pk: [entry.pk]})
        self.assertFalse(
            any(
                "community_entry_ids" in row
                for row in self.result(layer="recording")["points"]
            )
        )
        self.audio(entry, sense, dialect=self.city)
        self.assertEqual(markers(), original)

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

    def test_verified_common_contour_is_public_across_reading_views(self):
        entry, sense = self.entry(self.city, writing="甲")
        variant = PronunciationVariant.objects.create(
            entry=entry,
            dialect=self.city,
            ipa="pa13",
            plan_version="pxm-plan-fixture",
            plan_romanization="ba2",
            plan_search="ba",
            surface_romanization="pɑ13",
            status="reviewed",
            usage_note="大词典拼音",
        )
        clip = self.audio(entry, sense)
        clip.recording_type = "word"
        clip.save(update_fields=["recording_type"])
        detail = self.client.get(f"/entries/{entry.pk}/").json()
        search = self.client.get("/entries/", {"mode": "sound", "q": "ba2"}).json()
        character = self.client.get(
            "/entries/character-readings/", {"text": "甲"}
        ).json()
        playback = self.client.get(f"/recordings/{clip.pk}/").json()
        for row in (
            detail["pronunciation_variants"][0],
            search["results"][0]["reading_match"],
            character[0]["entries"][0]["readings"][0],
            self.result()["points"][0]["expressions"][0],
            playback["pronunciation"],
        ):
            self.assertIs(row["shared_contour"], True)
            self.assertEqual(row["surface_romanization"], "pɑ13")
            self.assertNotIn("大词典拼音", str(row))
        PronunciationVariant.objects.filter(pk=variant.pk).update(
            plan_version="manual-v1"
        )
        changed = self.client.get(f"/recordings/{clip.pk}/").json()["pronunciation"]
        self.assertNotIn("shared_contour", changed)
        self.assertNotIn("surface_romanization", changed)

    def test_point_expressions_never_guess_a_dialect_or_reading(self):
        entry, moon = self.entry(self.root)
        for accent, kind, ipa in (
            (self.xianyou, "general", "other"),
            (self.city, "literary", "lit"),
            (self.city, "colloquial", "spoken"),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=accent,
                reading_type=kind,
                ipa=ipa,
                surface_romanization=ipa + "1",
                plan_version="pxm-test" if kind == "literary" else "",
                plan_romanization="a1 ba2" if kind == "literary" else "",
                status="reviewed",
            )
        self.audio(entry, moon)
        self.audio(entry, moon, dialect=self.xianyou, consent="")
        spoken = self.audio(entry, moon)
        spoken.reading_type = "colloquial"
        spoken.save()
        second = self.audio(entry, moon)
        second.reading_type = "colloquial"
        second.save()
        points = self.result()["points"]
        rows = {row["ipa"]: row for point in points for row in point["expressions"]}
        self.assertEqual(set(rows), {"other", "lit", "spoken"})
        self.assertEqual(rows["spoken"]["dialect"]["id"], self.city.pk)
        self.assertEqual(rows["spoken"]["pinyin"], "spoken1")
        self.assertEqual(rows["spoken"]["recording_id"], spoken.pk)
        self.assertEqual(rows["spoken"]["recording_ids"], [spoken.pk, second.pk])
        self.assertEqual(rows["spoken"]["writing"], "合成词形")
        self.assertEqual(rows["lit"]["plan_version"], "pxm-test")
        self.assertEqual(rows["lit"]["plan_romanization"], "a1 ba2")
        self.assertEqual(rows["lit"]["recording_ids"], [])
        self.assertEqual(rows["other"]["recording_ids"], [])
        self.assertIsNone(rows["lit"]["recording_id"])
        self.assertIsNone(rows["other"]["recording_id"])
        self.assertNotIn("audio_url", str(rows))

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

    def test_whole_recording_does_not_attest_a_numbered_usage_after_a_printed_example(
        self,
    ):
        for raw in ("①甲义：～甲|②乙义：～乙。", "甲义：～甲。②乙义：～乙。"):
            entry, sense = self.entry(self.city, gloss=raw)
            self.audio(entry, place=self.collecting)
            self.audio(entry, sense, place=self.collecting)
        self.assertEqual(self.result()["points"][0]["recording_count"], 0)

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
