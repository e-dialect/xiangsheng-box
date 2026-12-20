import csv
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.materials import evaluate_hinghwa_phones as evaluation

from tools.materials.evaluate_hinghwa_phones import (
    CITY,
    CHENGGUAN,
    deduplicate,
    local_prompt_clips,
    record,
)


class CorpusTests(TestCase):
    def test_duplicate_or_conflicting_source_audio(self):
        rows = [
            (CITY, "character", "甲", b"first"),
            (CITY, "character", "甲", b"first"),
            (CITY, "word", "甲乙", b"other"),
            (CHENGGUAN, "word", "甲乙", b"other"),
            (CITY, "word", "乙甲", None),
        ]
        keep, audit = deduplicate(rows)
        self.assertEqual(keep, [rows[0], rows[-1]])
        self.assertEqual(audit["source_rows"], 5)
        self.assertEqual(audit["distinct_decoded_pcm"], 2)
        self.assertEqual(audit["conflicting_pcm_excluded"], 1)
        self.assertNotIn("first", str(audit))

    def test_scope_and_missing_file_count_do_not_read_other_points(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("correct", "offsite", "blank"):
                (root / name).write_bytes(name.encode())
            f = root / "prompts.csv"
            with f.open("w", newline="") as stream:
                out = csv.writer(stream)
                out.writerow(["site", "kind", "text", "path"])
                out.writerows(
                    [
                        (CITY, "character", "甲", "correct"),
                        ("offsite-synthetic", "character", "甲", "offsite"),
                        (CHENGGUAN, "word", "甲乙", "missing"),
                        (CHENGGUAN, "character", "甲乙", "blank"),
                    ]
                )
            counts = Counter()
            decode = Mock(return_value=b"pcm")
            rows = list(
                local_prompt_clips(f, root, "ffmpeg", decode, ValueError, counts)
            )
            self.assertEqual(rows, [(CITY, "character", "甲", b"pcm")])
            self.assertEqual(
                counts,
                {
                    "outside_exact_points": 1,
                    "file_missing_or_oversized": 1,
                    "missing_task_or_gold": 1,
                },
            )
            decode.assert_called_once_with(b"correct", "ffmpeg")

    def test_separate_coverage_and_recognition_denominators(self):
        groups = [
            {
                "phones": "ti",
                "homophones": 2,
                "items": [{"text": "甲"}, {"text": "乙"}],
            },
            {"phones": "te", "homophones": 1, "items": [{"text": "丙"}]},
        ]
        score = Counter()
        record(score, "乙", "character", True, groups)
        record(score, "丙", "character", True, groups)
        record(score, "丁", "character", False, [])
        self.assertEqual((score["eligible"], score["vocabulary_covered"]), (3, 2))
        self.assertEqual(
            (score["correct_first_group"], score["correct_any_returned_group"]), (1, 2)
        )
        self.assertEqual(score["correct_first_group_unique_item"], 0)
        acoustic = Counter()
        record(acoustic, "te", "syllable", True, groups)
        self.assertEqual(acoustic["correct_any_returned_group"], 1)
        self.assertEqual(acoustic["correct_first_group"], 0)


class SurveyTests(TestCase):
    def test_reference_wave_and_transcript_stay_within_original_point(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            extracts = root / "extracted"
            rows = []
            members = {}
            for site, duration in (
                ("point-b", 3),
                ("point-c", 3),
                ("point-d", 4),
                ("point-e", 2),
            ):
                folder = extracts / site / "character"
                folder.mkdir(parents=True)
                table = folder / "table.csv"
                table.write_text("0001,甲,ti53,备注\n0002,乙,tu21,\n", encoding="utf8")
                members[str(table.relative_to(extracts))] = evaluation.filehash(table)
                for num, ch, secs in (("0001", "甲", duration), ("0002", "乙", 7)):
                    clip = folder / f"{num}_{ch}.mp3"
                    clip.write_bytes((site + num).encode())
                    rows.append(
                        {
                            "site": site,
                            "task": "character",
                            "speaker_bin": "unspecified",
                            "seconds": secs,
                            "dedup": "keep",
                            "qc": "pass",
                            "path": str(clip.relative_to(extracts)),
                            "mp3_sha256": evaluation.filehash(clip),
                        }
                    )
            manifest = root / "local_audio_manifest.json"
            manifest.parent.mkdir(exist_ok=True)
            manifest.write_text(json.dumps(rows))
            ledger = root / "archive_member_sha256.json"
            ledger.write_text(json.dumps(members))
            info = {}
            decoder = Mock(return_value=b"pcm")
            with patch.object(
                evaluation, "SURVEY_MEMBERS", evaluation.filehash(ledger)
            ), patch.object(
                evaluation, "SURVEY_MANIFEST", evaluation.filehash(manifest)
            ):
                data = list(
                    evaluation.survey_clips(
                        root,
                        "ff",
                        decoder,
                        ValueError,
                        info,
                        Mock(),
                        lambda i, s: (1, 2),
                    )
                )
            self.assertEqual(
                data,
                [
                    (CHENGGUAN, "survey_character", "甲", b"pcm"),
                    (CHENGGUAN, "survey_character", "乙", None),
                ],
            )
            self.assertEqual(len(info), 4)
            self.assertEqual(info["point-d"]["character"]["nonempty_ipa"], 2)
            self.assertEqual(
                info["point-b"]["character"]["within_5_seconds"], 1
            )
            decoder.assert_called_once()
