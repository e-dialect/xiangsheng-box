import json

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceRecord,
    Recording,
    RecordingEntryLink,
    WritingForm,
)

from .models import (
    ConceptAlias,
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    ExpressionSource,
    SemanticNeighbor,
    SourceRecord,
    Topic,
)
from .views import concept_relations, topic_detail, topic_list


class TopicDirectoryTests(TestCase):
    @classmethod
    def make_concept(cls, code, label, dialect=None, *, visible=True):
        scope = dialect or cls.station
        concept = Concept.objects.create(code=code, label=label)
        ConceptProfile.objects.create(concept=concept, scope=scope, public=True)
        entry = Entry.objects.create(
            usage_dialect=scope,
            summary=label,
            visibility=visible,
            status=Entry.Status.REVIEWED,
        )
        sense = EntrySense.objects.create(
            entry=entry, gloss=label, status=EntrySense.Status.REVIEWED
        )
        EntrySenseConcept.objects.create(sense=sense, concept=concept)
        return concept, entry

    @classmethod
    def setUpTestData(cls):
        cls.station = Dialect.objects.get(code="莆仙")
        cls.outside = Dialect.objects.create(name="区外", code="topic-test-outside")
        cls.moon, cls.moon_entry = cls.make_concept("topic-moon", "月亮")
        cls.sun, cls.sun_entry = cls.make_concept("topic-sun", "太阳")
        cls.star, _ = cls.make_concept("topic-star", "星星")
        cls.wind, _ = cls.make_concept("topic-wind", "风")
        cls.field, _ = cls.make_concept("topic-field", "田野")
        cls.wedge, _ = cls.make_concept("topic-wedge", "木楔")
        cls.fog, _ = cls.make_concept("topic-fog", "云雾", visible=False)
        cls.foreign, _ = cls.make_concept("topic-foreign", "区外概念", cls.outside)
        cls.category = Topic.objects.create(
            slug="sky", title="天文", sort_order=20, public=True
        )
        cls.objects = Topic.objects.create(
            slug="lights",
            title="日月星辰",
            sort_order=10,
            parent=cls.category,
            public=True,
        )
        cls.weather = Topic.objects.create(
            slug="wind", title="天气", sort_order=5, parent=cls.category, public=True
        )
        cls.hidden_topic = Topic.objects.create(
            slug="hidden-topic", title="私有子栏目", parent=cls.category, public=False
        )
        cls.outside_topic = Topic.objects.create(
            slug="away-topic", title="区外子栏目", parent=cls.category, public=True
        )
        cls.flat = Topic.objects.create(
            slug="field", title="田野旧栏目", sort_order=1, public=True
        )
        cls.empty_root = Topic.objects.create(
            slug="empty", title="空主栏目", public=True
        )
        cls.empty_child = Topic.objects.create(
            slug="empty-child", title="有效子栏目", parent=cls.empty_root, public=True
        )
        cls.objects.concepts.add(cls.moon, cls.sun, cls.star, cls.fog)
        cls.category.concepts.add(cls.moon, cls.wedge)
        cls.weather.concepts.add(cls.wind)
        cls.hidden_topic.concepts.add(cls.field)
        cls.outside_topic.concepts.add(cls.foreign)
        cls.flat.concepts.add(cls.field)
        cls.empty_child.concepts.add(cls.wedge)
        ConceptAlias.objects.create(concept=cls.moon, label="太阴", public=True)
        ConceptAlias.objects.create(concept=cls.moon, label="未公开别名", public=False)

    def request(self, path, data=None):
        request = RequestFactory().get(path, data or {})
        request.station_scope_ids = set(self.station.descendant_ids())
        return request

    @staticmethod
    def result(response):
        return json.loads(response.content)

    def test_root_listing_counts_and_children_are_scoped_and_sorted(self):
        results = self.result(
            topic_list(self.request("/lexicon/topics/", {"roots": "1"}))
        )["results"]
        self.assertEqual([row["slug"] for row in results], ["empty", "field", "sky"])
        sky = results[2]
        self.assertEqual(sky["concept_count"], 5)
        self.assertIsNone(sky["parent_id"])
        self.assertEqual(
            [
                (row["slug"], row["parent_id"], row["concept_count"])
                for row in sky["children"]
            ],
            [("wind", self.category.pk, 1), ("lights", self.category.pk, 3)],
        )
        self.assertEqual(sky["children"][1]["children"], [])
        self.assertEqual(results[0]["concept_count"], 1)
        flat = self.result(topic_list(self.request("/lexicon/topics/")))["results"]
        self.assertIn("lights", {row["slug"] for row in flat})
        self.assertNotIn("hidden-topic", {row["slug"] for row in flat})
        self.assertNotIn("away-topic", {row["slug"] for row in flat})

    def test_shelf_uses_exact_public_audio_once_per_concept(self):
        for entry, consent in (
            (self.moon_entry, True),
            (self.moon_entry, True),
            (self.sun_entry, False),
        ):
            recording = Recording.objects.create(
                usage_dialect=self.station,
                audio_url="https://example.test/moon",
                status="published",
                visibility=True,
                publication_consent="public-display-v1" if consent else "",
            )
            RecordingEntryLink.objects.create(
                recording=recording, entry=entry, status="accepted"
            )
        request = self.request("/lexicon/topics/", {"roots": "1", "shelf": "1"})
        with CaptureQueriesContext(connection) as queries:
            sky = self.result(topic_list(request))["results"][2]
        self.assertLessEqual(len(queries), 7)
        self.assertEqual(sky["concept_count"], 5)
        self.assertEqual(sky["recorded_concept_count"], 1)
        self.assertEqual(sky["preview_labels"], ["月亮", "太阳", "星星"])
        self.assertEqual(sky["children"][0]["preview_labels"], ["风"])
        self.assertEqual(sky["children"][0]["recorded_concept_count"], 0)
        self.assertEqual(sky["children"][1]["recorded_concept_count"], 1)
        path = f"/lexicon/topics/{self.category.pk}/"
        detail = self.result(
            topic_detail(
                self.request(path, {"shelf": "1", "q": "太阴"}), self.category.pk
            )
        )
        # A filtered directory still describes the whole public box, without
        # counting hidden recordings or recordings without publication consent.
        self.assertEqual(detail["topic"]["recorded_concept_count"], 1)
        self.assertEqual(detail["topic"]["concept_count"], sky["concept_count"])
        plain = self.result(topic_detail(self.request(path, {}), self.category.pk))
        self.assertNotIn("recorded_concept_count", plain["topic"])
        for extra in ({"dialect": "absent"}, {"dialect": self.outside.qualified_code}):
            self.assertEqual(
                self.result(topic_list(self.request("/lexicon/topics/", extra)))[
                    "results"
                ],
                [],
            )

    def test_topic_search_keeps_full_count_and_root_unions_children(self):
        path = f"/lexicon/topics/{self.category.pk}/"
        response = self.result(
            topic_detail(self.request(path, {"q": "太阴"}), self.category.pk)
        )
        self.assertEqual(response["count"], 1)
        self.assertEqual(response["results"][0]["code"], self.moon.code)
        self.assertEqual(response["topic"]["concept_count"], 5)
        response = self.result(
            topic_detail(self.request(path, {"q": "未公开别名"}), self.category.pk)
        )
        self.assertEqual(response["count"], 0)
        response = self.result(
            topic_detail(self.request(path, {"page_size": "2"}), self.category.pk)
        )
        self.assertEqual(response["count"], 5)
        self.assertIn("page=2", response["next"])
        path = f"/lexicon/topics/{self.empty_root.pk}/"
        response = self.result(
            topic_detail(self.request(path, {"q": "木楔"}), self.empty_root.pk)
        )
        self.assertEqual(response["results"][0]["code"], self.wedge.code)

        detail = self.client.get(
            f"/lexicon/concepts/{self.star.pk}/", HTTP_X_BOX_STATION="pxm"
        ).json()
        self.assertEqual({row["slug"] for row in detail["topics"]}, {"sky", "lights"})
        missing = self.client.get(
            f"/lexicon/topics/{self.hidden_topic.pk}/", HTTP_X_BOX_STATION="pxm"
        )
        self.assertEqual(missing.status_code, 404)

    def test_exact_lookup_and_recommendation_recheck_scope_and_book_visibility(self):
        book = DictionaryEdition.objects.create(
            source="test-book",
            edition="test",
            title="样本",
            scope=self.station,
            public=True,
        )
        public_record = SourceRecord.objects.create(
            edition=book,
            source_key="1",
            locator="页 1",
            kind=SourceRecord.Kind.ENTRY,
            headword="示例甲",
            raw={},
            entry=self.moon_entry,
            evidence=EvidenceRecord.objects.create(source_type="book"),
        )
        expression = self.moon_entry.senses.get().concept_links.get(concept=self.moon)
        ExpressionSource.objects.create(link=expression, record=public_record)
        SemanticNeighbor.objects.create(
            source=self.sun,
            target=self.moon,
            rank=1,
            score=0.95,
            batch="live-proof",
            public=True,
        )

        def get(path):
            return self.client.get(path, HTTP_X_BOX_STATION="pxm")

        by_id = f"/lexicon/concepts/{self.moon.pk}/"
        by_code = f"/lexicon/concepts/by-code/{self.moon.code}/"
        recommendations = f"/concepts/{self.sun.pk}/recommendations/"
        self.assertEqual(get(by_id).json(), get(by_code).json())
        self.assertEqual(get(recommendations).json()["results"][0]["kind"], "similar")
        for field, instance, hidden in (
            ("public", book, False),
            ("visibility", self.moon_entry, False),
            ("usage_dialect", self.moon_entry, self.outside),
            ("public", self.moon.lexicon_profile, False),
        ):
            shown = getattr(instance, field)
            setattr(instance, field, hidden)
            instance.save(update_fields=[field])
            self.assertEqual(get(by_id).status_code, 404)
            self.assertEqual(get(by_code).status_code, 404)
            self.assertNotIn(
                self.moon.code,
                {
                    result["concept"]["code"]
                    for result in get(recommendations).json()["results"]
                },
            )
            setattr(instance, field, shown)
            instance.save(update_fields=[field])
            self.assertEqual(get(by_code).status_code, 200)

    def test_exact_expression_search_uses_only_current_accepted_writings(self):
        for word, reading_state in (("示例甲", "reviewed"), ("月䗽", "rejected")):
            EntryWriting.objects.create(
                entry=self.moon_entry,
                writing=WritingForm.objects.create(text=word),
                status=reading_state,
            )
        for word, expected in (("示例甲", [self.moon.code]), ("月䗽", [])):
            result = self.client.get(
                "/lexicon/concepts/", {"q": word}, HTTP_X_BOX_STATION="pxm"
            ).json()
            self.assertEqual([row["code"] for row in result["results"]], expected)

    def test_recommendations_prioritize_books_neighbors_then_leaf_members(self):
        edition = DictionaryEdition.objects.create(
            source="test-book",
            edition="test",
            title="样本",
            scope=self.station,
            public=True,
        )
        citation = SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            locator="页 1",
            kind=SourceRecord.Kind.ENTRY,
            headword="太阳",
            raw={},
            entry=self.sun_entry,
            evidence=EvidenceRecord.objects.create(source_type="book"),
        )
        attested = ConceptRelation.objects.create(
            source=self.moon,
            target=self.sun,
            kind=ConceptRelation.Kind.RELATED,
            status=ConceptRelation.Status.PUBLISHED,
            origin=ConceptRelation.Origin.EDITOR,
        )
        attested.evidence.add(citation)
        neighbors = [
            (self.moon, self.sun, None, 1, True),
            (self.moon, self.fog, None, 1, True),
            (self.moon, self.field, self.hidden_topic, 1, True),
            (self.moon, self.foreign, None, 1, True),
            (self.moon, self.wedge, None, 1, False),
            (self.wind, self.moon, self.weather, 1, True),
            (self.moon, self.wind, self.weather, 2, True),
            (self.moon, self.wind, self.weather, 3, True),
        ]
        for index, (source, target, topic, rank, public) in enumerate(neighbors):
            SemanticNeighbor.objects.create(
                source=source,
                target=target,
                topic=topic,
                rank=rank,
                public=public,
                score=0.9,
                batch=f"relations-{index}",
            )
        SemanticNeighbor.objects.filter(
            source=self.moon, target=self.wind, rank=2
        ).update(reason=SemanticNeighbor.Reason.CONTRAST)
        path = f"/concepts/{self.moon.pk}/recommendations/"
        payload = self.result(
            concept_relations(self.request(path), self.moon.pk, recommend=True)
        )
        self.assertEqual(
            [(item["concept"]["code"], item["kind"]) for item in payload["results"]],
            [
                (self.sun.code, "related"),
                (self.wind.code, "similar"),
                (self.star.code, "topic"),
            ],
        )
        self.assertEqual(payload["results"][1]["topic_title"], self.weather.title)
        self.assertEqual(payload["results"][1]["reason"], "contrast")
        self.assertEqual(payload["results"][1]["label"], "含义相对")
        self.assertEqual(payload["results"][1]["sources"], [])
        self.assertNotIn("reason", payload["results"][0])
        self.assertNotIn("reason", payload["results"][2])
        self.assertEqual(payload["results"][2]["topic_id"], self.objects.pk)
        self.assertEqual(payload["results"][2]["sources"], [])
        relations = self.result(concept_relations(self.request(path), self.moon.pk))
        self.assertEqual([row["id"] for row in relations["results"]], [attested.pk])
        entry_payload = self.client.get(
            f"/entries/{self.moon_entry.pk}/relations/", HTTP_X_BOX_STATION="pxm"
        ).json()
        self.assertEqual(entry_payload["recommendations"], payload["results"])

    def test_topic_fallback_prefers_short_headings_from_specific_topics(self):
        description, _ = self.make_concept("long-heading", "一弯刚刚出现的新月")
        self.objects.concepts.add(description)
        self.flat.concepts.add(self.moon, self.field, self.sun)
        path = f"/concepts/{self.moon.pk}/recommendations/"
        payload = self.result(
            concept_relations(self.request(path), self.moon.pk, recommend=True)
        )
        rows = payload["results"]
        self.assertEqual(
            [item["concept"]["label"] for item in rows],
            ["太阳", "星星", description.label, "田野"],
        )
        self.assertEqual(rows[0]["topic_id"], self.objects.pk)
        self.assertEqual(rows[-1]["topic_id"], self.flat.pk)

    def test_neighbor_constraints_and_admin_disable(self):
        data = {
            "source": self.moon,
            "target": self.sun,
            "rank": 1,
            "score": 0.8,
            "batch": "test",
        }
        row = SemanticNeighbor.objects.create(**data, public=True)
        self.assertEqual(
            SemanticNeighbor.objects.create(
                **{**data, "source": self.sun, "target": self.moon}
            ).public,
            False,
        )
        for invalid in (
            {},
            {"target": self.moon},
            {"rank": 0},
            {"score": float("inf")},
        ):
            with self.assertRaises(IntegrityError), transaction.atomic():
                SemanticNeighbor.objects.create(**{**data, **invalid})
        staff = get_user_model().objects.create_user("neighbor-staff", is_staff=True)
        url = "/admin/lexicon/semanticneighbor/"
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        staff.is_superuser = True
        staff.save(update_fields=["is_superuser"])
        self.assertEqual(self.client.get(url).status_code, 200)
        result = self.client.post(
            url, {"action": "disable_neighbors", "_selected_action": [row.pk]}
        )
        self.assertEqual(result.status_code, 302)
        row.refresh_from_db()
        self.assertFalse(row.public)


