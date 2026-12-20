import csv
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from files.legacy_inventory import LegacyInventory

EXPORTER = Path(__file__).resolve().parents[3] / "scripts/hinghwa_media_inventory.py"


def run_exporter(root):
    return subprocess.run(
        [sys.executable, str(EXPORTER)], cwd=root, capture_output=True, timeout=10
    )


def json_line(record):
    return (json.dumps(record) + "\n").encode()


class LegacyLocalInventoryTests(SimpleTestCase):
    def test_export_import_matches_direct_roots_and_correlates_cos(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "media"
            material = root / "material"
            uploaded = media / "image/owner/2026_10_02_秘密名.png"
            uploaded.parent.mkdir(parents=True)
            uploaded.write_bytes(b"image")
            audio = material / "audio/ %20 合成原始音.wav"
            audio.parent.mkdir(parents=True)
            audio.write_bytes(b"audio")
            completed = run_exporter(root)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            rows = [json.loads(line) for line in completed.stdout.splitlines()]
            self.assertEqual(rows[0]["roots"], ["media", "material"])
            self.assertEqual(rows[-1]["counts"], {"media": 1, "material": 1})
            self.assertEqual(rows[-1]["bytes"], 10)

            direct = LegacyInventory(report_key=b"k" * 32)
            direct.add_local(media, "media")
            direct.add_local(material, "material")
            imported = LegacyInventory(report_key=b"k" * 32)
            imported.add_local_inventory(BytesIO(completed.stdout))
            self.assertEqual(imported.report(), direct.report())

            cos = root / "cos.csv"
            digest = hashlib.sha256(b"image").hexdigest()
            cos.write_text(
                f"Key,Size,SHA256\nfiles/image/owner/2026/10/02/秘密名.png,5,{digest}\n",
                encoding="utf-8",
            )
            output = root / "redacted.json"
            stdout = StringIO()
            with TextIOWrapper(BytesIO(completed.stdout)) as stdin:
                with patch("sys.stdin", stdin):
                    call_command(
                        "audit_legacy_media",
                        "--local-inventory",
                        "-",
                        "--cos-inventory",
                        str(cos),
                        "--output",
                        str(output),
                        stdout=stdout,
                    )
            report_text = output.read_text(encoding="utf-8")
            report = json.loads(report_text)
            self.assertEqual(report["inputs"], {"media": 1, "material": 1, "cos": 1})
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                {row["same_key_copies"] for row in report["objects"]},
                {"verified_same", "single_location"},
            )
            self.assertIn(
                {"raw_syllable_material": 1},
                [row["references"] for row in report["objects"]],
            )
            for private in ("秘密名", "合成原始音", digest, "owner"):
                self.assertNotIn(private, report_text + stdout.getvalue())
            self.assertEqual(uploaded.read_bytes(), b"image")
            self.assertEqual(audio.read_bytes(), b"audio")

    def test_exporter_does_not_follow_links_and_skips_special_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = root / "outside"
            external.mkdir()
            target = external / "private-file"
            target.write_bytes(b"external bytes")
            media = root / "media"
            media.mkdir()
            (media / "linked-file").symlink_to(target)
            (media / "linked-directory").symlink_to(external)
            os.mkfifo(media / "private-pipe")
            (media / "file.bin").write_bytes(b"")
            completed = run_exporter(root)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            rows = [json.loads(line) for line in completed.stdout.splitlines()]
            self.assertEqual(rows[0]["roots"], ["media"])
            self.assertEqual(rows[1]["path"], "file.bin")
            self.assertEqual(rows[-1]["counts"], {"media": 1})
            self.assertEqual(rows[-1]["skipped"], 3)
            self.assertNotIn(b"private", completed.stdout + completed.stderr)

            (root / "material").symlink_to(external)
            denied = run_exporter(root)
            self.assertNotEqual(denied.returncode, 0)
            self.assertEqual(denied.stdout, b"")
            self.assertNotIn(b"outside", denied.stderr)

    def test_oversize_source_has_no_footer_and_leaks_no_name(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "media"
            media.mkdir()
            with (media / "private-size.bin").open("wb") as stream:
                stream.truncate(128 * 1024**2 + 1)
            completed = run_exporter(root)
            self.assertNotEqual(completed.returncode, 0)
            self.assertNotIn(b"footer", completed.stdout)
            self.assertNotIn(b"private-size", completed.stdout + completed.stderr)

    def test_corruption_is_rejected_before_any_copy_or_report_is_added(self):
        header = json_line({"type": "header", "version": 1, "roots": ["media"]})
        item = {
            "type": "file",
            "kind": "media",
            "path": "private.png",
            "size": 1,
            "sha256": hashlib.sha256(b"a").hexdigest(),
        }

        def payload(*records, **override):
            data = header + b"".join(json_line(record) for record in records)
            footer = {
                "type": "footer",
                "counts": {"media": len(records)},
                "bytes": len(records),
                "skipped": 0,
                "sha256": hashlib.sha256(data).hexdigest(),
                **override,
            }
            return data + json_line(footer)

        invalid_streams = {
            "truncated": payload(item)[:-9],
            "missing_footer": header + json_line(item),
            "checksum": payload(item, sha256="0" * 64),
            "counts": payload(item, counts={"media": 2}),
            "trailing": payload(item) + b"\n",
            "duplicate": payload(item, item),
            "traversal": payload({**item, "path": "nested/../private.png"}),
            "absolute": payload({**item, "path": "/private.png"}),
            "undeclared_root": payload({**item, "kind": "material"}),
            "negative_size": payload({**item, "size": -1}),
            "surrogate": payload({**item, "path": "bad\udc80.png"}),
            "long_row": header + b" " * 17_000 + b"\n",
        }
        for case, manifest in invalid_streams.items():
            with self.subTest(case=case):
                inventory = LegacyInventory()
                with self.assertRaises(ValueError):
                    inventory.add_local_inventory(BytesIO(manifest))
                self.assertFalse(inventory.input_counts)
                self.assertFalse(inventory.copies)

        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "report.json"
            with TextIOWrapper(BytesIO(invalid_streams["truncated"])) as stdin:
                with patch("sys.stdin", stdin), self.assertRaises(
                    CommandError
                ) as failure:
                    call_command(
                        "audit_legacy_media",
                        "--local-inventory",
                        "-",
                        "--output",
                        str(output),
                    )
            self.assertFalse(output.exists())
            self.assertNotIn("private.png", str(failure.exception))


def write_cos_inventory(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Key", "Size", "SHA256"))
        writer.writerows(rows)


class LegacyCopyDiagnosticsTests(SimpleTestCase):
    def test_inconsistent_positive_sizes_do_not_share_a_duplicate_fingerprint(self):
        with TemporaryDirectory() as tmp:
            cos = Path(tmp) / "cos.csv"
            digest = hashlib.sha256(b"same").hexdigest()
            write_cos_inventory(
                cos,
                [
                    (f"synthetic-{i}.png", size, digest)
                    for i, size in enumerate((4, 4, 5, 5))
                ],
            )
            inventory = LegacyInventory()
            inventory.add_cos(cos)
            report = inventory.report()
            self.assertEqual(report["duplicate_content"], [])
            self.assertEqual(
                report["copy_summary"]["duplicate_nonempty"]["extra_copies"], 0
            )

    def test_empty_unknown_conflicting_and_matching_copies_stay_distinct(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            uploads = root / "media/image/owner"
            uploads.mkdir(parents=True)
            local_files = {
                "private-local-zero.png": b"",
                "private-pair.png": b"valid",
                "private-other-key.png": b"valid",
                "private-both-empty.png": b"",
                "private-cos-zero.png": b"local",
                "private-unknown.png": b"known",
                "private-zero-unknown.png": b"",
                "private-different-data.png": b"left",
            }
            for filename, body in local_files.items():
                uploads.joinpath(f"2026_01_01_{filename}").write_bytes(body)
            source_material = root / "material/audio/private-syllable.wav"
            source_material.parent.mkdir(parents=True)
            source_material.touch()

            prefix = "files/image/owner/2026/01/01/"
            empty = hashlib.sha256(b"").hexdigest()
            valid = hashlib.sha256(b"valid").hexdigest()
            cos_records = {
                "private-local-zero.png": (5, valid),
                "private-pair.png": (5, valid),
                "private-both-empty.png": (0, empty),
                "private-cos-zero.png": (0, empty),
                "private-unknown.png": (None, hashlib.sha256(b"known").hexdigest()),
                "private-zero-unknown.png": (None, None),
                "private-different-data.png": (5, hashlib.sha256(b"right").hexdigest()),
                "private-positive-empty-sha.png": (1, empty),
                "private-cos-unknown.png": (None, valid),
            }
            cos = root / "cos.csv"
            write_cos_inventory(
                cos,
                [
                    (prefix + filename, *record)
                    for filename, record in cos_records.items()
                ],
            )
            inventory = LegacyInventory()
            inventory.add_local(root / "media", "media")
            inventory.add_local(root / "material", "material")
            inventory.add_cos(cos)
            for filename in (
                "private-local-zero.png",
                "private-both-empty.png",
                "private-absent.png",
            ):
                inventory.add_reference(
                    "article_article", "body", f"/{prefix}{filename}"
                )

            report = inventory.report()
            objects = {row["id"]: row for row in report["objects"]}

            def object_for(filename):
                return objects[inventory.opaque("key", prefix + filename)]

            incomplete = object_for("private-local-zero.png")
            self.assertEqual(incomplete["status"], "referenced")
            self.assertEqual(incomplete["same_key_copies"], "conflicting")
            self.assertFalse(
                incomplete["copy_diagnostics"]["verified_nonempty_cos_local_match"]
            )
            self.assertIn(
                "cos_nonempty_local_empty", incomplete["copy_diagnostics"]["conflicts"]
            )
            self.assertIn(
                "cos_empty_local_nonempty",
                object_for("private-cos-zero.png")["copy_diagnostics"]["conflicts"],
            )
            self.assertEqual(
                set(
                    object_for("private-different-data.png")["copy_diagnostics"][
                        "conflicts"
                    ]
                ),
                {"different_nonempty_sizes", "sha256_mismatch"},
            )
            self.assertEqual(
                object_for("private-positive-empty-sha.png")["copy_diagnostics"][
                    "conflicts"
                ],
                ["size_sha256_mismatch"],
            )
            self.assertEqual(
                object_for("private-pair.png")["same_key_copies"], "verified_same"
            )

            both_empty = object_for("private-both-empty.png")
            self.assertEqual(both_empty["status"], "referenced")
            self.assertEqual(both_empty["same_key_copies"], "unverified")
            self.assertEqual(
                both_empty["copy_diagnostics"]["availability"], "empty_only"
            )
            self.assertTrue(
                all(copy["fingerprint"] is None for copy in both_empty["copies"])
            )
            material = objects[
                inventory.opaque("key", "material/audio/private-syllable.wav")
            ]
            self.assertEqual(material["copy_diagnostics"]["availability"], "empty_only")

            unknown = object_for("private-unknown.png")
            self.assertEqual(unknown["same_key_copies"], "unverified")
            self.assertEqual(
                unknown["copy_diagnostics"]["counts"],
                {"empty": 0, "nonempty": 1, "unknown_size": 1},
            )
            zero_and_unknown = object_for("private-zero-unknown.png")
            self.assertEqual(
                zero_and_unknown["copy_diagnostics"]["availability"], "size_unknown"
            )
            self.assertEqual(zero_and_unknown["copy_diagnostics"]["conflicts"], [])
            self.assertEqual(
                object_for("private-absent.png")["status"],
                "missing_in_supplied_inventory",
            )
            self.assertEqual(
                report["coverage"]["inventory_scope"], "supplied_inputs_only"
            )

            summary = report["copy_summary"]
            self.assertEqual(
                summary["by_location"],
                {
                    "media": {"files": 8, "empty": 3, "nonempty": 5, "unknown_size": 0},
                    "material": {
                        "files": 1,
                        "empty": 1,
                        "nonempty": 0,
                        "unknown_size": 0,
                    },
                    "cos": {"files": 9, "empty": 2, "nonempty": 4, "unknown_size": 3},
                },
            )
            self.assertEqual(summary["same_key_counts"]["conflicting"], 4)
            self.assertEqual(summary["conflicts_by_reason"]["empty_vs_nonempty"], 2)
            self.assertEqual(
                summary["conflicts_by_reason"]["cos_nonempty_local_empty"], 1
            )
            self.assertEqual(summary["referenced_availability_counts"]["empty_only"], 2)
            self.assertEqual(
                summary["duplicate_nonempty"],
                {
                    "cross_key_groups": 1,
                    "cross_key_extra_keys": 2,
                    "groups_with_multiple_copies": 1,
                    "extra_copies": 3,
                },
            )
            self.assertEqual(len(report["duplicate_content"]), 1)
            self.assertEqual(len(report["duplicate_content"][0]["objects"]), 3)
            serialized = json.dumps(report)
            for private in ("private-", "image/owner", empty, valid):
                self.assertNotIn(private, serialized)

    def test_idle_candidates_require_dated_complete_window_and_nonempty_copies(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "media"
            media.mkdir()
            for filename, data in (
                ("candidate.png", b"ok"),
                ("zero.png", b""),
                ("conflict.png", b"ok"),
            ):
                media.joinpath(filename).write_bytes(data)
            cos = root / "cos.csv"
            write_cos_inventory(
                cos, [("media/conflict.png", 0, ""), ("unknown.png", "", "")]
            )
            log = root / "access.jsonl"
            request = {"path": "/also-seen.png", "status": 200}
            valid = {**request, "timestamp": "2026-01-18T08:00:00Z"}
            scenarios = {
                "no_rows": ([], False),
                "unknown_date": ([request], False),
                "outside_window": ([{**request, "timestamp": "2025-12-31"}], False),
                "one_undated_row": ([request, valid], False),
                "dated_window": ([valid], True),
            }
            for case, (requests, expect_idle) in scenarios.items():
                with self.subTest(case=case):
                    log.write_bytes(b"".join(json_line(row) for row in requests))
                    inventory = LegacyInventory()
                    inventory.add_local(media, "media")
                    inventory.add_cos(cos)
                    inventory.add_access_log(log, "jsonl")
                    report = inventory.report(
                        observed_since=date(2026, 1, 1),
                        observed_through=date(2026, 1, 31),
                    )
                    self.assertEqual(
                        report["coverage"]["idle_window_supported"], expect_idle
                    )
                    idle = {
                        row["id"]
                        for row in report["objects"]
                        if row["status"] == "idle_candidate"
                    }
                    self.assertEqual(
                        idle,
                        (
                            {inventory.opaque("key", "media/candidate.png")}
                            if expect_idle
                            else set()
                        ),
                    )
                    self.assertFalse(
                        inventory.report()["coverage"]["idle_window_supported"]
                    )
