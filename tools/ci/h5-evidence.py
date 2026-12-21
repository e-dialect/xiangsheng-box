"""Collect timing metadata for a synthetic H5 E2E run."""

import json
import re
import sys
from pathlib import Path

# Compose timestamps use UTC RFC3339Nano. Keep only milliseconds to match Playwright.
TIMESTAMP = re.compile(r"\b(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3})\d*Z ")
DJANGO_REQUEST = re.compile(
    r'"(GET|HEAD|OPTIONS|POST|PUT|PATCH|DELETE) \S+ HTTP/\d\.\d" (\d{3})\s+\d+\s*$'
)
SQLITE_LOCK = re.compile(r"^(?:django\.db\.utils|sqlite3)\.OperationalError: database is locked\s*$")


def failing_tests(suites):
    for suite in suites:
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                for result in test["results"]:
                    if result["status"] not in ("failed", "timedOut", "interrupted"):
                        continue
                    yield {
                        "file": spec["file"],
                        "line": spec["line"],
                        "status": result["status"],
                        "startedAt": result["startTime"],
                        "durationMs": result["duration"],
                    }
        yield from failing_tests(suite.get("suites", []))


def backend_events(lines):
    for line in lines:
        stamp = TIMESTAMP.search(line)
        if not stamp:
            continue
        message = line[stamp.end() :]
        time = stamp[1] + "Z"
        request = DJANGO_REQUEST.search(message)
        if request:
            yield {
                "time": time,
                "event": "http-response",
                "method": request[1],
                "status": int(request[2]),
            }
        elif SQLITE_LOCK.match(message):
            yield {"time": time, "event": "sqlite-lock"}


def main():
    report_path = Path(sys.argv[1])
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    events = list(backend_events(sys.stdin))
    evidence = {
        "playwrightReportAvailable": bool(report),
        "failedTests": list(failing_tests(report.get("suites", []))),
        "sqliteLockLogLines": sum(row["event"] == "sqlite-lock" for row in events),
        "backendEvents": events,
    }
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
