"""Synthetic tests for the public-only snapshot projection."""

import sqlite3
import tempfile
import os
import unittest
from unittest.mock import patch
from contextlib import closing
from pathlib import Path

from scripts.hinghwa_snapshot import project_public


def make_legacy_source(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE auth_user(id INTEGER PRIMARY KEY, username TEXT, password TEXT, email TEXT);
            CREATE TABLE user_userinfo(user_id INTEGER, telephone TEXT, legacy_location TEXT);
            CREATE TABLE word_word(
              id INTEGER PRIMARY KEY, word TEXT, definition TEXT, annotation TEXT,
              mandarin TEXT, standard_ipa TEXT, standard_pinyin TEXT, views INTEGER,
              visibility INTEGER, contributor_id INTEGER, tags TEXT
            );
            CREATE TABLE word_list(
              id INTEGER PRIMARY KEY, name TEXT, description TEXT, createTime TEXT,
              updateTime TEXT, author_id INTEGER
            );
            CREATE TABLE word_listship(id INTEGER PRIMARY KEY, li_id INTEGER, word_id INTEGER);
            CREATE TABLE word_pronunciation(
              id INTEGER PRIMARY KEY, source TEXT, ipa TEXT, pinyin TEXT, county TEXT,
              town TEXT, visibility INTEGER, views INTEGER, contributor_id INTEGER,
              word_id INTEGER, verifier_id INTEGER, upload_time TEXT
            );
            CREATE TABLE word_word_related_words(id INTEGER, from_word_id INTEGER, to_word_id INTEGER);
            CREATE TABLE word_character(
              id INTEGER, shengmu TEXT, ipa TEXT, pinyin TEXT, yunmu TEXT, shengdiao TEXT,
              character TEXT, county TEXT, town TEXT, traditional TEXT, type TEXT
            );
            CREATE TABLE website_dailyexpression(id INTEGER, english TEXT, mandarin TEXT, character TEXT, pinyin TEXT);
            CREATE TABLE article_article(
              id INTEGER PRIMARY KEY, views INTEGER, publish_time TEXT, update_time TEXT,
              title TEXT, content TEXT, cover TEXT, author_id INTEGER, visibility INTEGER,
              description TEXT
            );
            CREATE TABLE article_comment(id INTEGER PRIMARY KEY, content TEXT, time TEXT, article_id INTEGER, user_id INTEGER, parent_id INTEGER);
            CREATE TABLE word_word_related_articles(id INTEGER, word_id INTEGER, article_id INTEGER);
            CREATE TABLE quiz_quiz(
              id INTEGER PRIMARY KEY, question TEXT, options TEXT, answer INTEGER,
              explanation TEXT, visibility INTEGER, author_id INTEGER, voice_source TEXT, type TEXT
            );
            """)
        db.executemany(
            "INSERT INTO auth_user VALUES(?,?,?,?)",
            [
                (
                    1,
                    "source-account-one",
                    "synthetic-secret-one",
                    "one@example.invalid",
                ),
                (2, "Synthetic institutional fixture", "synthetic-secret-two", "two@example.invalid"),
                (
                    9,
                    "source-private-account",
                    "private-password-sentinel",
                    "private@example.invalid",
                ),
            ],
        )
        db.execute(
            "INSERT INTO user_userinfo VALUES(9,'private-contact-sentinel','private-place-sentinel')"
        )
        db.executemany(
            "INSERT INTO word_word VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    1,
                    "public word",
                    "public definition",
                    "",
                    "mandarin",
                    "ipa",
                    "py",
                    0,
                    1,
                    9,
                    "[]",
                ),
                (
                    2,
                    "hidden word",
                    "private definition sentinel",
                    "",
                    "",
                    "",
                    "",
                    0,
                    0,
                    9,
                    "[]",
                ),
            ],
        )
        db.execute(
            "INSERT INTO word_list VALUES(1,'public source list','review before release','','',2)"
        )
        db.executemany(
            "INSERT INTO word_listship VALUES(?,?,?)", [(1, 1, 1), (2, 1, 2)]
        )
        db.executemany(
            "INSERT INTO word_pronunciation VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    1,
                    "https://cos.example.invalid/audio/public.mp3",
                    "ipa",
                    "py",
                    "县",
                    "镇",
                    1,
                    0,
                    9,
                    1,
                    9,
                    "2026-01-01",
                ),
                (
                    2,
                    "https://private.example.invalid/audio.mp3",
                    "",
                    "",
                    "",
                    "",
                    1,
                    0,
                    9,
                    1,
                    9,
                    "2026-01-01",
                ),
            ],
        )
        db.execute("INSERT INTO word_word_related_words VALUES(1,1,2)")
        db.execute(
            "INSERT INTO word_character VALUES(1,'','ipa','py','','','字','','','','')"
        )
        db.execute(
            "INSERT INTO website_dailyexpression VALUES(1,'hello','你好','好','hǎo')"
        )
        db.executemany(
            "INSERT INTO article_article VALUES(?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    1,
                    0,
                    "2026-01-01",
                    "2026-01-01",
                    "public article",
                    "public content",
                    "",
                    9,
                    1,
                    "",
                ),
                (
                    2,
                    0,
                    "2026-01-01",
                    "2026-01-01",
                    "hidden article",
                    "private article sentinel",
                    "",
                    9,
                    0,
                    "",
                ),
            ],
        )
        db.executemany(
            "INSERT INTO article_comment VALUES(?,?,?,?,?,?)",
            [
                (1, "published public comment", "2026-01-01", 1, 9, None),
                (2, "private article comment sentinel", "2026-01-01", 2, 9, None),
            ],
        )
        db.executemany(
            "INSERT INTO word_word_related_articles VALUES(?,?,?)",
            [(1, 1, 1), (2, 1, 2)],
        )
        db.executemany(
            "INSERT INTO quiz_quiz VALUES(?,?,?,?,?,?,?,?,?)",
            [
                (1, "public quiz", "[]", 0, "", 1, 9, "", "standard"),
                (2, "private quiz sentinel", "[]", 0, "", 0, 9, "", "standard"),
            ],
        )
        db.commit()


class PublicProjectionTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"HINGHWA_ARCHIVE_BOOK_SOURCE_ID":"2", "HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID":"1", "BOX_SOURCE_INSTITUTION_NAME":"Synthetic institutional fixture", "BOX_AUDIO_HOST":"cos.example.invalid"})
        env.start()
        self.addCleanup(env.stop)

    def test_projection_contains_public_rows_and_no_source_identity_data(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "legacy.sqlite3"
            output = Path(directory) / "public.sqlite3"
            make_legacy_source(source)

            report = project_public(source, output)

            self.assertEqual(report["public_records"]["word_word"], 1)
            self.assertEqual(report["public_records"]["article_article"], 1)
            self.assertEqual(report["public_records"]["article_comment"], 1)
            with closing(sqlite3.connect(output.as_uri() + "?mode=ro", uri=True)) as db:
                tables = {
                    row[0]
                    for row in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    )
                }
                self.assertNotIn("django_session", tables)
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM auth_user").fetchone()[0], 2
                )
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM user_userinfo").fetchone()[0], 2
                )
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM user_userinfo WHERE telephone='' AND wechat='' AND qq='' AND avatar='' "
                    ).fetchone()[0],
                    2,
                )
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM word_word").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM word_pronunciation").fetchone()[0],
                    1,
                )
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM article_comment").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("SELECT user_id FROM article_comment").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("SELECT author_id FROM article_article").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("SELECT contributor_id FROM word_word").fetchone()[0], 1
                )
                serialized = " ".join(
                    str(value)
                    for table in tables
                    for row in db.execute(f'SELECT * FROM "{table}"')
                    for value in row
                )
                for private_marker in (
                    "private-password-sentinel",
                    "private@example.invalid",
                    "private-contact-sentinel",
                    "private-place-sentinel",
                    "private definition sentinel",
                    "private article sentinel",
                    "private article comment sentinel",
                    "private quiz sentinel",
                ):
                    self.assertNotIn(private_marker, serialized)


if __name__ == "__main__":
    unittest.main()
