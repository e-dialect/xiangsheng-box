import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from lexicon.models import DictionaryEdition, SourceRecord, SourceSenseAnchor

from .models import (
    Concept,
    CurationAction,
    CuratorGrant,
    Dialect,
    Entry,
    EntryBookmark,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    UsageAttestation,
    WritingForm,
)


@override_settings(ENVIRONMENT="test")
class OrthographyMergeTests(TestCase):
    def setUp(self):
        self.place = Dialect.objects.create(name="合成", code="synthetic")
        self.user = User.objects.create_user("synthetic")
        self.grant = CuratorGrant.objects.create(
            user=self.user,
            role=CuratorGrant.Role.LEXICAL,
            granted_by=self.user,
            reason="演练",
        )
        self.concept = Concept.objects.create(code="synthetic", label="演练")
        self.entries = [
            self.member(w) for w in ("刣魚", "杀魚", "台\U000e0100魚", "刣𩵼", "□魚")
        ]
        self.ids = [e.pk for e in self.entries]
        self.primary = self.entries[1]
        tmp = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "manifest.json"

    def member(self, text):
        entry = Entry.objects.create(
            usage_dialect=self.place, summary="合成释义", status="reviewed"
        )
        form = WritingForm.objects.create(text=text)
        EntryWriting.objects.create(
            entry=entry,
            writing=form,
            relation_type="primary",
            status="reviewed",
            note=text,
        )
        variant = PronunciationVariant.objects.create(
            entry=entry,
            dialect=self.place,
            ipa="tai² hi²",
            status="reviewed",
        )
        sense = EntrySense.objects.create(
            entry=entry,
            gloss="合成释义",
            status="reviewed",
            bound_pronunciation=variant,
        )
        EntrySenseConcept.objects.create(sense=sense, concept=self.concept)
        rec = Recording.objects.create(
            usage_dialect=self.place,
            original_gloss=text,
            status="published",
            publication_consent="public-display-v1",
            audio_url="https://example.test/synthetic.wav",
            visibility=True,
        )
        link = RecordingEntryLink.objects.create(
            entry=entry,
            recording=rec,
            status="accepted",
            sense=sense,
        )
        UsageAttestation.objects.create(entry=entry, dialect=self.place)
        evidence = EvidenceRecord.objects.create(
            source_type="book",
            original_writing=text,
            original_gloss=entry.summary,
        )
        for field, obj in (
            ("entry", entry),
            ("sense", sense),
            ("pronunciation_variant", variant),
        ):
            EvidenceLink.objects.create(evidence=evidence, **{field: obj})
        # A book excerpt must not depend on a recording's publication consent.
        statement = EvidenceRecord.objects.create(
            source_type="user_statement",
            original_writing=text,
            original_gloss=entry.summary,
        )
        EvidenceLink.objects.create(evidence=statement, recording=rec)
        EvidenceLink.objects.create(evidence=statement, recording_entry_link=link)
        edition = DictionaryEdition.objects.create(
            source=f"synthetic-{entry.pk}",
            title="演练",
            edition="1",
            public=True,
            scope=self.place,
        )
        SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            kind="entry",
            headword=text,
            locator="1",
            raw={"text": text},
            entry=entry,
            evidence=evidence,
        )
        return entry

    def command(self, *args):
        output = StringIO()
        call_command("apply_orthography_clusters", *map(str, args), stdout=output)
        return json.loads(output.getvalue())

    def preview(self):
        return self.command("--preview", *self.ids, "--primary-id", self.primary.pk)

    def reviewed(self):
        data = self.preview()
        data["clusters"][0].update(
            reviewer_id=self.user.pk,
            reason="逐一核对五书原文，确认为同一词",
            confirmed_same_lexeme=True,
        )
        return data

    def submit(self, data, *flags):
        self.path.write_text(json.dumps(data), encoding="utf-8")
        return self.command("--manifest", self.path, *flags)

    def test_cli_preview_dry_run_rebind_and_replay(self):
        originals = list(EvidenceRecord.objects.values())
        recordings = list(Recording.objects.values())
        rows = list(
            EntryWriting.objects.order_by("pk").values_list("pk", "writing_id", "note")
        )
        with CaptureQueriesContext(connection) as queries:
            manifest = self.reviewed()
            self.assertEqual(self.submit(manifest)[0]["status"], "dry_run")
        self.assertFalse(
            any(
                q["sql"].startswith(("UPDATE", "DELETE", "INSERT", "REPLACE"))
                for q in queries
            )
        )
        self.assertEqual(
            self.submit(manifest, "--apply-synthetic")[0]["status"], "applied"
        )
        self.assertEqual(
            self.submit(manifest, "--apply-synthetic")[0]["status"], "already_applied"
        )
        audit = CurationAction.objects.get(target_id=self.primary.pk)
        self.primary.refresh_from_db()
        receipt = self.primary.metadata["orthography_rehearsal_v1"]
        self.assertEqual(receipt["action_id"], audit.pk)
        self.assertEqual(
            set(receipt["origins"]["lexicon.SourceRecord"].values()),
            set(self.ids) - {self.primary.pk},
        )
        self.assertEqual(audit.grant, self.grant)
        self.assertEqual(audit.evidence.count(), 10)
        self.assertEqual(len(audit.before_snapshot["sources"]), 4)
        self.assertEqual(
            Entry.objects.filter(
                canonical_entry=self.primary, status="redirected"
            ).count(),
            4,
        )
        self.assertEqual(list(EvidenceRecord.objects.values()), originals)
        self.assertEqual(list(Recording.objects.values()), recordings)
        self.assertEqual(
            list(
                EntryWriting.objects.order_by("pk").values_list(
                    "pk", "writing_id", "note"
                )
            ),
            rows,
        )
        self.assertEqual(
            self.primary.entry_writings.filter(relation_type="alternate").count(), 4
        )
        self.assertEqual(EvidenceLink.objects.count(), 25)
        for model in (
            SourceRecord,
            EntryWriting,
            EntrySense,
            PronunciationVariant,
            RecordingEntryLink,
            UsageAttestation,
            EvidenceLink,
        ):
            self.assertEqual(model.objects.filter(entry=self.primary).count(), 5, model)
        self.assertEqual(
            list(self.primary.senses.values_list("sense_number", flat=True)),
            [1, 2, 3, 4, 5],
        )
        for link in RecordingEntryLink.objects.select_related(
            "sense", "sense__bound_pronunciation"
        ):
            self.assertEqual(link.sense.entry, self.primary)
            self.assertEqual(link.sense.bound_pronunciation.entry, self.primary)
        self.primary.senses.update(gloss="变更")
        with self.assertRaisesRegex(CommandError, "归并后数据"):
            self.submit(manifest, "--apply-synthetic")

    def test_api_search_keeps_only_attested_forms_and_reviewed_labels(self):
        EntryWriting.objects.filter(entry=self.entries[0]).update(
            verified_form_type="proposed", type_note="合成考证，仅拟测"
        )
        WritingForm.objects.filter(text="刣𩵼").update(form_type="orthographic")
        self.submit(self.reviewed(), "--apply-synthetic")
        response = self.client.get("/entries/", {"writing": "刣𩵼"})
        self.assertEqual(response.status_code, 200)
        (card,) = response.data["results"]
        self.assertEqual(card["id"], self.primary.pk)
        self.assertEqual(card["display_writing"], "杀魚")
        self.assertEqual(
            card["matched_writing"],
            {
                "text": "刣𩵼",
                "form_type": "unclassified",
                "is_verified_type": False,
            },
        )
        forms = {row["text"]: row for row in card["display_writings"]}
        self.assertEqual(
            set(forms),
            set(EvidenceRecord.objects.values_list("original_writing", flat=True)),
        )
        self.assertEqual(forms["刣魚"]["type_note"], "合成考证，仅拟测")
        self.assertEqual(forms["□魚"]["form_type"], "missing_glyph")
        self.assertTrue(
            all(
                row["source_count"] == 2 and row["recording_count"] == 1
                for row in forms.values()
            )
        )
        detail = self.client.get(f"/entries/{self.primary.pk}/").data
        originals = [
            claim["original_writing"]
            for sense in detail["senses"]
            for claim in sense["evidence_summary"]["supports"]
        ]
        self.assertCountEqual(originals, forms.keys())
        self.assertEqual(
            self.client.get("/entries/", {"writing": "杀𩵼"}).data["count"], 0
        )

    def test_machine_report_missing_confirmation_wrong_reviewer_or_stale(self):
        with self.assertRaisesRegex(CommandError, "人工确认清单"):
            self.submit(
                {"schema": "orthography-candidates/v1", "clusters": [{}]},
                "--apply-synthetic",
            )
        data = self.reviewed()
        for changes in (
            {"confirmed_same_lexeme": 1},
            {"reason": ""},
            {"evidence_ids": []},
            {"reviewer_id": User.objects.create_user("reader").pk},
            {"primary_id": self.ids[0]},
        ):
            with self.subTest(changes=changes), self.assertRaises(CommandError):
                self.submit(
                    {**data, "clusters": [{**data["clusters"][0], **changes}]},
                    "--apply-synthetic",
                )
        EntryWriting.objects.filter(entry=self.primary).update(note="已修订")
        with self.assertRaisesRegex(CommandError, "快照"):
            self.submit(data, "--apply-synthetic")
        self.assertFalse(CurationAction.objects.exists())

    def test_whole_batch_rollback_on_second_cluster(self):
        data = self.reviewed()
        data["clusters"] *= 2
        with self.assertRaisesRegex(CommandError, "多个簇"):
            self.submit(data, "--apply-synthetic")
        self.assertFalse(CurationAction.objects.exists())
        self.assertEqual(Entry.objects.filter(status="reviewed").count(), 5)
        self.assertEqual(
            EntryWriting.objects.filter(relation_type="primary").count(), 5
        )
        self.assertEqual(SourceRecord.objects.filter(entry=self.primary).count(), 1)

    def test_polysemy_bridge_and_cross_area_are_blocked(self):
        middle = self.entries[2]
        second = EntrySense.objects.create(
            entry=middle, gloss="另一义项", sense_number=2, status="reviewed"
        )
        with self.assertRaisesRegex(CommandError, "义项"):
            self.preview()
        second.delete()
        other = Dialect.objects.create(name="隔壁", code="other", parent=self.place)
        middle.pronunciation_variants.update(dialect=other)
        with self.assertRaisesRegex(CommandError, "范围"):
            self.preview()
        middle.pronunciation_variants.update(dialect=self.place, ipa="tai³ hi²")
        with self.assertRaisesRegex(CommandError, "读音不完全"):
            self.preview()

    def test_unknown_tones_recording_collisions_and_rejected_forms(self):
        PronunciationVariant.objects.update(ipa="tai hi")
        with self.assertRaisesRegex(CommandError, "声调"):
            self.preview()
        PronunciationVariant.objects.update(ipa="tai² hi²")
        EntryWriting.objects.filter(entry=self.primary).update(status="rejected")
        with self.assertRaisesRegex(CommandError, "写法状态"):
            self.preview()
        EntryWriting.objects.filter(entry=self.primary).update(status="reviewed")
        self.primary.recording_links.update(
            recording=self.entries[0].recording_links.get().recording, role="mention"
        )
        with self.assertRaisesRegex(CommandError, "录音关联冲突"):
            self.preview()

    def test_clip_without_consent_blocks_the_batch(self):
        Recording.objects.filter(
            pk=self.entries[0].recording_links.get().recording_id
        ).update(publication_consent="")
        with self.assertRaisesRegex(CommandError, "授权"):
            self.preview()
        self.assertFalse(CurationAction.objects.exists())

    def test_conflicting_claims_and_nontransferable_dependencies(self):
        UsageAttestation.objects.filter(entry_id__in=self.ids[:2]).update(
            attester=self.user
        )
        with self.assertRaisesRegex(CommandError, "补证冲突"):
            self.preview()
        UsageAttestation.objects.update(attester=None)
        bookmark = EntryBookmark.objects.create(entry=self.entries[0], user=self.user)
        with self.assertRaisesRegex(CommandError, "EntryBookmark"):
            self.preview()
        bookmark.delete()
        SourceSenseAnchor.objects.create(
            record=self.entries[0].dictionary_records.get(), number=1, code="1"
        )
        with self.assertRaisesRegex(CommandError, "SourceSenseAnchor"):
            self.preview()

    def test_literal_zero_requires_an_independent_decision(self):
        zero = self.member("〇魚")
        self.ids.append(zero.pk)
        data = self.reviewed()
        with self.assertRaisesRegex(CommandError, "〇是实字"):
            self.submit(data, "--apply-synthetic")
        data["clusters"][0]["confirmed_literal_zero"] = True
        self.submit(data, "--apply-synthetic")
        self.assertNotEqual(
            self.primary.writings.get(text="〇魚").form_type, "missing_glyph"
        )

    def test_no_file_or_production_writes(self):
        data = self.reviewed()
        with override_settings(ENVIRONMENT="production"), self.assertRaisesRegex(
            CommandError, "仅支持"
        ):
            self.submit(data, "--apply-synthetic")
        with patch.dict(
            connection.settings_dict, NAME="synthetic.sqlite3"
        ), self.assertRaisesRegex(CommandError, "内存库"):
            self.submit(data, "--apply-synthetic")
