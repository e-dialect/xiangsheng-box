"""Synthetic transcription pairs. Never use a real legacy export here."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from guantou.models import (
    Dialect,
    Entry,
    EntryBookmark,
    EntrySense,
    EntryWriting,
    EvidenceRecord,
    EvidenceLink,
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


class TranscriptionFixture:
    def setUp(self):
        super().setUp()
        # TransactionTestCase may follow a database flush of the seed.
        parent, _ = Dialect.objects.get_or_create(
            code="闽", parent=None, defaults={"name": "闽语"}
        )
        self.root, _ = Dialect.objects.get_or_create(
            code="莆仙", parent=parent, defaults={"name": "莆仙话"}
        )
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


class TranscriptionAliasTests(TranscriptionFixture, TestCase):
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

    def member(self, username):
        client = APIClient()
        client.force_authenticate(
            user=get_user_model().objects.create_user(username=username)
        )
        return client

    def assert_daily(self, member, expected):
        for client in (self.client, member):
            for day in (1, 2):
                with self.subTest(day=day, member=client is member), patch(
                    "guantou.v2_views.timezone.localdate",
                    return_value=date(2026, 1, day),
                ):
                    response = client.get(
                        "/entries/daily/", {"dialect_id": self.root.pk}
                    )
                    if expected is None:
                        self.assertEqual(response.status_code, 204)
                    else:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.json()["id"], expected)

    def test_bookmarks_follow_each_edition_without_changing_saved_ids(self):
        owner = self.member("bookmark-owner")
        reader = self.member("other-reader")
        urls = {pk: f"/entries/{pk}/bookmark/" for pk in (self.old, self.target)}
        for hidden, visible in [(self.archive, self.book), (self.book, self.archive)]:
            with self.subTest(source=hidden.edition.source):
                for url in urls.values():
                    self.assertTrue(owner.put(url).data["changed"])
                before = owner.get("/entries/bookmarks/").data
                self.assertEqual({row["id"] for row in before["results"]}, set(urls))
                edition = hidden.edition
                edition.public = False
                edition.save(update_fields=["public"])
                saved = owner.get("/entries/bookmarks/", {"page_size": 1}).data
                self.assertEqual(saved["count"], 1)
                self.assertEqual(
                    [row["id"] for row in saved["results"]], [visible.entry_id]
                )
                self.assertTrue(saved["results"][0]["is_bookmarked"])
                self.assertEqual(
                    owner.get(f"/entries/{hidden.entry_id}/").status_code, 404
                )
                self.assertEqual(
                    owner.get(f"/entries/{visible.entry_id}/").data["id"],
                    visible.entry_id,
                )
                self.assertEqual(reader.put(urls[hidden.entry_id]).status_code, 404)
                self.assertEqual(reader.get("/entries/bookmarks/").data["count"], 0)
                self.assertEqual(owner.put(urls[hidden.entry_id]).status_code, 404)
                removed = owner.delete(urls[hidden.entry_id]).data
                self.assertEqual(
                    removed,
                    {"entry_id": hidden.entry_id, "changed": True, "bookmarked": False},
                )
                self.assertEqual(EntryBookmark.objects.get().entry_id, visible.entry_id)
                self.assertTrue(owner.delete(urls[visible.entry_id]).data["changed"])
                edition.public = True
                edition.save(update_fields=["public"])
                self.assertTrue(active(None).exists())

    def test_daily_uses_public_candidates_before_counting(self):
        member = self.member("daily-reader")
        for hidden, visible in [(self.archive, self.book), (self.book, self.archive)]:
            hidden.edition.public = False
            hidden.edition.save(update_fields=["public"])
            self.assert_daily(member, visible.entry_id)
            hidden.edition.public = True
            hidden.edition.save(update_fields=["public"])
        DictionaryEdition.objects.filter(
            pk__in=[self.archive.edition_id, self.book.edition_id]
        ).update(public=False)
        self.assert_daily(member, None)
        ordinary = Entry.objects.create(
            summary="普通词条", usage_dialect=self.root, visibility=True
        )
        private = Entry.objects.create(
            summary="非公开", usage_dialect=self.root, visibility=False
        )
        self.assertEqual(
            member.put(f"/entries/{private.pk}/bookmark/").status_code, 404
        )
        self.assert_daily(member, ordinary.pk)
        self.assertTrue(member.put(f"/entries/{ordinary.pk}/bookmark/").data["changed"])
        self.assertEqual(member.get("/entries/bookmarks/").data["count"], 1)

    @override_settings(BOX_STATION_ROOTS={"other": "other-root"})
    def test_withdrawn_bookmark_preserves_owner_cleanup_only(self):
        Dialect.objects.create(name="其他地区", code="other-root")
        owner = self.member("withdrawn-owner")
        other = self.member("other-owner")
        url = f"/entries/{self.old}/bookmark/"
        self.assertEqual(self.client.get("/entries/bookmarks/").status_code, 401)
        self.assertEqual(self.client.put(url).status_code, 401)
        self.assertTrue(owner.put(url).data["changed"])
        self.archive.edition.public = False
        self.archive.edition.save(update_fields=["public"])
        Entry.objects.filter(pk=self.old).update(visibility=False)
        self.assertEqual(owner.get("/entries/bookmarks/").data["count"], 0)
        self.assertEqual(owner.put(url).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 401)
        self.assertEqual(other.delete(url).status_code, 404)
        self.assertEqual(owner.delete(url, HTTP_X_BOX_STATION="other").status_code, 404)
        self.assertTrue(owner.delete(url).data["changed"])
        self.assertFalse(EntryBookmark.objects.exists())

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


class TranscriptionSearchRevisionTests(TranscriptionFixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        # One independent entry uses the same writing, so a pair collapse
        # shifts the next page instead of merely deleting a final result.
        self.independent = Entry.objects.create(
            usage_dialect=self.root,
            summary="另一义",
            visibility=True,
            status="reviewed",
        )
        EntryWriting.objects.create(
            entry=self.independent,
            writing=self.form,
            status="reviewed",
            relation_type="primary",
        )
        # Default ordering is recent first; custom ordering is deliberately
        # not cacheable. Let the independent entry rank between both editions.
        now = timezone.now()
        for delay, pk in enumerate([self.old, self.independent.pk, self.target]):
            Entry.objects.filter(pk=pk).update(
                updated_at=now - timedelta(seconds=delay)
            )

    def result(self, page=1, **filters):
        response = self.client.get(
            "/entries/",
            {
                "q": "甲乙",
                "mode": "literal",
                "page_size": 1,
                "page": page,
                **filters,
            },
            HTTP_X_BOX_STATION="pxm",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        return data["count"], [row["id"] for row in data["results"]]

    def test_ledger_refresh_invalidates_warm_anon_page_and_paging(self):
        from guantou.entry_search import EntrySearch
        from guantou.search_profiles.revision import revision

        if connection.vendor != "sqlite":
            self.skipTest("Shared search token is SQLite-only")
        before = revision()
        self.assertIsNotNone(before)
        self.assertEqual(self.result(), (2, [self.target]))
        self.assertEqual(self.result(2), (2, [self.independent.pk]))
        # Prove page one really came from the anonymous cache, not merely
        # two identical SQL runs. Page two is intentionally not cached.
        with patch.object(EntrySearch, "ordered_ids", side_effect=AssertionError):
            self.assertEqual(self.result(), (2, [self.target]))

        # Changing just the ledger (no Entry, SourceRecord or Edition write)
        # must invalidate the old result for every worker, including bulk SQL.
        original = self.ledger.metadata.copy()
        ledger = LegacyImportRecord.objects.filter(pk=self.ledger.pk)
        ledger.update(metadata={})
        after = revision()
        self.assertNotEqual(after, before)
        self.assertEqual(self.result(), (3, [self.old]))
        self.assertEqual(self.result(2), (3, [self.independent.pk]))
        self.assertEqual(self.result(3), (3, [self.target]))

        with transaction.atomic():
            ledger.update(metadata=original)
            self.assertEqual(self.result(), (2, [self.target]))
            transaction.set_rollback(True)
        self.assertEqual(revision(), after)
        self.assertEqual(self.result(), (3, [self.old]))
        ledger.update(metadata=original)
        self.assertEqual(self.result(), (2, [self.target]))
        self.archive.edition.public = False
        self.archive.edition.save(update_fields=["public"])
        self.assertEqual(self.result(), (2, [self.independent.pk]))
        self.assertEqual(self.result(2), (2, [self.target]))
        self.book.edition.public = False
        self.book.edition.save(update_fields=["public"])
        self.assertEqual(self.result(), (1, [self.independent.pk]))

    def test_transcription_trigger_roundtrip_keeps_other_revision_hooks(self):
        from django.apps import apps
        from importlib import import_module
        from guantou.search_profiles.revision import revision

        if connection.vendor != "sqlite":
            self.skipTest("Shared search token is SQLite-only")
        migration = import_module(
            "guantou.migrations.0044_search_transcription_revision"
        )
        current = revision()
        self.assertIsNotNone(current)
        with connection.schema_editor() as editor:
            migration.uninstall(apps, editor)
        try:
            old = revision()
            self.assertIsNotNone(old)
            self.assertNotEqual(old, current)
            LegacyImportRecord.objects.filter(pk=self.ledger.pk).update(metadata={})
            self.assertEqual(revision(), old)
            Entry.objects.filter(pk=self.old).update(summary="保留其他触发器")
            self.assertNotEqual(revision(), old)
        finally:
            with connection.schema_editor() as editor:
                migration.install(apps, editor)
        restored = revision()
        self.assertIsNotNone(restored)
        LegacyImportRecord.objects.filter(pk=self.ledger.pk).update(
            metadata=self.ledger.metadata
        )
        self.assertNotEqual(revision(), restored)

    def test_new_archive_marker_refreshes_withdrawn_source_visibility(self):
        from guantou.entry_search import EntrySearch
        from guantou.search_profiles.revision import revision

        if connection.vendor != "sqlite":
            self.skipTest("Shared search token is SQLite-only")
        ledger = LegacyImportRecord.objects.filter(pk=self.ledger.pk)
        original = self.ledger.metadata.copy()
        ledger.update(metadata={})
        # Outside a verified compacted pair, a legacy Entry retains its own
        # visibility (the non-owning source record is not the sole authority).
        self.archive.edition.public = False
        self.archive.edition.save(update_fields=["public"])
        self.assertEqual(self.result(), (3, [self.old]))
        with patch.object(EntrySearch, "ordered_ids", side_effect=AssertionError):
            self.assertEqual(self.result(), (3, [self.old]))
        before = revision()
        # Once the ledger marks a verified pair, the withdrawal must hide the
        # compacted archive without any additional source/entry write.
        ledger.update(metadata=original)
        self.assertNotEqual(revision(), before)
        self.assertEqual(self.result(), (2, [self.independent.pk]))
        self.assertEqual(self.result(2), (2, [self.target]))
        self.assertEqual(self.client.get(f"/entries/{self.old}/").status_code, 404)

    def test_ledger_insert_and_delete_invalidate_revision(self):
        from guantou.search_profiles.revision import revision

        if connection.vendor != "sqlite":
            self.skipTest("Shared search token is SQLite-only")
        fields = {
            k: getattr(self.ledger, k)
            for k in (
                "source_system",
                "source_table",
                "source_id",
                "target_model",
                "target_id",
                "metadata",
            )
        }
        before = revision()
        self.ledger.delete()
        deleted = revision()
        self.assertNotEqual(deleted, before)
        self.assertEqual(self.result(), (3, [self.old]))
        LegacyImportRecord.objects.create(**fields)
        self.assertNotEqual(revision(), deleted)
        self.assertEqual(self.result(), (2, [self.target]))

    def test_archive_only_source_hit_does_not_substitute_other_source(self):
        EvidenceLink.objects.create(evidence=self.archive.evidence, entry_id=self.old)
        EvidenceLink.objects.create(evidence=self.book.evidence, entry_id=self.target)
        self.assertEqual(self.result(source_type="legacy"), (1, [self.old]))
        self.assertEqual(self.result(source_type="book"), (1, [self.target]))
        self.archive.edition.public = False
        self.archive.edition.save(update_fields=["public"])
        self.assertEqual(self.result(source_type="legacy"), (0, []))
        self.assertEqual(self.result(source_type="book"), (1, [self.target]))
