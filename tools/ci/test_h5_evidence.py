import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report = self.root / "playwright.json"

    def collect(self, console=""):
        output = subprocess.check_output(
            [
                sys.executable,
                Path(__file__).with_name("h5-evidence.py"),
                self.report,
                self.root,
            ],
            text=True,
            input=console,
        )
        self.assertNotIn("private-fixture", output)
        return json.loads(output)

    def test_rotated_application_log_and_traceback_match_failed_test_in_utc(self):
        result = dict(
            status="timedOut",
            startTime="2026-01-01T16:00:00.000Z",
            duration=300,
            error="private-fixture",
        )
        spec = dict(file="example.spec.js", line=3, tests=[dict(results=[result])])
        self.report.write_text(
            json.dumps(dict(suites=[dict(suites=[dict(specs=[spec])])]))
        )
        (self.root / "all-example.log.1").write_text(
            '[2026-01-02 00:00:00,123] [ERROR] - "POST /private-fixture HTTP/1.1" 500 42\n'
            "django.db.utils.OperationalError: database is locked\n"
        )
        data = self.collect(
            '2026-01-01T16:00:00.123456789Z "POST /private-fixture HTTP/1.1" 500 42\n'
        )
        self.assertEqual(data["failedTests"][0]["line"], 3)
        self.assertEqual(data["sqliteLockLogLines"], 1)
        self.assertEqual(len(data["backendEvents"]), 2)
        self.assertEqual(
            data["backendEvents"][0],
            {
                "time": "2026-01-01T16:00:00.123Z",
                "event": "http-response",
                "method": "POST",
                "status": 500,
            },
        )
        self.assertEqual(data["sources"]["http-response"], "application")

    def test_compose_fallback_when_no_report_or_file(self):
        data = self.collect(
            '2026-01-01T16:00:00.000123456Z "GET /private-fixture HTTP/1.1" 200 42\n'
        )
        self.assertFalse(data["playwrightReportAvailable"])
        self.assertEqual(data["failedTests"], [])
        self.assertEqual(data["sources"]["http-response"], "compose")
        self.assertIsNone(self.collect()["sources"]["http-response"])
