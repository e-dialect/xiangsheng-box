"""The deliberately invented symbols test the rule engine, not a regional reading."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.materials.puxian import romanization


class ExternalTranscriptionTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        path = Path(root.name) / "rules.json"
        pattern = r"(?P<initial>[zx])(?P<vowel>[av])(?P<coda>q?)(?P<tone>[1-9]*)"
        path.write_text(json.dumps({
            "pinyin": {"pattern": pattern}, "ipa": {"pattern": pattern},
            "pinyin_to_ipa": {"initial": [{"map": {"z": "x"}}], "tone": [{"map": {"7": "9"}}]},
            "ipa_to_pinyin": {"initial": [{"map": {"x": "z"}}], "tone": [{"map": {"9": "7"}}]},
            "fuzzy": {"tone": [{"when": {"coda": ["q"]}, "map": {"": ["4", "7"]}}]},
        }))
        env = patch.dict(os.environ, {"BOX_ROMANIZATION_RULES": str(path)})
        env.start()
        self.addCleanup(env.stop)

    def test_split(self):
        self.assertEqual(romanization.pinyin_to_initial("zaq7"), "z")
        self.assertEqual(romanization.pinyin_to_final("zaq7"), "aq")
        self.assertEqual(romanization.pinyin_to_tone("zaq7"), "7")

    def test_round_trip(self):
        self.assertEqual(romanization.pinyin_to_ipa("za7"), "xa9")
        self.assertEqual(romanization.ipa_to_pinyin("xa9"), "za7")

    def test_fuzzy(self):
        self.assertEqual(romanization.fuzzy_pinyin_candidates("zaq"), {"zaq4", "zaq7"})
        self.assertEqual(romanization.fuzzy_pinyin_candidates("za7"), {"za7"})

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            romanization.pinyin_to_ipa("a human sentence")
