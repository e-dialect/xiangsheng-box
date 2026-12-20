from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from guantou.models import (
    Concept,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceRecord,
    WritingForm,
)
from siteconfig.stations import root_for

from .anchors import address
from .models import (
    ConceptProfile,
    DictionaryEdition,
    ExpressionSource,
    SenseRelation,
    SourceRecord,
    SourceSenseAnchor,
)
from .parsing import parse_definition
from .queries import public_expression_links
from .redirect_sources import anchor_data, generate, pure_reference
from .sources import JMCH


class RedirectSourceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.scope = root_for("pxm")
        cls.edition = DictionaryEdition.objects.create(
            source=JMCH,
            edition="tests",
            scope=cls.scope,
            public=True,
        )
        cls.source = cls.anchor("90", "涵沟槽", "同【沟槽】在第68页。")
        cls.target = cls.anchor("250", "沟槽", "水沟：～有水。‖也叫【涵沟槽】。")
        cls.concept = Concept.objects.create(code="fixture-drain", label="水沟")
        ConceptProfile.objects.create(concept=cls.concept, public=True, scope=cls.scope)
        cls.existing, cls.proof = cls.link(cls.concept, cls.target)
        cls.relation = cls.edge(cls.source, cls.target, "同【沟槽】")

    @classmethod
    def anchor(cls, key, writing, original):
        sense_text = parse_definition(original).senses[0].gloss
        entry = Entry.objects.create(
            summary=sense_text,
            status=Entry.Status.REVIEWED,
            usage_dialect=cls.scope,
            visibility=True,
        )
        sense = EntrySense.objects.create(
            entry=entry, gloss=sense_text, status=EntrySense.Status.REVIEWED
        )
        form, _ = WritingForm.objects.get_or_create(
            text=writing, normalized_text=writing
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=form,
            relation_type=EntryWriting.RelationType.PRIMARY,
            status=EntryWriting.Status.REVIEWED,
        )
        record = SourceRecord.objects.create(
            edition=cls.edition,
            source_key=key,
            kind=SourceRecord.Kind.ENTRY,
            headword=writing,
            entry=entry,
            raw={},
            evidence=EvidenceRecord.objects.create(
                source_type="book", original_gloss=original
            ),
        )
        return SourceSenseAnchor.objects.create(
            record=record,
            sense=sense,
            number=1,
            gloss=sense_text,
            code=address(record, 1, sense_text),
        )

    @staticmethod
    def edge(source, target, text, kind=SenseRelation.Kind.SAME_MEANING):
        edge = SenseRelation.objects.create(
            source=source.sense,
            target=target.sense,
            kind=kind,
            origin=SenseRelation.Origin.DICTIONARY,
            status=SenseRelation.Status.PUBLISHED,
            excerpt=text,
        )
        edge.evidence.add(source.record, target.record)
        return edge

    @staticmethod
    def link(concept, anchor):
        rel = EntrySenseConcept.objects.create(
            sense=anchor.sense,
            concept=concept,
            relation_type=EntrySenseConcept.RelationType.EXACT,
        )
        return rel, ExpressionSource.objects.create(link=rel, record=anchor.record)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "redirects.json"
        self.edge_path = Path(directory.name) / "edges.json"
        self.snapshot = {
            "kind": "same_meaning",
            "source_code": self.source.code,
            "target_code": self.target.code,
            "x": self.source.record.headword,
            "y": self.target.record.headword,
            "a": self.source.gloss,
            "b": self.target.gloss,
            "ca": None,
            "cb": self.concept.label,
            "excerpt": self.relation.excerpt,
        }
        self.edges = [self.snapshot]
        self.edge_path.write_text(json.dumps(self.edges), encoding="utf-8")

    def run_command(self, **options):
        output = StringIO()
        call_command(
            "load_puxian_redirect_sources",
            self.path,
            stdout=output,
            **options,
        )
        return json.loads(output.getvalue())

    def make_manifest(self):
        result = self.run_command(
            from_edges=self.edge_path, edition="tests", batch="fixture"
        )
        self.assertEqual(result, {"accepted": 1, "candidates": 1})
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_generation_preview_apply_replay_and_only_withdraw_batch_ownership(self):
        manifest = self.make_manifest()
        self.assertEqual(
            manifest["entries"][0]["target"]["original_gloss"],
            "水沟：～有水。‖也叫【涵沟槽】。",
        )
        self.assertEqual(self.run_command()["counts"], {"would_add": 1})
        self.assertEqual(EntrySenseConcept.objects.count(), 1)
        self.assertEqual(self.run_command(apply=True)["counts"], {"added": 1})
        self.assertEqual(self.run_command(apply=True)["counts"], {"unchanged": 1})
        self.assertEqual(self.make_manifest(), manifest)
        public = public_expression_links(self.scope.descendant_ids()).filter(
            concept=self.concept
        )
        self.assertEqual(
            set(public.values_list("sense_id", flat=True)),
            {self.source.sense_id, self.target.sense_id},
        )
        self.source.refresh_from_db()
        self.assertIsNone(self.source.reviewed_proof_id)
        self.assertEqual(self.run_command(revoke=True)["counts"], {"would_revoke": 1})
        self.assertEqual(
            self.run_command(revoke=True, apply=True)["counts"], {"revoked": 1}
        )
        self.assertEqual(
            self.run_command(revoke=True, apply=True)["counts"], {"not_managed": 1}
        )
        self.assertTrue(ExpressionSource.objects.filter(pk=self.proof.pk).exists())
        self.assertTrue(SenseRelation.objects.filter(pk=self.relation.pk).exists())
        self.assertEqual(list(Concept.objects.all()), [self.concept])

    def test_declines_numbered_regional_multiple_targets_and_substantive_variants(self):
        self.assertIsNotNone(pure_reference("义同“沟槽”。"))
        self.assertIsNotNone(pure_reference("同【沟槽】见下方。"))
        for value in (
            "参看“沟槽”。",
            "也说【沟槽】。",
            "同【沟槽】，还可指水道。",
            "同【沟槽】，【水道】。",
            "同【沟槽、水道】。",
            "义同“沟槽”②。",
            "〔莆〕义同“沟槽”。",
            "义同“沟槽”。‖◆另见“水道”。",
            "水沟。‖义同“沟槽”。",
        ):
            with self.subTest(value=value):
                self.assertIsNone(pure_reference(value))

    def test_changed_target_evidence_aborts_batch_and_leaves_existing_concepts(self):
        manifest = self.make_manifest()
        alias = self.anchor("202", "深水槽", "同【沟槽】。")
        self.edge(alias, self.target, "同【沟槽】")
        displaced = deepcopy(manifest["entries"][0])
        displaced["source"] = anchor_data(alias)
        displaced["target"]["original_gloss"] = "异义。"
        manifest["entries"].append(displaced)
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(CommandError):
            self.run_command(apply=True)
        self.assertEqual(EntrySenseConcept.objects.count(), 1)
        self.assertEqual(ExpressionSource.objects.count(), 1)

    def test_ambiguity_conflicts_missing_proof_and_snapshot_mismatch(self):
        self.make_manifest()
        other = self.anchor("280", "库内别词", "不同对象。")
        other_concept = Concept.objects.create(code="other-fixture", label="别义")
        self.link(other_concept, other)
        self.edge(other, self.source, "义同“涵沟槽”")
        with self.assertRaisesMessage(CommandError, "反向书证冲突"):
            self.run_command(apply=True)
        SenseRelation.objects.filter(source=other.sense).delete()
        wrong = dict(self.snapshot, b="更改后的释义。")
        generated, stats = generate([wrong], edition="tests", batch="fixture")
        self.assertEqual(generated["entries"], [])
        self.assertEqual(stats["snapshot_mismatch"], 1)
        self.proof.delete()
        with self.assertRaisesMessage(CommandError, "缺少原书"):
            self.run_command(apply=True)
        self.link(other_concept, self.target)
        with self.assertRaisesMessage(CommandError, "没有唯一"):
            self.run_command(apply=True)

    def test_revoke_preserves_subsequent_editor_review(self):
        self.make_manifest()
        self.run_command(apply=True)
        self.source.reviewed_proof = ExpressionSource.objects.get(
            record=self.source.record
        )
        self.source.save(update_fields=["reviewed_proof"])
        self.assertEqual(
            self.run_command(apply=True, revoke=True)["counts"],
            {"retained_reviewed": 1},
        )
        self.assertEqual(EntrySenseConcept.objects.count(), 2)

    def test_duplicate_headword_and_multiple_senses_block_replay(self):
        self.make_manifest()
        duplicate = self.anchor("251", "沟槽", "另一同形义项。")
        with self.assertRaisesMessage(CommandError, "不能唯一定位"):
            self.run_command(apply=True)
        duplicate.delete()
        SourceRecord.objects.filter(source_key="251", edition=self.edition).delete()
        EntrySense.objects.create(
            entry=self.target.sense.entry, sense_number=2, gloss="另一义项。"
        )
        with self.assertRaisesMessage(CommandError, "唯一义项不匹配"):
            self.run_command(apply=True)

    def test_conflicting_reciprocal_locator_and_spelling_are_rejected(self):
        for note in ("也叫【檐水沟】见下方。", "也叫【檐水道】。"):
            with self.subTest(note=note):
                alternate = self.anchor("300", "天沟", f"檐沟。‖{note}")
                source = self.anchor("92", "檐水沟", "同【天沟】见下方。")
                relation = self.edge(source, alternate, "同【天沟】")
                _, proof = self.link(self.concept, alternate)
                edges = [
                    {
                        "kind": "same_meaning",
                        "source_code": source.code,
                        "target_code": alternate.code,
                        "x": "檐水沟",
                        "y": "天沟",
                        "a": source.gloss,
                        "b": alternate.gloss,
                        "ca": None,
                        "cb": self.concept.label,
                        "excerpt": "同【天沟】",
                    }
                ]
                manifest, stats = generate(edges, edition="tests", batch="fixture")
                self.assertEqual(manifest["entries"], [])
                self.assertEqual(stats["目标附记未明确回指此写法，或回指方向有冲突"], 1)
                relation.delete()
                proof.link.delete()
                for anchor in (source, alternate):
                    record = anchor.record
                    anchor.delete()
                    record.delete()
