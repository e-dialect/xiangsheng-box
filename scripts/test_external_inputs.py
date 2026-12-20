"""Exercise the source export using temporary, invented inputs only."""

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, filename)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


class ExportInputs(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional vector package not installed")
    def test_external_model_manifest_and_taxonomy(self):
        folder = SCRIPTS / "hinghwa_semantics"
        with TemporaryDirectory() as temp, patch.object(sys, "path", [str(folder), *sys.path]):
            import cluster
            import encode

            root = Path(temp)
            with self.assertRaisesRegex(ValueError, "models.json"):
                encode.model_config(root)
            file_hash = hashlib.sha256(b"synthetic fixture").hexdigest()
            manifest = {key: {"files": {"tokenizer.json": file_hash, "demo.onnx": file_hash}}
                        for key in ("encoder_a", "encoder_b")}
            (root / "models.json").write_text(json.dumps(manifest))
            self.assertEqual(encode.model_config(root), manifest)
            taxonomy = root / "local.txt"
            taxonomy.write_text("@root Sample\nsub Synthetic alpha beta gamma\n")
            self.assertEqual(cluster.shelves(taxonomy)["sub"]["seeds"], ["alpha", "beta", "gamma"])

    def test_font_scan_uses_supplied_samples(self):
        font = module("font_builder", SCRIPTS / "build-wordcard-font.py")
        with TemporaryDirectory() as temp:
            samples = Path(temp) / "samples.txt"
            samples.write_text("A2\nB7\n", encoding="utf-8")
            points = Path(temp) / "points.txt"
            with patch.object(font, "scan", return_value={"ui": {65, 66}}) as scan:
                with patch.object(sys, "argv", ["builder", "scan", "fixture.db", "--samples", str(samples), "--codepoints", str(points)]):
                    font.main()
                scan.assert_called_once_with(Path("fixture.db"), ["A2", "B7"])
                self.assertEqual(points.read_text(), "41 42\n")
