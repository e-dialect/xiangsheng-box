import io
import json
from pathlib import Path
import tempfile
import unittest

from tools.materials.derive_hinghwa_phonology import (
    load_config,
    Sample,
    summarize,
    comparable_reading,
    selected_examples,
)

SYNTHETIC = tuple(Sample(x, x, "同一口音码", f"采点 {x}") for x in ("A", "B", "C"))
HEADER = "row_idx\tA_status\tA_reading\tB_status\tB_reading\tC_status\tC_reading\n"


class PhonologyAggregateTests(unittest.TestCase):
    def test_transcription_marks_never_replace_the_tone_category(self):
        self.assertEqual(comparable_reading("K--a8-1"), comparable_reading("k-a-1"))
        self.assertNotEqual(comparable_reading("K--a8-1"), comparable_reading("k-a-8"))
        self.assertNotEqual(comparable_reading("k-ã-1"), comparable_reading("k-a-1"))

    def test_examples_require_the_same_two_attested_rows(self):
        one = {"1": ("甲", (("k", "u"), "1"))}
        self.assertEqual(selected_examples(one, {"甲乙": ("1", "2")}), {})
        other = {"2": ("乙", (("k", "u"), "1"))}
        self.assertEqual(
            selected_examples({**one, **other}, {"甲乙": ("1", "2")}), {"examples": {"甲乙": True}}
        )
        with self.assertRaises(ValueError):
            selected_examples({**one, "2": ("别", (("k", "u"), "1"))}, {"甲乙": ("1", "2")})

    def test_attribution_and_matched_readings_use_only_common_observations(self):
        stream = io.StringIO(
            HEADER
            + "\n".join(
                [
                    "2\tobserved\tp-a-1\tobserved\tp-a-1\timputed\tp-a-1",
                    "3\tobserved\tK--ã-1\tobserved\tK--ã-2\tobserved\tm-u-2",
                    "4\timputed\tm-u-2\tobserved\tm-u-2\tobserved\tm-u-2",
                ]
            )
        )
        result = summarize(stream, SYNTHETIC, "Synthetic fixture")
        self.assertEqual(
            result["points"][1], {"code": "同一口音码", "sample": "采点 B", "key": "B"}
        )
        self.assertEqual(
            result["pairs"],
            [
                dict(a="A", b="B", common=2, identical=1, segmental=2),
                dict(a="A", b="C", common=1, identical=0, segmental=0),
                dict(a="B", b="C", common=2, identical=1, segmental=1),
            ],
        )

    def test_rejects_incomplete_provenance_and_duplicate_alignment(self):
        good = "2\tobserved\tp-a-1\tobserved\tp-a-1\tobserved\tp-a-1\n"
        examples = [
            HEADER + good + good,
            HEADER + good.replace("observed", "estimated"),
            HEADER + good.replace("p-a-1", "p-a"),
            HEADER + good.replace("observed", "imputed"),
            HEADER.replace("C_reading", "A_reading") + good,
        ]
        for content in examples:
            with self.subTest(content=content), self.assertRaises(ValueError):
                summarize(io.StringIO(content), SYNTHETIC, "Synthetic fixture")

    def test_external_config_preserves_the_supplied_attribution(self):
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / "config.json"
            config.write_text(json.dumps({
                "source": "Synthetic fixture",
                "samples": [p._asdict() for p in SYNTHETIC],
                "examples": {"甲乙": ["1", "2"]},
            }))
            data = HEADER + "1\tobserved\tx-a-1\tobserved\tx-a-1\tobserved\tx-a-1\n"
            result = summarize(io.StringIO(data), *load_config(config))
            self.assertEqual(result["source"], "Synthetic fixture")
            self.assertEqual(len(result["pairs"]), 3)
