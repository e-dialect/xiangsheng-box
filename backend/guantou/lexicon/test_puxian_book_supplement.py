import json
from io import StringIO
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
    PronunciationVariant,
    WritingForm,
)
from siteconfig.stations import root_for

from .anchors import address, attach_reviewed
from .management.commands.link_hinghwa_transcriptions import NOTE, digest, signature
from .management.commands.load_puxian_book_supplement import SCHEMA, raw_digest
from .models import (
    ConceptAlias,
    ConceptProfile,
    DictionaryEdition,
    ExpressionSource,
    SenseRelation,
    SourceRecord,
    SourceSenseAnchor,
)
from .parsing import parse_definition
from .queries import public_concepts
from .reading_plans import BOOK_NOTE, JMCH_NOTE
from .sources import DICTIONARY, JMCH, LEGACY


class BookSupplementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = root_for("pxm")
        cls.editions = {
            source: DictionaryEdition.objects.create(
                source=source, edition="synthetic", scope=cls.root, public=True
            )
            for source in (DICTIONARY, JMCH, LEGACY)
        }
        cls.concept = Concept.objects.create(code="test-taro", label="芋头")
        ConceptProfile.objects.create(concept=cls.concept, scope=cls.root, public=True)
        cls.book = cls.source(DICTIONARY, "a", "芋仔", "芋头。")
        cls.jmch = cls.source(JMCH, "10", "芋仔", "芋头。‖也叫【芋囝】。")
        cls.alias = cls.source(JMCH, "12", "芋囝", "同【芋仔】见上方。")
        cls.edge(cls.alias, cls.jmch, "同【芋仔】")
        cls.movement = cls.source(JMCH, "8", "芋仔头", "同见下方【芋仔】。")
        cls.pin = attach_reviewed(
            [cls.book.code],
            DictionaryEdition.objects.filter(pk=cls.editions[DICTIONARY].pk),
            cls.root,
            concept_code=cls.concept.code,
            label=cls.concept.label,
        )

    @classmethod
    def source(cls, source, key, word, original, ipa="u33"):
        status = "draft" if source == LEGACY else "reviewed"
        gloss = (
            original if source == LEGACY else parse_definition(original).senses[0].gloss
        )
        entry = Entry.objects.create(
            visibility=True, status=status, summary=gloss, usage_dialect=cls.root
        )
        sense = EntrySense.objects.create(entry=entry, gloss=gloss, status=status)
        writing, _ = WritingForm.objects.get_or_create(text=word, normalized_text=word)
        EntryWriting.objects.create(
            entry=entry, writing=writing, relation_type="primary", status=status
        )
        note = BOOK_NOTE if source == DICTIONARY else JMCH_NOTE
        if source != LEGACY:
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=cls.root,
                status="reviewed",
                ipa=ipa,
                usage_note=note,
            )
        raw = dict(
            zip(
                (
                    ("word", "definition", "standard_pinyin", "standard_ipa")
                    if source == LEGACY
                    else ("zi", "zou", "py", "ipa")
                ),
                (word, original, "u3", ipa),
                strict=True,
            )
        )
        record = SourceRecord.objects.create(
            edition=cls.editions[source],
            source_key=key,
            headword=word,
            kind=SourceRecord.Kind.ENTRY,
            entry=entry,
            owns_entry=source != LEGACY,
            raw=raw,
            evidence=EvidenceRecord.objects.create(
                source_type="legacy" if source == LEGACY else "book",
                original_writing=word,
                original_gloss=original,
            ),
        )
        return SourceSenseAnchor.objects.create(
            record=record,
            sense=sense,
            gloss=gloss,
            number=1,
            code=address(record, 1, gloss),
        )

    @staticmethod
    def edge(first, second, excerpt):
        relation = SenseRelation.objects.create(
            source=first.sense,
            target=second.sense,
            excerpt=excerpt,
            kind=SenseRelation.Kind.SAME_MEANING,
            status=SenseRelation.Status.PUBLISHED,
            origin=SenseRelation.Origin.DICTIONARY,
        )
        relation.evidence.add(first.record, second.record)
        return relation

    @staticmethod
    def row(anchor, role):
        record = anchor.record
        return {
            "source": record.edition.source,
            "key": record.source_key,
            "anchor": anchor.code,
            "number": anchor.number,
            "writing": record.headword,
            "role": role,
            "sha256": raw_digest(record.evidence.original_gloss),
        }

    def group(self, left, right, rule, *, new=False, code="test-taro", label="芋头"):
        return {
            "concept": {"code": code, "label": label, "new": new},
            "rule": rule,
            "sources": [left, right],
        }

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "book-supplement.json"
        self.groups = [
            self.group(
                self.row(self.book, "pin"),
                self.row(self.jmch, "link"),
                "book-agreement",
            ),
            self.group(
                self.row(self.alias, "link"), self.row(self.jmch, "prior"), "redirect"
            ),
        ]

    def run_batch(self, **options):
        self.path.write_text(
            json.dumps(
                {
                    "schema": SCHEMA,
                    "batch": "synthetic-book-review",
                    "edition": "synthetic",
                    "groups": self.groups,
                },
                ensure_ascii=False,
            )
        )
        result = StringIO()
        call_command("load_puxian_book_supplement", self.path, stdout=result, **options)
        return json.loads(result.getvalue())

    def test_annotated_source_and_one_hop_preview_apply_replay_and_revoke(self):
        self.assertEqual(self.run_batch()["counts"], {"would_add": 2})
        self.assertFalse(
            ExpressionSource.objects.filter(record=self.jmch.record).exists()
        )
        self.assertEqual(self.run_batch(apply=True)["counts"], {"added": 2})
        self.assertEqual(self.run_batch(apply=True)["counts"], {"unchanged": 2})
        self.assertEqual(self.run_batch(revoke=True)["counts"], {"would_revoke": 2})
        self.assertEqual(
            self.run_batch(revoke=True, apply=True)["counts"], {"revoked": 2}
        )
        self.assertEqual(self.run_batch(revoke=True, apply=True)["counts"], {})
        self.assertTrue(
            ExpressionSource.objects.filter(record=self.book.record).exists()
        )
        self.assertFalse(
            ExpressionSource.objects.filter(record=self.jmch.record).exists()
        )
        self.assertEqual(self.run_batch(apply=True)["counts"], {"added": 2})

    def test_final_source_digest_mismatch_rolls_back_first_group(self):
        self.groups[-1]["sources"][0]["sha256"] = "0" * 64
        with self.assertRaisesMessage(CommandError, "原文摘要不符"):
            self.run_batch(apply=True)
        self.assertFalse(
            ExpressionSource.objects.filter(record=self.jmch.record).exists()
        )
        self.jmch.refresh_from_db()
        self.assertIsNone(self.jmch.reviewed_proof_id)

    def test_identical_ipa_cannot_attach_a_different_meaning(self):
        different = self.source(JMCH, "24", "芋牌", "旧钱。")
        # Both books have the same headword and IPA but different intact definitions.
        old = self.source(DICTIONARY, "d", "芋牌", "旧木牌。")
        self.groups = [
            self.group(
                self.row(old, "link"),
                self.row(different, "link"),
                "book-agreement",
                new=True,
                code="test-old-coin",
                label="旧钱",
            )
        ]
        with self.assertRaisesMessage(CommandError, "主写法或实义不一致"):
            self.run_batch(apply=True)
        self.assertFalse(Concept.objects.filter(code="test-old-coin").exists())

    def test_same_word_and_gloss_cannot_attach_a_disputed_reading(self):
        PronunciationVariant.objects.filter(entry=self.jmch.record.entry).update(
            status="disputed"
        )
        with self.assertRaisesMessage(CommandError, "原书记音无确证或有冲突"):
            self.run_batch(apply=True)

    def test_new_public_short_label_is_reusable_and_alias_conflicts_are_preserved(self):
        first = self.source(DICTIONARY, "b", "瓷盅", "茶杯。")
        second = self.source(JMCH, "20", "瓷盅", "茶杯。")
        self.groups = [
            self.group(
                self.row(first, "link"),
                self.row(second, "link"),
                "book-agreement",
                new=True,
                code="test-teacup",
                label="茶杯",
            )
        ]
        blocking = ConceptAlias.objects.create(concept=self.concept, label="茶杯")
        with self.assertRaisesMessage(CommandError, "新概念简名须复核"):
            self.run_batch(apply=True)
        blocking.delete()
        self.assertEqual(
            self.run_batch(apply=True)["counts"], {"concepts_created": 1, "added": 2}
        )
        self.assertTrue(
            public_concepts(self.root.descendant_ids())
            .filter(code="test-teacup")
            .exists()
        )
        self.run_batch(revoke=True, apply=True)
        self.assertFalse(
            public_concepts(self.root.descendant_ids())
            .filter(code="test-teacup")
            .exists()
        )
        self.assertEqual(self.run_batch(apply=True)["counts"], {"added": 2})

    def test_upper_lower_requires_the_reverse_lexical_note(self):
        self.groups.append(
            self.group(
                self.row(self.movement, "link"),
                self.row(self.jmch, "prior"),
                "upper-lower",
            )
        )
        with self.assertRaisesMessage(CommandError, "反向附注不匹配"):
            self.run_batch(apply=True)
        self.assertFalse(
            ExpressionSource.objects.filter(record=self.jmch.record).exists()
        )

    def archive_transcription(self, key, word, original, *, book=None):
        anchor = self.source(LEGACY, key, word, original)
        note = NOTE + "different-reviewed-book"
        if book is not None:
            fingerprint = signature((word, original, "u3", "u33"))
            note = NOTE + digest(
                ["synthetic", anchor.code, book.code, self.concept.code, fingerprint]
            )
        link = EntrySenseConcept.objects.create(
            sense=anchor.sense,
            concept=self.concept,
            relation_type="exact",
            note=note,
        )
        ExpressionSource.objects.create(link=link, record=anchor.record)
        return anchor

    def test_revoke_refuses_a_dependent_archive_that_was_edited(self):
        self.run_batch(apply=True)
        archived = self.archive_transcription(
            "200",
            "芋仔",
            self.jmch.record.evidence.original_gloss,
            book=self.jmch,
        )
        EntrySense.objects.filter(pk=archived.sense_id).update(gloss="人工核订。")
        with self.assertRaisesMessage(CommandError, "关联转录已修改"):
            self.run_batch(revoke=True, apply=True)
        self.assertTrue(
            ExpressionSource.objects.filter(record=self.jmch.record).exists()
        )
        self.assertTrue(
            ExpressionSource.objects.filter(record=archived.record).exists()
        )

    def test_revoke_removes_only_archive_links_depending_on_its_own_jmch_pin(self):
        self.run_batch(apply=True)
        archived = self.archive_transcription(
            "200",
            "芋仔",
            self.jmch.record.evidence.original_gloss,
            book=self.jmch,
        )
        other = self.archive_transcription("201", "文芋仔", "芋头。")
        self.assertEqual(self.run_batch(revoke=True)["dependent_transcriptions"], 1)
        self.assertTrue(
            ExpressionSource.objects.filter(record=archived.record).exists()
        )
        self.assertEqual(
            self.run_batch(revoke=True, apply=True)["dependent_transcriptions"], 1
        )
        self.assertFalse(
            ExpressionSource.objects.filter(record=archived.record).exists()
        )
        self.assertTrue(ExpressionSource.objects.filter(record=other.record).exists())
        self.assertTrue(
            Entry.objects.filter(pk=archived.record.entry_id, status="draft").exists()
        )
