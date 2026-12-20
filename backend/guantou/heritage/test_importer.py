"""Exercise the public management command using only disposable synthetic data."""

import json
import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from guantou.models import Entry, LegacyImportRecord, Recording
from guantou.tests_legacy_import import SOURCE_SCHEMA

from .models import Article


class SnapshotImportTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "synthetic.sqlite3"

    def command(self, *args):
        output = StringIO()
        call_command("import_hinghwa_legacy", *args, stdout=output)
        return json.loads(output.getvalue())

    @override_settings(ENVIRONMENT="production")
    def test_demo_can_only_be_validated_even_with_freeze_confirmation(self):
        fixture = self.source.with_suffix(".json")
        fixture.write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "format": "guantou-entry-recording-demo",
                    "actors": [{"key": "sample"}],
                    "items": [
                        {
                            "key": "sample",
                            "dialect": "闽.莆仙",
                            "entry": {"creator": "sample"},
                            "recording": {"audio_url": "https://example.invalid/1"},
                            "link": {},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        args = ("--fixture", str(fixture))
        with self.assertNumQueries(0), self.assertRaisesRegex(CommandError, "fixture"):
            self.command(*args, "--apply", "--confirmed-freeze")
        report = self.command(*args, "--dry-run")
        self.assertEqual(report["source_counts"], {"actors": 1, "items": 1})
        self.assertFalse(User.objects.filter(username="hinghwa_demo_sample").exists())
        self.assertFalse(
            Entry.objects.filter(metadata__demo_fixture_key="sample").exists()
        )
        self.assertFalse(
            Recording.objects.filter(metadata__demo_fixture_key="sample").exists()
        )

    def edit_source(self, sql):
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript(sql)

    def snapshot(self, *, apply=True):
        mode = ("--apply", "--confirmed-freeze") if apply else ("--dry-run",)
        return self.command("--source", str(self.source), "--all", *mode)

    def initial_snapshot(self):
        self.edit_source(SOURCE_SCHEMA + """
            CREATE TABLE article_article (
                id INTEGER PRIMARY KEY, author_id INTEGER, title TEXT, content TEXT,
                views INTEGER, visibility INTEGER, publish_time TEXT, update_time TEXT
            );
            INSERT INTO auth_user (id, username, password, is_active)
                VALUES (1, 'synthetic-author', '!', 1);
            INSERT INTO user_userinfo (user_id, wechat) VALUES (1, 'unbound-id');
            INSERT INTO word_word (id, word, definition, visibility, contributor_id)
                VALUES (1, '样例', '合成释义', 1, 1);
            INSERT INTO word_pronunciation (id, source, word_id, visibility, contributor_id)
                VALUES (1, 'https://example.invalid/1', 1, 1, 1);
            INSERT INTO article_article (id, author_id, title, content, views, visibility)
                VALUES (1, 1, '样文', '初稿', 0, 1);
            """)
        with override_settings(ENVIRONMENT="production"):
            report = self.snapshot()
            self.assertEqual(report["normalized"]["wechat_awaiting_appid"], 1)
            self.assertFalse(report["failed"])

    def assert_conflict_rollback(self, change, reason):
        self.initial_snapshot()
        user = User.objects.get(username="synthetic-author")
        article = Article.objects.get(author=user)
        recording = Recording.objects.get(recorder=user)
        user.username = "revised-author"
        user.save(update_fields=["username"])
        article.content = "人工校订"
        article.save(update_fields=["content"])
        recording.audio_url = "https://example.invalid/revised"
        recording.save(update_fields=["audio_url"])
        ledger = LegacyImportRecord.objects.values_list(
            "pk", "target_id", "fingerprint"
        )
        baseline = list(ledger.all())
        self.edit_source("""
            INSERT INTO auth_user (id, username, password, is_active)
                VALUES (3, 'additional-author', '!', 1);
            INSERT INTO user_userinfo (user_id) VALUES (3);
            """)
        self.edit_source(change)
        preview = self.snapshot(apply=False)
        self.assertEqual(preview["blocking_conflicts"], {reason: 1})
        self.assertEqual(preview["created"]["users"], 1)
        self.assertFalse(User.objects.filter(username="additional-author").exists())
        with override_settings(ENVIRONMENT="production"), self.assertRaisesRegex(
            CommandError, reason
        ):
            self.snapshot()
        self.assertFalse(User.objects.filter(username="additional-author").exists())
        self.assertEqual(list(ledger.all()), baseline)
        user.refresh_from_db()
        article.refresh_from_db()
        recording.refresh_from_db()
        self.assertEqual(user.username, "revised-author")
        self.assertEqual(article.content, "人工校订")
        self.assertEqual(recording.audio_url, "https://example.invalid/revised")

    def test_changed_account_blocks_the_batch(self):
        self.assert_conflict_rollback(
            "UPDATE auth_user SET username='changed' WHERE id=1;", "identity_changed"
        )

    def test_changed_article_blocks_the_batch(self):
        self.assert_conflict_rollback(
            "UPDATE article_article SET content='改稿' WHERE id=1;", "source_changed"
        )

    def test_changed_recording_blocks_the_batch(self):
        self.assert_conflict_rollback(
            "UPDATE word_pronunciation SET source='https://example.invalid/2' WHERE id=1;",
            "source_changed_after_import",
        )

    @override_settings(ENVIRONMENT="production")
    def test_unchanged_snapshot_skips_existing_targets_and_honors_audio_hold(self):
        self.initial_snapshot()
        report = self.command(
            "--source",
            str(self.source),
            "--all",
            "--apply",
            "--confirmed-freeze",
            "--hold-audio",
            "1",
        )
        self.assertFalse(report["blocking_conflicts"])
        self.assertEqual(report["skipped"]["users"], 1)
        self.assertEqual(report["skipped"]["article_article"], 1)
        self.assertEqual(report["skipped"]["v2_recordings"], 1)
        self.assertEqual(report["withheld"]["word_pronunciation"], 1)
        recording = Recording.objects.get(recorder__username="synthetic-author")
        self.assertFalse(recording.visibility)
        self.assertEqual(recording.status, Recording.Status.WITHDRAWN)

    @override_settings(ENVIRONMENT="production")
    def test_account_name_collision_does_not_transfer_an_existing_account(self):
        original = User.objects.create(username="synthetic-author")
        self.initial_snapshot()
        original.refresh_from_db()
        self.assertTrue(original.is_active)
        self.assertEqual(original.username, "synthetic-author")
        imported = Article.objects.get(title="样文").author
        self.assertNotEqual(imported.pk, original.pk)
        self.assertFalse(imported.is_active)
        self.assertFalse(imported.has_usable_password())

    @override_settings(ENVIRONMENT="production")
    def test_snapshot_still_requires_full_scope_and_a_confirmed_freeze(self):
        for options in (("--all",), ("--limit", "1", "--confirmed-freeze")):
            with self.subTest(options=options), self.assertRaisesRegex(
                CommandError, "停写"
            ):
                self.command("--source", str(self.source), "--apply", *options)

    @override_settings(ENVIRONMENT="production")
    def test_visibility_only_withdrawal_is_one_way_and_reported(self):
        self.initial_snapshot()
        self.edit_source("""
            UPDATE article_article SET visibility=0;
            UPDATE word_pronunciation SET visibility=0;
            UPDATE word_word SET visibility=0;
            """)
        report = self.snapshot()
        self.assertFalse(report["blocking_conflicts"])
        self.assertCountEqual(
            [item["reason"] for item in report["conflicts"]],
            ["visibility_withdrawn"] * 3,
        )
        self.assertFalse(Article.objects.get(title="样文").visible)
        self.assertFalse(Entry.objects.get(summary="合成释义").visibility)
        self.assertFalse(
            Recording.objects.get(audio_url="https://example.invalid/1").visibility
        )
        self.edit_source("UPDATE word_pronunciation SET visibility=1;")
        with self.assertRaisesRegex(CommandError, "source_changed_after_import"):
            self.snapshot()
        self.assertFalse(
            Recording.objects.get(audio_url="https://example.invalid/1").visibility
        )

    def test_withdrawal_does_not_excuse_a_content_change(self):
        self.assert_conflict_rollback(
            "UPDATE article_article SET visibility=0, content='改稿' WHERE id=1;",
            "source_changed",
        )
