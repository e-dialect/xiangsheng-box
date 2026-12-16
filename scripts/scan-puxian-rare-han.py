#!/usr/bin/env python3
"""Summarize extension ideographs in public Puxian forms on an immutable snapshot."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
import sys


def risk_range(code):
    if 0x3400 <= code <= 0x4DBF:
        return "ext_a"
    if 0x20000 <= code <= 0x2A6DF:
        return "ext_b"
    if 0x2A700 <= code <= 0x2EE5F or 0x30000 <= code <= 0x3347F:
        return "ext_c_plus"
    if 0xF900 <= code <= 0xFAFF or 0x2F800 <= code <= 0x2FA1F:
        return "compatibility"
    if 0xE000 <= code <= 0xF8FF or 0xF0000 <= code <= 0x10FFFD:
        return "private_use"
    if 0xE0100 <= code <= 0xE01EF or 0xFE00 <= code <= 0xFE0F:
        return "variation_selector"
    return ""


def inspect_rows(rows):
    count = 0
    words = set()
    banana_count = 0
    for word in rows.iterator(chunk_size=1000):
        count += 1
        words.add(word)
        banana_count += "𧀦" in word

    points, uncommon, risk_forms = set(), Counter(), 0
    for word in words:
        characters = {ord(char) for char in word}
        points.update(characters)
        risky = {code for code in characters if risk_range(code)}
        uncommon.update(risky)
        risk_forms += bool(risky)
    return {
        "records": count,
        "forms": len(words),
        "distinct_chars": len(points),
        "by_range": dict(Counter(risk_range(code) for code in uncommon)),
        "risky_forms": risk_forms,
        "banana_count": banana_count,
        "risk_points": {f"{code:X}": times for code, times in sorted(uncommon.items())},
    }


def scan(db_file, edition):
    backend = Path(__file__).resolve().parents[1] / "backend/guantou"
    sys.path.insert(0, str(backend))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    os.environ["ENV_FILE"] = os.devnull
    os.environ["SQLITE_PATH"] = (
        db_file.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
    )

    import django

    django.setup()
    from django.db import connection
    from guantou.models import EntryWriting
    from lexicon.models import SourceRecord
    from lexicon.queries import public_entries
    from lexicon.sources import DICTIONARY, JMCH, LEGACY, LITERARY
    from siteconfig.stations import root_for

    with connection.cursor() as cursor:
        cursor.execute("PRAGMA query_only=ON")
    entries = public_entries(root_for("pxm").descendant_ids())
    result = {}
    for source in (DICTIONARY, JMCH, LITERARY, LEGACY):
        result[source] = inspect_rows(
            SourceRecord.objects.filter(
                edition__source=source,
                edition__edition=edition,
                edition__public=True,
                entry__in=entries,
            ).values_list("headword", flat=True)
        )
    result["public_writings"] = inspect_rows(
        EntryWriting.objects.filter(entry__in=entries, is_current=True)
        .exclude(status=EntryWriting.Status.REJECTED)
        .values_list("writing__text", flat=True)
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--edition", required=True)
    args = parser.parse_args()
    print(json.dumps(scan(args.snapshot, args.edition), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
