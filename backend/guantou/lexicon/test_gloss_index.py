import json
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
    EntryWriting,
    EvidenceRecord,
    WritingForm,
)
from .anchors import address
from .models import DictionaryEdition, SourceRecord, SourceSenseAnchor, ConceptRelation
from .sources import JMCH, DICTIONARY


class GlossIndexTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "decision.json"
        root = Dialect.objects.get(code="莆仙", parent__code="闽")
        self.codes = []
        for source, form in [(DICTIONARY, "甲瓜"), (JMCH, "乙瓜")]:
            edition = DictionaryEdition.objects.create(
                source=source,
                edition="fixture",
                scope=root,
                title="书证示例",
                public=True,
                checksum="a" * 64,
            )
            entry = Entry.objects.create(
                usage_dialect=root, status="reviewed", summary="瓜果。"
            )
            sense = EntrySense.objects.create(
                entry=entry, gloss=entry.summary, status="reviewed"
            )
            EntryWriting.objects.create(
                entry=entry,
                writing=WritingForm.objects.create(text=form, normalized_text=form),
                relation_type="primary",
                status="reviewed",
            )
            record = SourceRecord.objects.create(
                edition=edition,
                source_key="01",
                entry=entry,
                headword=form,
                kind="entry",
                raw={},
                evidence=EvidenceRecord.objects.create(
                    source_type="book", original_gloss=sense.gloss
                ),
            )
            anchor = SourceSenseAnchor.objects.create(
                record=record,
                sense=sense,
                number=1,
                gloss=sense.gloss,
                code=address(record, 1, sense.gloss),
                cue="瓜果",
            )
            self.codes.append(anchor.code)
            self.last = anchor
        self.group = {
            "label": "瓜果",
            "anchors": self.codes,
            "n": 1,
            "scores": [0.94] * 4,
        }
        self.data = {
            "input_sha256": "f" * 64,
            "edition": "fixture",
            "judges": [
                {"version": f"fixture-{i}", "sha256": str(i) * 64} for i in range(4)
            ],
            "groups": [self.group],
        }

    def execute(self, apply=True, withdraw=False):
        self.path.write_text(json.dumps(self.data))
        out = StringIO()
        call_command(
            "index_puxian_glosses",
            str(self.path),
            apply=apply,
            withdraw=withdraw,
            stdout=out,
        )
        return json.loads(out.getvalue())

    def test_replay_preserves_ids_without_creating_editorial_votes_or_edges(self):
        self.assertEqual(self.execute(False)["new_links"], 2)
        self.assertFalse(Concept.objects.filter(label="瓜果").exists())
        self.assertEqual(self.execute()["changed"], 1)
        concept = Concept.objects.get(label="瓜果")
        self.assertEqual(self.execute()["new_links"], 0)
        self.assertEqual(EntrySenseConcept.objects.filter(concept=concept).count(), 2)
        self.assertFalse(
            SourceSenseAnchor.objects.filter(reviewed_proof__isnull=False).exists()
        )
        self.assertFalse(ConceptRelation.objects.exists())
        self.assertEqual(self.execute(withdraw=True)["changed"], 1)
        self.assertFalse(concept.lexicon_profile.public)
        with self.assertRaises(CommandError):
            self.execute()

    def test_missing_or_conflicting_votes_fail_closed(self):
        for scores in [[0.95] * 3, [0.99, 0.89, 0.94, 0.96], [1, True, 0.98, 0.93]]:
            self.group["scores"] = scores
            with self.assertRaises(CommandError):
                self.execute()
        self.group["scores"] = [0.95] * 4
        self.data["judges"][0]["version"] = "fixture-1"
        with self.assertRaises(CommandError):
            self.execute()
        self.assertFalse(Concept.objects.filter(label="瓜果").exists())

    def test_refuse_changed_evidence_and_hidden_or_stale_senses(self):
        prior = self.last.record.evidence
        self.last.record.evidence = EvidenceRecord.objects.create(
            source_type="book", original_gloss="旧义改动"
        )
        self.last.record.save(update_fields=["evidence"])
        with self.assertRaises(CommandError):
            self.execute()
        self.last.record.evidence = prior
        self.last.record.save(update_fields=["evidence"])
        self.last.record.entry.visibility = False
        self.last.record.entry.save()
        with self.assertRaises(CommandError):
            self.execute()
        self.last.record.entry.visibility = True
        self.last.record.entry.save()
        self.last.sense.status = "draft"
        self.last.sense.save()
        with self.assertRaises(CommandError):
            self.execute()

    def test_replay_does_not_reinstate_a_manually_removed_link(self):
        self.execute()
        EntrySenseConcept.objects.filter(sense=self.last.sense).delete()
        with self.assertRaises(CommandError):
            self.execute()
        self.assertFalse(
            EntrySenseConcept.objects.filter(sense=self.last.sense).exists()
        )
