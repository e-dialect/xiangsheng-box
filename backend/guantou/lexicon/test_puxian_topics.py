import json
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EvidenceRecord,
)

from .anchors import address
from .models import (
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    ExpressionSource,
    GraphBatch,
    GraphDecision,
    SourceRecord,
    SourceSenseAnchor,
    Topic,
)


class EditorialGraphImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.region = Dialect.objects.get(code="莆仙", parent__code="闽")
        edition = DictionaryEdition.objects.create(
            source="puxian-dictionary",
            title="测试词典",
            edition="test-graph-v1",
            checksum="a" * 64,
            scope=cls.region,
            public=True,
        )
        cls.sources = {}
        for number, (code, word, gloss) in enumerate(
            [
                ("test-moon", "月亮", "月亮。"),
                ("test-moonset", "月落", "月亮下山了。"),
                ("test-sun", "太阳", "太阳。"),
            ],
            start=1,
        ):
            entry = Entry.objects.create(
                usage_dialect=cls.region, visibility=True, status=Entry.Status.REVIEWED
            )
            sense = EntrySense.objects.create(
                entry=entry, gloss=gloss, status=EntrySense.Status.REVIEWED
            )
            concept = Concept.objects.create(code=code, label=word)
            ConceptProfile.objects.create(
                concept=concept, scope=cls.region, public=True
            )
            link = EntrySenseConcept.objects.create(
                concept=concept,
                sense=sense,
                relation_type=EntrySenseConcept.RelationType.EXACT,
            )
            record = SourceRecord.objects.create(
                edition=edition,
                source_key=str(number),
                entry=entry,
                headword=word,
                locator=f"第{number}页",
                kind=SourceRecord.Kind.ENTRY,
                raw={},
                evidence=EvidenceRecord.objects.create(
                    source_type="book", original_gloss=gloss
                ),
            )
            anchor = SourceSenseAnchor.objects.create(
                record=record,
                number=1,
                gloss=gloss,
                sense=sense,
                code=address(record, 1, gloss),
            )
            ExpressionSource.objects.create(link=link, record=record)
            cls.sources[code] = {
                "code": code,
                "label": word,
                "evidence": {
                    "source": edition.source,
                    "key": record.source_key,
                    "anchor": anchor.code,
                },
            }
        cls.moon = Concept.objects.get(code="test-moon")
        cls.moonset = Concept.objects.get(code="test-moonset")

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "graph.json"
        self.manifest = {
            "schema": "hinghwa-puxian-editorial-graph-v1",
            "batch": "editorial-test-batch",
            "edition": "test-graph-v1",
            "concepts": deepcopy(list(self.sources.values())),
            "edges": [
                {
                    "source": "test-moon",
                    "target": "test-moonset",
                    "kind": "related",
                    "basis": "source",
                    "note": "释义记载月亮下山。",
                    "attestation": {"endpoint": "target", "text": "月亮下山"},
                    "evidence": [
                        self.sources[code]["evidence"]
                        for code in ("test-moon", "test-moonset")
                    ],
                },
                {
                    "source": "test-moon",
                    "target": "test-sun",
                    "kind": "related",
                    "basis": "editorial",
                    "note": "从月亮查找太阳这一相关天体。",
                    "evidence": [
                        self.sources[code]["evidence"]
                        for code in ("test-moon", "test-sun")
                    ],
                },
            ],
            "topics": [
                {
                    "slug": "test-sky-topic",
                    "title": "测试天象",
                    "description": "按常见天象查词。",
                    "members": ["test-moon", "test-moonset", "test-sun"],
                }
            ],
        }

    def load(self, **options):
        self.path.write_text(
            json.dumps(self.manifest, ensure_ascii=False), encoding="utf-8"
        )
        output = StringIO()
        call_command("load_puxian_topics", self.path, stdout=output, **options)
        return json.loads(output.getvalue())

    def test_preview_writes_nothing_then_publish_and_replay_preserve_provenance(self):
        preview = self.load()
        self.assertEqual(preview["edges_to_add"], 2)
        self.assertEqual(preview["topics_to_create"], 1)
        self.assertFalse(GraphBatch.objects.exists())
        self.assertFalse(Topic.objects.filter(slug="test-sky-topic").exists())

        self.assertTrue(self.load(apply=True)["applied"])
        rerun = self.load(apply=True)
        self.assertEqual(rerun["edges_to_add"], 0)
        self.assertEqual(rerun["memberships_to_add"], 0)
        self.assertEqual(GraphDecision.objects.count(), 2)
        self.assertEqual(Topic.objects.get(slug="test-sky-topic").concepts.count(), 3)
        self.assertEqual(
            ConceptRelation.objects.get(target=self.moonset).evidence.count(), 2
        )
        recommendation = self.client.get(
            f"/concepts/{self.moon.pk}/recommendations/"
        ).json()
        notes = {row["note"] for row in recommendation["results"]}
        self.assertTrue(any(note.startswith("辞书明示") for note in notes))
        self.assertTrue(any(note.startswith("编者导览") for note in notes))

    def test_unsupported_inferred_hierarchy_aborts_before_writing_topics(self):
        self.manifest["edges"][1]["kind"] = "narrower"
        with self.assertRaisesMessage(CommandError, "编者导览仅可添加相关概念关系"):
            self.load(apply=True)
        self.assertFalse(GraphBatch.objects.exists())
        self.assertFalse(Topic.objects.filter(slug="test-sky-topic").exists())

    def test_source_text_change_invalidates_old_anchor(self):
        proof = SourceRecord.objects.get(source_key="2")
        EvidenceRecord.objects.filter(pk=proof.evidence_id).update(
            original_gloss="别的释义。"
        )
        with self.assertRaisesMessage(CommandError, "精确书证不可公开、已变化或未绑定"):
            self.load(apply=True)
        self.assertFalse(GraphBatch.objects.exists())

    def test_rejects_a_real_anchor_bound_to_the_wrong_endpoint(self):
        self.manifest["edges"][0]["evidence"][0] = self.sources["test-sun"]["evidence"]
        with self.assertRaisesMessage(CommandError, "精确书证不可公开、已变化或未绑定"):
            self.load(apply=True)
        self.assertFalse(ConceptRelation.objects.exists())

    def test_does_not_replace_existing_edge_or_publish_a_private_topic(self):
        prior = ConceptRelation.objects.create(
            source=self.moon,
            target=self.moonset,
            kind=ConceptRelation.Kind.RELATED,
            origin=ConceptRelation.Origin.EDITOR,
            status=ConceptRelation.Status.WITHDRAWN,
            note="已有编辑决定",
        )
        private = Topic.objects.create(
            slug="test-sky-topic",
            title="测试天象",
            description="按常见天象查词。",
            public=False,
        )
        with self.assertRaisesMessage(CommandError, "已有主题未公开或标题、说明有改动"):
            self.load(apply=True)
        self.assertFalse(GraphBatch.objects.exists())
        self.assertEqual(private.concepts.count(), 0)
        private.public = True
        private.save(update_fields=["public"])
        self.assertEqual(self.load(apply=True)["existing_edges"], 1)
        prior.refresh_from_db()
        self.assertEqual(prior.note, "已有编辑决定")
        self.assertEqual(prior.status, ConceptRelation.Status.WITHDRAWN)
