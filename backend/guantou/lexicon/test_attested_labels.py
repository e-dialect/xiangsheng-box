from io import StringIO
import os
from unittest.mock import patch
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command, CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceRecord,
    LegacyImportRecord,
    WritingForm,
)

from .anchors import prepare_anchors
from .attested_labels import META
from .models import (
    AttestedLabelBatch,
    ConceptAlias,
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    ExpressionSource,
    SourceRecord,
    SourceSenseAnchor,
)
from .sources import DICTIONARY, JMCH, LEGACY


@patch.dict(
    os.environ,
    HINGHWA_ARCHIVE_BOOK_SOURCE_ID="7654",
    HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID="7655",
)
class AttestedLabelTests(TestCase):
    @classmethod
    def source(
        cls, kind, key, headword, gloss, *, contributor=None, ipa="pa533", pinyin="ba1"
    ):
        history = kind == LEGACY
        entry = Entry.objects.create(
            summary=gloss,
            usage_dialect=cls.scope,
            status=Entry.Status.DRAFT if history else Entry.Status.REVIEWED,
        )
        sense = EntrySense.objects.create(
            entry=entry,
            gloss=gloss,
            sense_number=1,
            status=EntrySense.Status.DRAFT if history else EntrySense.Status.REVIEWED,
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text=headword),
            relation_type=EntryWriting.RelationType.PRIMARY,
        )
        if kind == JMCH:
            raw = {"zi": headword, "zou": gloss, "ipa": ipa, "py": pinyin}
        elif history:
            raw = {
                "word": headword,
                "definition": gloss,
                "standard_ipa": ipa,
                "standard_pinyin": pinyin,
            }
        else:
            raw = {"词条": headword, "释义": gloss}
        evidence = EvidenceRecord.objects.create(
            source_type=(
                EvidenceRecord.SourceType.LEGACY
                if history
                else EvidenceRecord.SourceType.BOOK
            ),
            original_writing=headword,
            original_gloss=gloss,
        )
        record = SourceRecord.objects.create(
            edition=cls.editions[kind],
            source_key=key,
            locator=key,
            kind=SourceRecord.Kind.ENTRY,
            headword=headword,
            entry=entry,
            evidence=evidence,
            raw=raw,
            owns_entry=not history,
        )
        if history and contributor is not None:
            proof = EvidenceRecord.objects.create(
                source_type=EvidenceRecord.SourceType.LEGACY,
                original_writing=headword,
                original_gloss=gloss,
                citation=f"{SOURCE_SYSTEM}:word_word:{key}",
                source_metadata={
                    "contributor_id": contributor,
                    "visibility": True,
                    "standard_ipa": ipa,
                    "standard_pinyin": pinyin,
                },
            )
            LegacyImportRecord.objects.create(
                source_system=SOURCE_SYSTEM,
                source_table="word_word",
                source_id=key,
                target_model=Entry._meta.label,
                target_id=entry.pk,
                metadata={"sense_id": sense.pk, "evidence_record_id": proof.pk},
            )
        return record, sense

    @classmethod
    def setUpTestData(cls):
        cls.scope = Dialect.objects.get(code="莆仙")
        cls.editions = {
            source: DictionaryEdition.objects.create(
                source=source,
                title=source,
                edition="2026-12-15",
                scope=cls.scope,
                public=True,
            )
            for source in (DICTIONARY, JMCH, LEGACY)
        }
        cls.source(DICTIONARY, "1", "桁", "屋顶横梁。")
        cls.source(JMCH, "1", "桁", "屋顶横梁。")
        cls.legacy, _ = cls.source(LEGACY, "201", "桁", "屋顶横梁。", contributor=7654)
        cls.source(LEGACY, "202", "桁", "屋顶横梁。", contributor=7)
        cls.source(LEGACY, "203", "桁", "屋顶横梁。", contributor=7654, ipa="different")
        cls.source(JMCH, "2", "芎蕉", "样本乙。")
        cls.source(DICTIONARY, "2", "甲", "不同写法。")
        cls.source(JMCH, "3", "乙", "不同写法。")
        cls.source(DICTIONARY, "3", "瓜", "同源重复。")
        cls.source(DICTIONARY, "4", "瓜", "同源重复。")
        cls.source(DICTIONARY, "5", "闲", "比喻放松。")
        cls.source(DICTIONARY, "6", "箩", "箩筐的总称。")
        cls.source(DICTIONARY, "7", "旧", "已有别名。")
        cls.source(DICTIONARY, "8", "变", "人工改义。")
        occupied, occupied_sense = cls.source(JMCH, "4", "锁", "已有归属。")
        cls.other = Concept.objects.create(code="editorial-other", label="编辑概念")
        EntrySenseConcept.objects.create(sense=occupied_sense, concept=cls.other)
        ConceptAlias.objects.create(concept=cls.other, label="已有别名", public=True)
        prepare_anchors(
            DictionaryEdition.objects.filter(
                pk__in=[row.pk for row in cls.editions.values()]
            )
        )
        record = SourceRecord.objects.get(
            edition=cls.editions[DICTIONARY], source_key="8"
        )
        EntrySense.objects.filter(entry_id=record.entry_id).update(
            gloss="后续编辑的新释义。"
        )

    def execute(self, *, apply=False, withdraw=False, export=True):
        output = StringIO()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            options = {
                "edition": "2026-12-15",
                "apply": apply,
                "withdraw": withdraw,
                "stdout": output,
            }
            if export:
                options["export"] = path
            call_command("index_attested_labels", **options)
            return json.loads(output.getvalue()), (
                json.loads(path.read_text()) if export else None
            )

    def test_only_unambiguous_sourced_labels_are_created_and_catalog_preview_rolls_back(
        self,
    ):
        with CaptureQueriesContext(connection) as queries:
            report, catalog = self.execute()
        self.assertLessEqual(len(queries), 45)
        self.assertEqual(report["summary"]["created"], 2)
        self.assertEqual(report["summary"]["links"], 4)
        self.assertEqual(report["summary"]["legacy_links"], 1)
        self.assertEqual(set(catalog.values()), {"屋顶横梁", "样本乙", "编辑概念"})
        self.assertFalse(AttestedLabelBatch.objects.exists())
        self.assertFalse(Concept.objects.filter(external_refs__has_key=META).exists())
        actual, persisted = self.execute(apply=True)
        self.assertEqual(persisted, catalog)
        self.assertEqual(actual["status"], "indexed")
        roof = Concept.objects.get(label="屋顶横梁")
        refs = roof.external_refs[META]
        self.assertEqual(refs["headword"], "桁")
        proofs = ExpressionSource.objects.filter(link__concept=roof)
        self.assertEqual(
            set(proofs.values_list("record__edition__source", flat=True)),
            {DICTIONARY, JMCH, LEGACY},
        )
        self.assertEqual(
            proofs.get(record__edition__source=LEGACY).record_id, self.legacy.pk
        )
        self.assertFalse(
            SourceSenseAnchor.objects.filter(reviewed_proof__isnull=False).exists()
        )
        self.assertFalse(ConceptRelation.objects.exists())
        self.assertEqual(self.execute(apply=True)[0]["status"], "existing")

    def test_withdraw_hides_owned_nodes_preserves_edits_and_cannot_restart(self):
        self.execute(apply=True)
        roof = Concept.objects.get(label="屋顶横梁")
        roof.definition = "编辑另补充了概念说明。"
        roof.save(update_fields=["definition"])
        preview, catalog = self.execute(withdraw=True)
        self.assertEqual(
            preview["summary"]["withdrawal"], {"hidden": 1, "edited_preserved": 1}
        )
        self.assertEqual(set(catalog.values()), {"屋顶横梁", "编辑概念"})
        still = ConceptProfile.objects.get(concept__label="样本乙")
        self.assertTrue(still.public)
        self.execute(apply=True, withdraw=True)
        still.refresh_from_db()
        self.assertFalse(still.public)
        self.assertTrue(ConceptProfile.objects.get(concept=roof).public)
        self.source(DICTIONARY, "9", "松", "松树。")
        prepare_anchors(
            DictionaryEdition.objects.filter(pk=self.editions[DICTIONARY].pk)
        )
        status, _ = self.execute(apply=True)
        self.assertEqual(status["status"], "withdrawn")
        self.assertFalse(Concept.objects.filter(label="松树").exists())
        self.assertEqual(AttestedLabelBatch.objects.count(), 1)

    def original_and_transcription(self, *, contributor=7654, legacy_text="示例义。"):
        book, source_sense = self.source(
            JMCH, "999", "示例甲", "示例义。", ipa="pa21ta13", pinyin="ba1da2"
        )
        history, legacy_sense = self.source(
            LEGACY,
            "133",
            "示例甲",
            legacy_text,
            contributor=contributor,
            ipa="pa21 ta13",
            pinyin="ba1 da2",
        )
        prepare_anchors(DictionaryEdition.objects.filter(scope=self.scope))
        concept = Concept.objects.create(label="示例义", code="moon")
        ConceptProfile.objects.create(concept=concept, public=True, scope=self.scope)
        link = EntrySenseConcept.objects.create(sense=source_sense, concept=concept)
        ExpressionSource.objects.create(link=link, record=book)
        return history, legacy_sense, concept

    def transcripts(self, **options):
        output = StringIO()
        call_command(
            "link_hinghwa_transcriptions",
            edition="2026-12-15",
            stdout=output,
            **options,
        )
        return json.loads(output.getvalue())

    def test_only_verified_book_duplicates_get_a_reversible_link(self):
        record, sense, concept = self.original_and_transcription()
        preview = self.transcripts()
        self.assertEqual(preview["changes"], 1)
        self.assertFalse(sense.concept_links.exists())
        with self.assertRaises(CommandError):
            self.transcripts(apply=True, expect="wrong")
        self.assertFalse(sense.concept_links.exists())
        self.transcripts(apply=True, expect=preview["sha256"])
        proof = ExpressionSource.objects.get(record=record)
        self.assertEqual(proof.link.concept, concept)
        self.assertEqual(proof.link.sense_id, sense.pk)
        self.assertEqual(self.transcripts(apply=True)["changes"], 0)
        sense.refresh_from_db()
        self.assertEqual(sense.status, EntrySense.Status.DRAFT)
        self.assertEqual(self.transcripts(apply=True, withdraw=True)["changes"], 1)
        self.assertFalse(sense.concept_links.exists())
        self.assertEqual(EntrySenseConcept.objects.filter(concept=concept).count(), 1)

    def test_old_one_sense_anchor_does_not_export_the_first_meaning_to_a_whole_transcript(
        self,
    ):
        from .parsing import parse_definition

        raw = "①首个意义：～甲|②第二个意义：～乙。"
        book, first = self.source(JMCH, "777", "试词", raw)
        _, whole = self.source(LEGACY, "778", "试词", raw, contributor=7654)
        # An import made before the two example fields were recognised
        # left the unsplit draft anchored at number one.
        first.gloss = book.entry.summary = "首个意义"
        first.save(update_fields=["gloss"])
        book.entry.save(update_fields=["summary"])
        editions = DictionaryEdition.objects.filter(
            scope=self.scope, source__in=(JMCH, LEGACY)
        )
        with patch(
            "lexicon.anchors.parse_source_definition",
            side_effect=lambda source, text: parse_definition(text),
        ):
            prepare_anchors(editions)
        self.assertEqual(prepare_anchors(editions), 2)
        self.assertTrue(
            SourceSenseAnchor.objects.filter(sense=whole, number=1).exists()
        )
        self.execute(apply=True)
        self.assertTrue(first.concept_links.exists())
        self.assertFalse(whole.concept_links.exists())
        preview = self.transcripts()
        self.assertEqual(preview["changes"], 0)
        self.assertFalse(whole.concept_links.exists())

    def test_protects_existing_editorial_record_and_refuses_changed_origins(self):
        record, sense, concept = self.original_and_transcription()
        self.transcripts(apply=True)
        sense.gloss = "已另行修订"
        sense.save()
        with self.assertRaises(CommandError):
            self.transcripts(apply=True, withdraw=True)
        self.assertTrue(sense.concept_links.filter(concept=concept).exists())
        sense.concept_links.update(note="编辑确认")
        report = self.transcripts(apply=True, withdraw=True)
        self.assertEqual(report["changes"], 0)
        self.assertEqual(
            ExpressionSource.objects.get(record=record).link.note, "编辑确认"
        )

    def test_missing_archive_roles_do_not_identify_a_book_contributor(self):
        self.original_and_transcription()
        with patch.dict(os.environ, HINGHWA_ARCHIVE_BOOK_SOURCE_ID=""):
            self.assertEqual(self.transcripts()["changes"], 0)

    def test_different_contributor_not_a_transcription(self):
        self.original_and_transcription(contributor=3)
        self.assertEqual(self.transcripts(apply=True)["changes"], 0)

    def test_different_gloss_not_a_transcription(self):
        self.original_and_transcription(legacy_text="其他义。")
        self.assertEqual(self.transcripts(apply=True)["changes"], 0)

    def test_homographs_and_changed_readings_are_not_folded(self):
        record, sense, _ = self.original_and_transcription()
        self.source(JMCH, "998", "示例甲", "示例义。", ipa="pa21ta13", pinyin="ba1da2")
        self.assertEqual(self.transcripts()["changes"], 0)
        self.assertFalse(sense.concept_links.exists())
