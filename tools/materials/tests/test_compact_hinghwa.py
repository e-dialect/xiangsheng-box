import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.materials.compact_hinghwa import compact, prepare, risk_index, signature


class CompactTests(unittest.TestCase):
    def setUp(self):
        self.db = db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE guantou_writingform(id INTEGER PRIMARY KEY,shared INTEGER);
            CREATE TABLE guantou_entrywriting(id INTEGER PRIMARY KEY,entry_id INTEGER,
                writing_id INTEGER REFERENCES guantou_writingform);
            CREATE TABLE guantou_legacyimportrecord(id INTEGER PRIMARY KEY,target_id INTEGER,metadata TEXT);
            CREATE TABLE guantou_curationaction(target_id INTEGER);
            CREATE TABLE files_mediareference(target_id INTEGER);
            CREATE TABLE files_mediaillustration(target_id INTEGER);
            INSERT INTO guantou_writingform VALUES(3,0),(4,0);
            INSERT INTO guantou_entrywriting VALUES(5,1,3),(6,2,4);
            INSERT INTO guantou_legacyimportrecord VALUES(7,1,'{"writing_form_id":3,"sense_id":9}');
        """)
        self.pair = (1, 2, 7, 5, 3, 4)

    def test_only_release_a_redundant_form(self):
        with self.db:
            compact(self.db, [self.pair])
        self.assertEqual(
            [
                tuple(row)
                for row in self.db.execute(
                    "select entry_id,writing_id from guantou_entrywriting order by entry_id"
                )
            ],
            [(1, 4), (2, 4)],
        )
        ledger = self.db.execute(
            """select json_extract(metadata,'$.archived_writing_form_id'),
            json_extract(metadata,'$.writing_form_id'), json_extract(metadata,'$.sense_id')
            from guantou_legacyimportrecord"""
        ).fetchone()
        self.assertEqual(tuple(ledger), (3, 4, 9))
        self.assertFalse(self.db.execute("pragma foreign_key_check").fetchall())

    def test_shared_form_stops_and_rolls_back(self):
        self.db.execute("insert into guantou_entrywriting values(8,9,3)")
        self.db.commit()
        with self.assertRaises(ValueError), self.db:
            compact(self.db, [self.pair])
        self.assertEqual(
            self.db.execute(
                "select writing_id from guantou_entrywriting where id=5"
            ).fetchone()[0],
            3,
        )

    def test_unknown_dependency_blocks(self):
        self.db.executescript("""
            CREATE TABLE guantou_entry(id INTEGER PRIMARY KEY);
            CREATE TABLE guantou_entrybookmark(entry_id INTEGER REFERENCES guantou_entry);
            INSERT INTO guantou_entry VALUES(1);
            INSERT INTO guantou_entrybookmark VALUES(1);
        """)
        self.assertIn("guantou_entrybookmark", risk_index(self.db)["guantou_entry", 1])

    def test_no_live_snapshot(self):
        with TemporaryDirectory() as root:
            backup = Path(root) / "fixture.sqlite3"
            backup.touch()
            Path(str(backup) + "-wal").touch()
            with self.assertRaisesRegex(ValueError, "frozen"):
                prepare(backup)

    def test_preserve_tones_and_unmarked_syllable_boundaries(self):
        raw = ("甲乙", "一样", "ka1 i2", "ka i")
        for alternate in ("ka1 i3", "ka i2", "ka12"):
            self.assertNotEqual(
                signature(raw), signature((*raw[:2], alternate, raw[3]))
            )
        self.assertNotEqual(signature(raw), signature((*raw[:3], "kai")))
