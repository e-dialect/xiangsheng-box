"""Synthetic transcription pairs. Never use a real legacy export here."""

import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase

from guantou.models import (
    Dialect,
    Entry,
    EntryBookmark,
    EntrySense,
    EntryWriting,
    EvidenceRecord,
    LegacyImportRecord,
    PronunciationVariant,
    WritingForm,
)
from guantou.tests_legacy_import import SOURCE_SCHEMA
from .importing import EditionImporter
from .models import (
    DictionaryEdition,
    ExampleText,
    LegacyBookCredit,
    SourceExample,
    SourceRecord,
)
from .sources import LEGACY, JMCH
from .transcription_alias import active, both_matches


class TranscriptionAliasTests(TestCase):
    def setUp(self):
        self.root = Dialect.objects.get(code="莆仙")
        self.form = WritingForm.objects.create(text="甲乙", language_tag="zh")
        self.archive = self.word(LEGACY)
        self.book = self.word(JMCH)
        self.old = self.archive.entry_id
        self.target = self.book.entry_id
        self.credit = LegacyBookCredit.objects.create(
            record=self.archive,
            original=self.book,
            proof=self.archive.evidence,
            match="exact",
        )
        self.ledger = LegacyImportRecord.objects.create(
            source_system="hinghwa-dict-backend",
            source_table="word_word",
            source_id="10",
            target_model=Entry._meta.label,
            target_id=self.old,
            metadata={"archived_writing_form_id": 999, "writing_form_id": self.form.pk},
        )

    def word(self, source):
        archived = source == LEGACY
        status = "draft" if archived else "reviewed"
        entry = Entry.objects.create(
            summary="示例",
            visibility=True,
            usage_dialect=self.root,
            status=status,
            metadata={"legacy": {"id": 10}} if archived else {},
        )
        EntryWriting.objects.create(
            entry=entry, writing=self.form, status=status, relation_type="primary"
        )
        EntrySense.objects.create(
            entry=entry, sense_number=1, gloss="示例", status=status
        )
        PronunciationVariant.objects.create(
            entry=entry,
            dialect=self.root,
            base_romanization="ka1 i2",
            ipa="ka i",
            status=status,
        )
        return SourceRecord.objects.create(
            edition=DictionaryEdition.objects.create(
                source=source,
                title=source,
                edition="test",
                scope=self.root,
                public=True,
            ),
            entry=entry,
            source_key="10",
            headword="甲乙",
            kind="entry",
            owns_entry=not archived,
            raw=(
                {"standard_pinyin": "ka1 i2", "standard_ipa": "ka i"}
                if archived
                else {"py": "ka1 i2", "ipa": "ka i"}
            ),
            evidence=EvidenceRecord.objects.create(
                source_type="legacy" if archived else "book",
                original_writing="甲乙",
                original_gloss="示例",
                original_text="示例",
            ),
        )

    def test_pair_keeps_rank_and_scoped_links(self):
        self.assertEqual(
            both_matches([self.old, 999, self.target], None), [self.target, 999]
        )
        self.assertEqual(both_matches([self.old, 999], None), [self.old, 999])
        self.assertFalse(active(set()).exists())
        detail = self.client.get(f"/entries/{self.old}/").json()
        self.assertEqual(detail["id"], self.target)
        self.assertEqual(detail["transcription_alias"]["entry"], self.old)
        reader = self.client.get("/lexicon/reader/", {"entry_id": self.target}).json()
        self.assertEqual(
            {row["id"] for row in reader["sources"]}, {self.archive.pk, self.book.pk}
        )
        self.ledger.metadata = {}
        self.ledger.save()
        self.assertFalse(active(None).exists())

    def test_withdrawing_one_never_redirects_to_or_from_it(self):
        for hidden, visible in [(self.archive, self.book), (self.book, self.archive)]:
            edition = hidden.edition
            edition.public = False
            edition.save()
            self.assertFalse(active(None).exists())
            self.assertEqual(
                self.client.get(f"/entries/{hidden.entry_id}/").status_code, 404
            )
            self.assertEqual(
                self.client.get(f"/entries/{visible.entry_id}/").json()["id"],
                visible.entry_id,
            )
            self.assertEqual(
                self.client.get(
                    "/lexicon/reader/", {"entry_id": hidden.entry_id}
                ).status_code,
                404,
            )
            edition.public = True
            edition.save()

    def test_exclusive_example_or_changed_reading_restores_separate_rows(self):
        self.assertTrue(active(None).exists())
        example = ExampleText.objects.create(
            key="a" * 64, headword="甲乙", text="独有甲乙", kind="sentence"
        )
        occurrence = SourceExample.objects.create(
            record=self.archive,
            source_sense_number=1,
            position=1,
            example=example,
            fragment="独有～",
            parser_version=1,
            input_digest="b" * 64,
        )
        self.assertFalse(active(None).exists())
        self.assertEqual(
            self.client.get(f"/entries/{self.old}/").json()["id"], self.old
        )
        occurrence.delete()
        self.assertTrue(active(None).exists())
        PronunciationVariant.objects.filter(entry_id=self.old).update(ipa="ka")
        self.assertFalse(active(None).exists())

    def test_shared_form_and_later_private_bookmark(self):
        from django.contrib import admin
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        readonly = admin.site.get_model_admin(WritingForm).get_readonly_fields(
            None, self.form
        )
        self.assertIn("text", readonly)
        user = get_user_model().objects.create_user(username="synthetic-reader")
        owner = APIClient()
        owner.force_authenticate(user=user)
        url = f"/entries/{self.old}/bookmark/"
        self.assertTrue(owner.put(url).data["changed"])
        self.assertFalse(owner.put(url).data["changed"])
        saved = owner.get("/entries/bookmarks/").data["results"]
        self.assertEqual([row["id"] for row in saved], [self.old])
        detail = owner.get(f"/entries/{self.old}/").data
        self.assertEqual(detail["id"], self.old)
        self.assertTrue(detail["is_bookmarked"])
        self.assertNotIn("transcription_alias", detail)
        guest = self.client.get(f"/entries/{self.old}/").json()
        self.assertEqual(guest["id"], self.target)
        self.assertFalse(guest["is_bookmarked"])
        self.assertTrue(owner.delete(url).data["changed"])
        self.assertFalse(EntryBookmark.objects.filter(user=user).exists())
        self.assertEqual(owner.get(f"/entries/{self.old}/").data["id"], self.target)

    def test_replay_frozen_source_key_preserves_archive_link(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "fixture.sqlite3"
            with sqlite3.connect(source) as db:
                db.executescript(SOURCE_SCHEMA)
                db.execute(
                    "INSERT INTO word_word VALUES (10,'甲乙','示例','','[]','ka i','ka1 i2',1,1,'[]')"
                )
                db.execute(
                    "INSERT INTO word_word VALUES (11,'丙','隐藏','','[]','','',0,1,'[]')"
                )
            db.close()

            def run():
                return EditionImporter(
                    LEGACY,
                    "replay",
                    source,
                    {"莆仙": self.root, "城里": self.root},
                    publish=True,
                ).run()

            first, _ = run()
            record = first.records.get()
            self.assertEqual((record.source_key, record.entry_id), ("10", self.old))
            self.assertEqual(run(), (first, {"existing_records": 1}))
            self.assertEqual(first.records.get().pk, record.pk)
