"""Run the offline shell entry points with synthetic files and no deployment."""

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


class ReleaseVolumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "old"
        self.snapshot = self.root / "backup"
        self.output = self.root / "output"
        self.media = Path("media/合成/fixture.bin")
        (self.source / self.media.parent).mkdir(parents=True)
        (self.source / self.media).write_bytes(b"synthetic")
        (self.source / "config.env").write_text("excluded")
        self.db = self.source / "db.sqlite3"
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("""
                CREATE TABLE django_migrations(id INTEGER PRIMARY KEY);
                INSERT INTO django_migrations VALUES (1);
                CREATE TABLE users(id INTEGER PRIMARY KEY);
                INSERT INTO users VALUES (1);
                CREATE TABLE recordings(owner REFERENCES users(id), consent TEXT);
                INSERT INTO recordings VALUES (1, 'withdrawn');
            """)

    def invoke(self, action, *args, ok=True, scripts=SCRIPTS):
        result = subprocess.run(
            [scripts / "ops" / f"{action}.sh", *args],
            env={"PATH": os.defpath, "PYTHON": sys.executable, "ENV_FILE": "unused"},
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode == 0, ok, result)
        return result

    def backup(self):
        result = self.invoke("backup", self.source, self.snapshot)
        return result.stdout.strip().split("=")[1]

    def check_restored(self, path):
        self.assertEqual((path / "db.sqlite3").read_bytes(), self.db.read_bytes())
        self.assertEqual((path / self.media).read_bytes(), b"synthetic")
        self.assertFalse((path / "config.env").exists())
        self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_restore_only_local_volume_at_pinned_point(self):
        checksum = self.backup()
        self.check_restored(self.snapshot)
        self.invoke("restore", self.snapshot, self.output, "--sha256", checksum)
        self.check_restored(self.output)

    def use_wal(self, db):
        self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        db.execute("INSERT INTO users VALUES (2)")
        db.commit()

    def test_backup_restore_closed_wal_database_without_creating_sidecars(self):
        with closing(sqlite3.connect(self.db)) as db:
            self.use_wal(db)
        original = self.db.read_bytes()
        checksum = self.backup()
        self.invoke("restore", self.snapshot, self.output, "--sha256", checksum)
        for folder in (self.source, self.snapshot, self.output):
            self.assertEqual(
                [f.name for f in folder.glob("db.sqlite3*")], ["db.sqlite3"]
            )
            self.assertEqual((folder / "db.sqlite3").read_bytes(), original)

    def test_backup_refuses_uncheckpointed_wal_without_touching_source(self):
        with closing(sqlite3.connect(self.db)) as db:
            self.use_wal(db)
            wal = self.source / "db.sqlite3-wal"
            self.assertGreater(wal.stat().st_size, 0)
            before = {f: f.read_bytes() for f in self.source.glob("db.sqlite3*")}
            self.invoke("backup", self.source, self.snapshot, ok=False)
            self.assertFalse(self.snapshot.exists())
            self.assertEqual(
                {f: f.read_bytes() for f in self.source.glob("db.sqlite3*")}, before
            )
            self.assertEqual(
                db.execute("SELECT id FROM users ORDER BY id").fetchall(), [(1,), (2,)]
            )

    def test_restore_rejects_changed_files_and_wrong_manifest(self):
        checksum = self.backup()
        for file in ("db.sqlite3", self.media, "snapshot.json", "media/extra"):
            with self.subTest(file=file):
                path = self.snapshot / file
                original = path.read_bytes() if path.exists() else None
                path.write_bytes(b"changed")
                self.invoke(
                    "restore",
                    self.snapshot,
                    self.output,
                    "--sha256",
                    checksum,
                    ok=False,
                )
                self.assertFalse(self.output.exists())
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)

    def test_refuse_existing_nested_and_linked_paths(self):
        self.output.mkdir()
        marker = self.output / "keep"
        marker.write_text("unchanged")
        link = self.root / "link"
        link.symlink_to(self.source)
        for target in (self.output, self.source / "nested", link / "child", "/"):
            self.invoke("backup", self.source, target, ok=False)
        self.assertEqual(marker.read_text(), "unchanged")
        (self.source / "media/link").symlink_to(marker)
        self.invoke("backup", self.source, self.snapshot, ok=False)
        self.assertFalse(self.snapshot.exists())

    def test_refuse_sidecars_and_invalid_database(self):
        wal = self.source / "db.sqlite3-wal"
        wal.touch()
        self.invoke("backup", self.source, self.snapshot, ok=False)
        self.assertFalse(self.snapshot.exists())
        wal.unlink()
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("DELETE FROM users;")
        self.invoke("backup", self.source, self.snapshot, ok=False)
        self.assertFalse((self.snapshot / "snapshot.json").exists())

    def test_failed_upgrade_returns_failure_and_fresh_verified_rollback(self):
        self.check_upgrade(exit_code=1, change_media=False, ok=False)

    def test_media_change_requires_rollback_even_if_migrate_succeeds(self):
        self.check_upgrade(exit_code=0, change_media=True, ok=False)

    def test_database_only_upgrade_retains_original_and_needs_no_rollback(self):
        self.check_upgrade(exit_code=0, change_media=False, ok=True)

    def test_closed_wal_database_can_be_upgraded_without_rollback(self):
        with closing(sqlite3.connect(self.db)) as db:
            self.use_wal(db)
        self.check_upgrade(exit_code=0, change_media=False, ok=True)

    def check_upgrade(self, *, exit_code, change_media, ok):
        # Use a temporary repository so the command never invokes real Django.
        scripts = self.root / "scripts"
        shutil.copytree(SCRIPTS / "ops", scripts / "ops")
        for file in ("release_volume.py", "hinghwa_snapshot.py"):
            shutil.copyfile(SCRIPTS / file, scripts / file)
        backend = self.root / "backend/guantou"
        backend.mkdir(parents=True)
        (backend / "manage.py").write_text(f"""
import os, sqlite3, sys
from pathlib import Path
assert sys.argv[1:] == ['migrate', '--noinput']
assert os.environ['ENV_FILE'] == os.devnull
with sqlite3.connect(os.environ['SQLITE_PATH']) as db:
    db.execute("INSERT INTO django_migrations VALUES (2)")
if {change_media}:
    Path(os.environ['MEDIA_ROOT'], 'partial').touch()
sys.exit({exit_code})
""")
        original = self.db.read_bytes()
        self.invoke(
            "upgrade_with_rollback", self.source, self.output, ok=ok, scripts=scripts
        )
        self.assertEqual(self.db.read_bytes(), original)
        self.assertEqual((self.source / self.media).read_bytes(), b"synthetic")
        self.assertFalse((self.source / "media/partial").exists())
        self.check_restored(self.output / "snapshot")
        candidate = self.output / "candidate"
        with closing(sqlite3.connect(candidate / "db.sqlite3")) as db:
            self.assertEqual(
                db.execute("SELECT id FROM django_migrations ORDER BY id").fetchall(),
                [(1,), (2,)],
            )
            self.assertEqual(
                db.execute("SELECT owner, consent FROM recordings").fetchall(),
                [(1, "withdrawn")],
            )
        self.assertEqual((candidate / self.media).read_bytes(), b"synthetic")
        self.assertEqual((candidate / "media/partial").exists(), change_media)
        recovered = self.output / "recovered"
        if ok:
            self.assertFalse(recovered.exists())
        else:
            self.assertFalse((recovered / "media/partial").exists())
            self.check_restored(recovered)
