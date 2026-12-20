import json
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from guantou.models import (
    AdministrativePlace,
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

from .anchors import address, attach_reviewed
from .models import (
    ConceptProfile,
    DictionaryEdition,
    ExpressionSource,
    SourceRecord,
    SourceSenseAnchor,
)
from .queries import public_expression_links
from .sources import JMCH, LEGACY


class PuxianExactSourceSupplementTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.manifest_path = Path(folder.name) / "manifest.json"
        self.root = Dialect.objects.get(code="莆仙", parent__code="闽")
        place = AdministrativePlace.objects.create(
            code="supplement-fixture",
            name="笏石街道样例",
            full_name="验收样例地点",
            level="town",
            coverage=self.root,
            longitude=119.0,
            latitude=25.4,
            source="synthetic test fixture",
        )
        place.dialects.add(self.root)
        self.concept = Concept.objects.create(code="test-loofah", label="样本甲")
        ConceptProfile.objects.create(
            concept=self.concept, scope=self.root, public=True
        )
        existing_entry = Entry.objects.create(
            usage_dialect=self.root, status=Entry.Status.REVIEWED
        )
        existing_sense = EntrySense.objects.create(
            entry=existing_entry, status=EntrySense.Status.REVIEWED, gloss="样本甲。"
        )
        EntrySenseConcept.objects.create(
            sense=existing_sense, concept=self.concept, relation_type="exact"
        )
        self.reviewed, reviewed_row = self.source(JMCH, "01")
        self.archived, archived_row = self.source(LEGACY, "02")
        self.unrelated, _ = self.source(LEGACY, "03")
        self.expected_audio = self.recording(self.archived.record.entry_id, place)
        self.unrelated_audio = self.recording(self.unrelated.record.entry_id, place)
        self.manifest = {
            "schema": "hinghwa-exact-source-links-v1",
            "batch": "fixture-loofah",
            "edition": "test-edition",
            "concept": {"code": self.concept.code, "label": self.concept.label},
            "entries": [reviewed_row, archived_row],
        }

    def source(self, source, key):
        legacy = source == LEGACY
        state = "draft" if legacy else "reviewed"
        edition, _ = DictionaryEdition.objects.get_or_create(
            source=source,
            edition="test-edition",
            defaults={
                "title": "书证样例",
                "scope": self.root,
                "public": True,
                "checksum": "0" * 64,
            },
        )
        entry = Entry.objects.create(
            usage_dialect=self.root, status=state, summary="样本甲。"
        )
        sense = EntrySense.objects.create(entry=entry, gloss="样本甲。", status=state)
        writing, _ = WritingForm.objects.get_or_create(
            text="菜瓜", normalized_text="菜瓜"
        )
        EntryWriting.objects.create(
            entry=entry, writing=writing, relation_type="primary", status=state
        )
        record = SourceRecord.objects.create(
            edition=edition,
            source_key=key,
            entry=entry,
            headword="菜瓜",
            kind=SourceRecord.Kind.ENTRY,
            owns_entry=not legacy,
            raw={},
            evidence=EvidenceRecord.objects.create(
                source_type="legacy" if legacy else "book", original_gloss="样本甲。"
            ),
        )
        anchor = SourceSenseAnchor.objects.create(
            record=record,
            sense=sense,
            number=1,
            gloss=sense.gloss,
            code=address(record, 1, sense.gloss),
        )
        return anchor, {
            "source": source,
            "key": key,
            "anchor": anchor.code,
            "writing": "菜瓜",
            "original_gloss": "样本甲。",
            "mode": "legacy-draft" if legacy else "reviewed",
        }

    def recording(self, entry_id, place):
        audio = Recording.objects.create(
            usage_dialect=self.root,
            recorded_place=place,
            status="published",
            visibility=True,
            publication_consent="public-display-v1",
            audio_url="https://example.test/fixture.mp3",
        )
        RecordingEntryLink.objects.create(
            recording=audio, entry_id=entry_id, status="accepted"
        )
        return audio

    def load(self, **options):
        self.manifest_path.write_text(
            json.dumps(self.manifest, ensure_ascii=False), encoding="utf-8"
        )
        report = StringIO()
        call_command(
            "load_puxian_exact_sources", self.manifest_path, stdout=report, **options
        )
        return [row["status"] for row in json.loads(report.getvalue())["results"]]

    def exact_sources(self):
        return public_expression_links(self.root.descendant_ids()).filter(
            concept=self.concept, relation_type="exact"
        )

    def recording_ids_on_map(self):
        response = self.client.get(
            "/lexicon/atlas/", {"concept": self.concept.pk, "layer": "recording"}
        )
        self.assertEqual(response.status_code, 200, response.content)
        return {
            identifier
            for point in response.json()["points"]
            for identifier in point["recording_ids"]
        }

    def test_preview_apply_and_replay_preserve_source_states_and_only_map_the_explicit_archive(
        self,
    ):
        self.assertEqual(self.load(), ["would_add", "would_add"])
        self.assertEqual(self.exact_sources().count(), 1)
        self.assertFalse(self.recording_ids_on_map())
        self.assertEqual(self.load(apply=True), ["added", "added"])
        self.assertEqual(self.load(apply=True), ["unchanged", "unchanged"])
        self.assertEqual(self.exact_sources().count(), 3)
        self.assertEqual(self.recording_ids_on_map(), {self.expected_audio.pk})
        self.archived.refresh_from_db()
        self.reviewed.refresh_from_db()
        self.assertEqual(self.archived.sense.status, "draft")
        self.assertEqual(self.archived.record.entry.status, "draft")
        self.assertIsNone(self.archived.reviewed_proof_id)
        self.assertIsNotNone(self.reviewed.reviewed_proof_id)

    def test_legacy_polysemy_rolls_back_the_whole_batch(self):
        EntrySense.objects.create(
            entry_id=self.archived.record.entry_id,
            sense_number=2,
            gloss="另义。",
            status="draft",
        )
        with self.assertRaisesMessage(CommandError, "主写法或唯一义项不匹配"):
            self.load(apply=True)
        self.assertEqual(self.exact_sources().count(), 1)
        self.reviewed.refresh_from_db()
        self.assertIsNone(self.reviewed.reviewed_proof_id)

    def test_changed_primary_form_or_original_text_is_rejected(self):
        form = EntryWriting.objects.get(entry_id=self.archived.record.entry_id)
        alt, _ = WritingForm.objects.get_or_create(
            text="另一写法", normalized_text="另一写法"
        )
        old = form.writing_id
        form.writing = alt
        form.save(update_fields=["writing"])
        with self.assertRaisesMessage(CommandError, "主写法或唯一义项不匹配"):
            self.load(apply=True)
        EntryWriting.objects.filter(pk=form.pk).update(writing_id=old)
        EvidenceRecord.objects.filter(pk=self.archived.record.evidence_id).update(
            original_gloss="另外的释义。"
        )
        with self.assertRaisesMessage(CommandError, "主写法或唯一义项不匹配"):
            self.load(apply=True)
        self.assertEqual(self.exact_sources().count(), 1)

    def test_existing_other_concept_is_untouched(self):
        alternative = Concept.objects.create(code="test-other", label="另一概念")
        EntrySenseConcept.objects.create(
            sense=self.archived.sense, concept=alternative, relation_type="exact"
        )
        with self.assertRaisesMessage(CommandError, "已有其他精确概念"):
            self.load(apply=True)
        self.assertTrue(
            EntrySenseConcept.objects.filter(
                concept=alternative, sense=self.archived.sense
            ).exists()
        )
        self.assertEqual(self.exact_sources().count(), 1)

    def test_revoke_removes_managed_proof_and_leaves_an_independent_review(self):
        attach_reviewed(
            [self.reviewed.code],
            DictionaryEdition.objects.filter(pk=self.reviewed.record.edition_id),
            self.root,
            concept_code=self.concept.code,
            label=self.concept.label,
        )
        self.assertEqual(self.load(apply=True), ["unchanged", "added"])
        self.assertEqual(self.load(revoke=True), ["not_managed", "would_revoke"])
        self.assertEqual(self.recording_ids_on_map(), {self.expected_audio.pk})
        self.assertEqual(self.load(revoke=True, apply=True), ["not_managed", "revoked"])
        self.assertEqual(
            self.load(revoke=True, apply=True), ["not_managed", "not_managed"]
        )
        self.assertEqual(self.exact_sources().count(), 2)
        self.assertFalse(self.recording_ids_on_map())
        self.reviewed.refresh_from_db()
        self.assertIsNotNone(self.reviewed.reviewed_proof_id)
        self.assertFalse(
            ExpressionSource.objects.filter(record=self.archived.record).exists()
        )

    def test_own_reviewed_proof_is_cleared_when_revoked(self):
        self.load(apply=True)
        self.assertEqual(self.load(revoke=True, apply=True), ["revoked", "revoked"])
        self.reviewed.refresh_from_db()
        self.assertIsNone(self.reviewed.reviewed_proof_id)
        self.assertEqual(self.exact_sources().count(), 1)