class TopicFrequencyTests(TestCase):
    def test_paginated_directory_works_with_many_concepts(self):
        station = Dialect.objects.get(code="莆仙")
        total = 10000
        topics = Topic.objects.bulk_create(
            [
                Topic(
                    slug=f"load-topic-{index}",
                    title=f"分类 {index}",
                    sort_order=index,
                    public=True,
                )
                for index in range(4)
            ]
        )
        topics[0].children.add(topics[1])
        topics[2].children.add(topics[3])
        concepts = Concept.objects.bulk_create(
            [
                Concept(code=f"load-concept-{index}", label=f"测试词条{index:05d}")
                for index in range(total)
            ]
        )
        entries = Entry.objects.bulk_create(
            [
                Entry(usage_dialect=station, status=Entry.Status.REVIEWED)
                for _ in concepts
            ]
        )
        senses = EntrySense.objects.bulk_create(
            [
                EntrySense(
                    entry=entry, gloss=concept.label, status=EntrySense.Status.REVIEWED
                )
                for entry, concept in zip(entries, concepts)
            ]
        )
        EntrySenseConcept.objects.bulk_create(
            [
                EntrySenseConcept(concept=concept, sense=sense)
                for sense, concept in zip(senses, concepts)
            ]
        )
        Topic.concepts.through.objects.bulk_create(
            [
                Topic.concepts.through(
                    topic=topics[1 + (index % 2) * 2], concept=concept
                )
                for index, concept in enumerate(concepts)
            ]
        )
        request = RequestFactory().get(
            f"/lexicon/topics/{topics[0].pk}/", {"page": 500, "page_size": 10}
        )
        request.station_scope_ids = {station.pk}
        with CaptureQueriesContext(connection) as queries:
            response = json.loads(topic_detail(request, topics[0].pk).content)
        self.assertLessEqual(len(queries), 10)
        self.assertEqual(len(response["results"]), 10)
        self.assertEqual(response["topic"]["concept_count"], 5000)
        self.assertEqual(response["count"], 5000)
        self.assertIsNone(response["next"])
