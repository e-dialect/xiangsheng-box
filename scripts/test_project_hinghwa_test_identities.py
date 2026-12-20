from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from project_hinghwa_test_identities import (
    main,
    project_readonly_transaction,
    projection,
    write_private,
)

APP = "wx" + "a" * 16
PUBLIC_OPENID = "o" + "A" * 27
SENSITIVE_OPENID = "o" + "B" * 27
DUPLICATE_OPENID = "o" + "C" * 27


class ProjectionTests(unittest.TestCase):
    def test_consistent_readonly_projection_matches_frozen_source(self):
        frozen, counts = projection(self.source, APP, None, True, all_active=True)
        with closing(
            sqlite3.connect(self.source.as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.execute("BEGIN")
            with self.assertRaises(ValueError):
                project_readonly_transaction(db, APP, None)
            db.rollback()
            db.execute("PRAGMA query_only=ON")
            with self.assertRaises(ValueError):
                project_readonly_transaction(db, APP, None)
            db.execute("BEGIN")
            data, live_counts = project_readonly_transaction(
                db, APP, None, True, all_active=True
            )
            self.assertEqual(
                data,
                project_readonly_transaction(db, APP, None, True, all_active=True)[0],
            )
        self.assertEqual(counts, live_counts)
        first, second = json.loads(frozen), json.loads(data)
        self.assertNotEqual(first.pop("snapshot_sha256"), second.pop("snapshot_sha256"))
        self.assertEqual(first, second)

    def setUp(self):
        env = patch.dict(os.environ, {"HINGHWA_ARCHIVE_BOOK_SOURCE_ID": "2", "HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID": "1", "BOX_AUDIO_HOST": "cos.example.invalid"})
        env.start()
        self.addCleanup(env.stop)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "source.sqlite3"
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("""
                CREATE TABLE auth_user (id INTEGER, is_active INTEGER, password TEXT, is_staff INTEGER, is_superuser INTEGER);
                INSERT INTO auth_user VALUES (1,1,'private-password',0,0),(2,1,'institution-password',1,1),
                    (3,1,'another-password',0,0),(4,1,'',0,0),(5,0,'',0,0),(6,1,'',0,0),
                    (7,1,'',1,1),(8,1,'',0,0),(9,0,'',0,0);
                CREATE TABLE user_userinfo (user_id INTEGER, wechat TEXT, nickname TEXT, avatar TEXT, telephone TEXT);
                CREATE TABLE word_word (id INTEGER, contributor_id INTEGER, visibility INTEGER);
                INSERT INTO word_word VALUES (1,1,1),(2,1,0),(3,3,1),(4,2,1),(5,6,1),(6,9,1);
                CREATE TABLE word_pronunciation (id INTEGER, contributor_id INTEGER, visibility INTEGER, word_id INTEGER, source TEXT);
                INSERT INTO word_pronunciation VALUES
                    (1,1,1,1,'https://cos.example.invalid/public.wav'),(2,1,1,2,'https://cos.example.invalid/other.wav'),
                    (3,1,0,1,'https://cos.example.invalid/private.wav'),(4,1,1,1,'https://outside.invalid/external.wav');
                CREATE TABLE article_article (id INTEGER, author_id INTEGER, visibility INTEGER);
                INSERT INTO article_article VALUES (1,3,1),(2,3,0);
            """)
            db.executemany(
                "INSERT INTO user_userinfo VALUES (?,?,?,?,?)",
                [
                    (
                        1,
                        PUBLIC_OPENID,
                        "公开昵称",
                        "https://cos.example.invalid/files/image/1/avatar.jpg",
                        "private-phone",
                    ),
                    (2, "o" + "D" * 27, "机构", "", ""),
                    (
                        3,
                        SENSITIVE_OPENID,
                        "user@example.invalid",
                        "https://outside.invalid/avatar.jpg",
                        "",
                    ),
                    (4, DUPLICATE_OPENID, "", "", ""),
                    (5, DUPLICATE_OPENID, "", "", ""),
                    (6, "", "旧站贡献者", "", ""),
                    (7, "", "旧站管理员", "", ""),
                    (8, "invalid-private-marker", "", "", ""),
                    (9, "o" + "E" * 27, "", "", ""),
                ],
            )
            db.commit()

    def test_narrow_source_identity_and_public_contributions(self):
        before = self.source.read_bytes()
        raw, counts = projection(self.source, APP, None, include_public_profiles=True)
        self.assertEqual(self.source.read_bytes(), before)
        obj = json.loads(raw)
        self.assertEqual(
            counts,
            {
                "accounts": 2,
                "wechat_bound": 2,
                "wechat_unbound": 0,
                "excluded_unbound": 2,
                "excluded_conflicting_wechat": 1,
                "excluded_invalid_wechat": 1,
                "legacy_privileges_not_copied": 0,
                "contributions": {
                    "article_article": 1,
                    "word_pronunciation": 1,
                    "word_word": 2,
                },
            },
        )
        self.assertEqual(
            obj["accounts"],
            [
                {
                    "source_id": 1,
                    "openid": PUBLIC_OPENID,
                    "nickname": "公开昵称",
                    "nickname_visibility": "public",
                    "avatar": "https://cos.example.invalid/files/image/1/avatar.jpg",
                },
                {"source_id": 3, "openid": SENSITIVE_OPENID},
            ],
        )
        self.assertEqual(
            obj["contributions"],
            [
                {"table": "article_article", "source_id": 1, "creator_source_id": 3},
                {"table": "word_pronunciation", "source_id": 1, "creator_source_id": 1},
                {"table": "word_word", "source_id": 1, "creator_source_id": 1},
                {"table": "word_word", "source_id": 3, "creator_source_id": 3},
            ],
        )
        for private in (
            b"password",
            b"private-phone",
            b"user@example.invalid",
            b"outside.invalid",
            DUPLICATE_OPENID.encode(),
        ):
            self.assertNotIn(private, raw)
        subset, _ = projection(self.source, APP, {1})
        self.assertEqual(
            json.loads(subset)["accounts"], [{"source_id": 1, "openid": PUBLIC_OPENID}]
        )
        with self.assertRaises(ValueError):
            projection(self.source, APP, {1, 4})

    def test_all_active_includes_unbound_and_excludes_conflicting_or_disabled(self):
        raw, counts = projection(self.source, APP, None, all_active=True)
        obj = json.loads(raw)
        self.assertEqual(counts["accounts"], 4)
        self.assertEqual(counts["wechat_bound"], 2)
        self.assertEqual(counts["wechat_unbound"], 2)
        self.assertEqual(counts["legacy_privileges_not_copied"], 1)
        self.assertEqual(counts["excluded_invalid_wechat"], 1)
        self.assertEqual(counts["excluded_conflicting_wechat"], 1)
        self.assertEqual(
            obj["accounts"][-2:],
            [
                {"source_id": 6, "binding": "unbound"},
                {"source_id": 7, "binding": "unbound"},
            ],
        )
        self.assertIn(
            {"table": "word_word", "source_id": 5, "creator_source_id": 6},
            obj["contributions"],
        )
        self.assertNotIn(b"invalid-private-marker", raw)
        for rejected in [2, 4, 5, 8, 9]:
            with self.subTest(rejected=rejected), self.assertRaises(ValueError):
                projection(self.source, APP, {rejected})

    def test_private_output_never_overwrites(self):
        path = self.root / "projection.json"
        write_private(path, b"first")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with self.assertRaises(FileExistsError):
            write_private(path, b"second")
        self.assertEqual(path.read_bytes(), b"first")

    def test_default_cli_prints_only_counts_and_refuses_interactive_projection(self):
        args = ["--source", str(self.source), "--source-app-id", APP, "--all-active"]
        out = StringIO()
        with redirect_stdout(out):
            main(args)
        self.assertEqual(json.loads(out.getvalue())["accounts"], 4)
        self.assertNotIn(PUBLIC_OPENID, out.getvalue())

        class Terminal(StringIO):
            def isatty(self):
                return True

        terminal = Terminal()
        with redirect_stdout(terminal), redirect_stderr(StringIO()), self.assertRaises(
            SystemExit
        ):
            main([*args, "--output", "-"])
        self.assertEqual(terminal.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
