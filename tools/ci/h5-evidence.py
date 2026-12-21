"""Collect timing metadata for a synthetic H5 E2E run."""

import json
import re
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

# Compose timestamps use UTC RFC3339Nano. Keep only milliseconds to match Playwright.
TIMESTAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3})\d*Z ")
DJANGO_TIME = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3})\] ")
DJANGO_REQUEST = re.compile(
    r'"(GET|HEAD|OPTIONS|POST|PUT|PATCH|DELETE) \S+ HTTP/\d\.\d" (\d{3})\s+\d+\s*$'
)
SQLITE_LOCK = re.compile(
    r"^(?:django\.db\.utils|sqlite3)\.OperationalError: database is locked\s*$"
)


SEARCH_STEPS = {"search-home", "search-click", "search-route", "search-ready"}


def failing_tests(suites):
    for suite in suites:
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                for result in test["results"]:
                    if result["status"] not in ("failed", "timedOut", "interrupted"):
                        continue
                    failure = {
                        "file": spec["file"],
                        "line": spec["line"],
                        "status": result["status"],
                        "startedAt": result["startTime"],
                        "durationMs": result["duration"],
                    }
                    # Arbitrary step names can include URL parameters or inputs.
                    steps = [
                        {
                            "phase": step["title"],
                            "durationMs": step["duration"],
                            "error": bool(step.get("error")),
                        }
                        for step in result.get("steps", [])
                        if step["title"] in SEARCH_STEPS
                    ]
                    if steps:
                        failure["searchNavigation"] = steps
                    yield failure
        yield from failing_tests(suite.get("suites", []))


def application_lines(directory):
    # The development stack writes request and exception records to the
    # default rotating file even when Django console logging is disabled.
    for log in sorted(directory.glob("all-*.log*")):
        if not log.is_file() or log.is_symlink():
            continue
        with log.open(errors="replace") as stream:
            stamp = None
            for line in stream:
                match = DJANGO_TIME.match(line)
                if match:
                    stamp = datetime.strptime(match[1], "%Y-%m-%d %H:%M:%S,%f")
                    stamp = stamp.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
                    stamp = stamp.astimezone(timezone.utc).isoformat(
                        timespec="milliseconds"
                    )
                # A traceback belongs to the preceding timestamped log record.
                if stamp and (match or SQLITE_LOCK.match(line)):
                    yield stamp.replace("+00:00", "Z") + " " + line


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
    console = list(backend_events(sys.stdin))
    application = list(backend_events(application_lines(Path(sys.argv[2]))))
    # Use one source per event type to avoid counting duplicate console output.
    sources = {}
    events = []
    for kind in ("http-response", "sqlite-lock"):
        preferred = [event for event in application if event["event"] == kind]
        fallback = [event for event in console if event["event"] == kind]
        events.extend(preferred or fallback)
        sources[kind] = "application" if preferred else "compose" if fallback else None
    events.sort(key=lambda event: event["time"])
    evidence = {
        "sources": sources,
        "playwrightReportAvailable": bool(report),
        "failedTests": list(failing_tests(report.get("suites", []))),
        "sqliteLockLogLines": sum(row["event"] == "sqlite-lock" for row in events),
        "backendEvents": events,
    }
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
