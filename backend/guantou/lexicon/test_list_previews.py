import json

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    WritingForm,
)

from .models import Topic
from .views import concept_search, topic_detail, topic_list


class ListPreviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.station = Dialect.objects.create(name="测试站", code="list-preview")
        cls.points = [
            Dialect.objects.create(
                name=f"样本{index}",
                code=f"place-{index}",
                parent=cls.station,
                sort_order=index,
            )
            for index in range(4)
        ]
        cls.outside = Dialect.objects.create(name="站外", code="list-outside")
        cls.concept = Concept.objects.create(code="list-moon", label="月亮")
        cls.silent = Concept.objects.create(code="list-silent", label="月光")
        cls.root = Topic.objects.create(
            slug="list-examples",
            title="样本集盒",
            public=True,
        )
        cls.root.concepts.add(cls.concept, cls.silent)
        cls.public = [
            cls.expression(cls.concept, point, f"月娘{index}")
            for index, point in enumerate(cls.points)
        ]
        cls.expression(cls.concept, cls.points[0], "同地另一说法")
        cls.expression(cls.concept, cls.outside, "站外词")
        cls.silent_expression = cls.expression(cls.silent, cls.points[0], "没有公共音")
        EntrySense.objects.create(
            entry=cls.silent_expression.entry_links.get().entry,
            gloss="别的意义",
            sense_number=2,
            status=EntrySense.Status.REVIEWED,
        )

    @classmethod
    def expression(cls, concept, dialect, headword):
        entry = Entry.objects.create(
            usage_dialect=dialect,
            visibility=True,
            status=Entry.Status.REVIEWED,
        )
        sense = EntrySense.objects.create(
            entry=entry,
            gloss=concept.label,
            status=EntrySense.Status.REVIEWED,
        )
        EntrySenseConcept.objects.create(sense=sense, concept=concept)
        writing, _ = WritingForm.objects.get_or_create(text=headword)
        EntryWriting.objects.create(
            entry=entry,
            writing=writing,
            relation_type=EntryWriting.RelationType.PRIMARY,
            status=EntryWriting.Status.REVIEWED,
        )
        PronunciationVariant.objects.create(
            entry=entry,
            dialect=dialect,
            ipa="ŋu˥",
            base_romanization="ngu1",
            status=PronunciationVariant.Status.REVIEWED,
        )
        clip = Recording.objects.create(
            usage_dialect=dialect,
            audio_url="https://example.test/fixture.wav",
            visibility=True,
            status=Recording.Status.PUBLISHED,
            publication_consent="public-display-v1",
        )
        RecordingEntryLink.objects.create(
            recording=clip,
            entry=entry,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        return clip

    def get(self, view, path, **params):
        request = RequestFactory().get(path, params)
        request.station_scope_ids = {
            self.station.pk,
            *(point.pk for point in self.points),
        }
        return json.loads(view(request).content)["results"]

    def test_prefers_primary_point_and_returns_at_most_one_voice_per_point(self):
        base = self.get(concept_search, "/lexicon/concepts/", q="月亮")[0]
        self.assertNotIn("preview_variants", base)
        with CaptureQueriesContext(connection) as queries:
            row = self.get(
                concept_search,
                "/lexicon/concepts/",
                q="月亮",
                audio_previews=1,
                preferred_dialect_id=self.points[3].pk,
            )[0]
        self.assertLessEqual(len(queries), 7)
        sounds = row["preview_variants"]
        self.assertEqual(
            [sound["featured_recording_id"] for sound in sounds],
            [self.public[index].pk for index in (3, 0, 1)],
        )
        self.assertEqual(
            sounds[0],
            {
                "place_label": "样本3",
                "dialect": {
                    "id": self.points[3].pk,
                    "name": "样本3",
                    "qualified_code": self.points[3].qualified_code,
                },
                "headword": "月娘3",
                "pinyin": "ngu1",
                "ipa": "ŋu˥",
                "featured_recording_id": self.public[3].pk,
            },
        )

    def test_topic_previews_use_real_paths_on_each_page_and_stay_in_scope(self):
        def detail(request):
            return topic_detail(request, self.root.pk)

        path = f"/lexicon/topics/{self.root.pk}/"
        self.assertNotIn("preview_variants", self.get(detail, path)[0])
        previews = []
        for page in (1, 2):
            row = self.get(detail, path, page_size=1, page=page, audio_previews=1)[0]
            previews.extend(row["preview_variants"])
        self.assertEqual(
            [item["dialect"]["qualified_code"] for item in previews],
            [point.qualified_code for point in self.points[:3]],
        )

    def test_preview_keeps_unresolved_source_notation_out_of_pinyin(self):
        for idx, version, plan in [(0, "v1", ""), (1, "v1", "verified"), (2, "", "")]:
            PronunciationVariant.objects.filter(
                entry__recording_links__recording=self.public[idx]
            ).update(
                plan_version=version,
                plan_romanization=plan,
                surface_romanization="surface",
                base_romanization="base",
            )
        row = self.get(
            concept_search, "/lexicon/concepts/", q="月亮", audio_previews=1
        )[0]
        clips = row["preview_variants"]
        self.assertEqual(
            [clip["pinyin"] for clip in clips], ["", "verified", "surface"]
        )
        self.assertEqual(clips[0]["ipa"], "ŋu˥")

    def test_excludes_lost_consent_and_disputed_sound_even_with_public_text(self):
        self.public[1].publication_consent = ""
        self.public[1].save(update_fields=["publication_consent"])
        self.public[2].status = Recording.Status.WITHDRAWN
        self.public[2].save(update_fields=["status"])
        PronunciationVariant.objects.filter(
            entry__recording_links__recording=self.public[3]
        ).update(status=PronunciationVariant.Status.DISPUTED)
        rows = self.get(
            concept_search,
            "/lexicon/concepts/",
            audio_previews=1,
            preferred_dialect_id=self.outside.pk,
        )
        sounds = {row["code"]: row["preview_variants"] for row in rows}
        self.assertEqual(
            [row["featured_recording_id"] for row in sounds[self.concept.code]],
            [self.public[0].pk],
        )
        self.assertEqual(sounds[self.silent.code], [])

    def test_official_shelf_uses_one_representative_and_a_fixed_number_of_queries(self):
        params = {"roots": 1, "shelf": 1, "audio_previews": 1}
        with CaptureQueriesContext(connection) as one:
            shelf = self.get(topic_list, "/lexicon/topics/", **params)
        for index in range(8):
            row = Topic.objects.create(
                slug=f"list-sample-{index}",
                title=f"额外样本{index}",
                public=True,
            )
            row.concepts.add(self.concept, self.silent)
        with CaptureQueriesContext(connection) as many:
            expanded = self.get(topic_list, "/lexicon/topics/", **params)
        self.assertEqual(len(one), len(many))
        self.assertEqual(len(expanded), 9)
        self.assertEqual(shelf[0]["preview_labels"], ["月亮", "月光"])
        self.assertEqual(shelf[0]["recorded_concept_count"], 1)
        self.assertEqual(len(shelf[0]["preview_variants"]), 1)
        self.assertEqual(
            shelf[0]["preview_variants"][0]["featured_recording_id"], self.public[0].pk
        )
