"""Private search keys, never readings for display.

mandarin.gz contains 4500 isolated-character transliterations generated locally
with macOS ICU Han-Latin, normalized to lowercase ASCII (ü -> v, tones removed).
Take GB2312 level 1 in code order followed by the distinct single-character
Simplified-Traditional results from that sequence, stopping at 4500. Sorted
fixed-width UTF-8 records (3 + 6 bytes) avoid thousands of Python objects. This
small input aid cannot disambiguate polyphones. Local reviewed readings rank
first, and the caller supplies only those in the enabled language subtree.
"""

import gzip
import re
from functools import lru_cache
from pathlib import Path

from ..reading_scheme import flat_spelling
from .base import PhoneticCandidate


@lru_cache(maxsize=1)
def _table():
    return gzip.decompress(Path(__file__).with_name("mandarin.gz").read_bytes())


def mandarin(char):
    table = _table()
    key = char.encode("utf8")
    lo, hi = 0, len(table) // 9
    while lo < hi:
        mid = (lo + hi) // 2
        i = mid * 9
        pivot = table[i : i + 3]
        if key == pivot:
            return table[i + 3 : i + 9].rstrip().decode("ascii")
        if key < pivot:
            hi = mid
        else:
            lo = mid + 1
    return ""


def han_candidates(raw, local_lookup, split):
    if not re.fullmatch(r"[\u3400-\u9fff\U00020000-\U000323af]{1,4}", raw):
        return []
    beam = {"": 1.0}
    for char in raw:
        rows = local_lookup(char) if local_lookup else ()
        keys = {k: 1.0 for row in rows if (k := flat_spelling(row))}
        syllable = mandarin(char)
        if syllable:
            # Additional transfer hypotheses, never lexical equivalences.
            for extra in {
                "zi": ("sy", "si"),
                "zan": ("suang", "sang"),
                "shi": ("sy",),
                "lang": ("lorng",),
            }.get(syllable, ()):
                keys.setdefault(extra, 0.86)
            grid = split(syllable)
            if len(grid) == 1:
                for candidate in grid[0]:
                    keys.setdefault(candidate.key, 0.9 * candidate.weight)
        if not keys:
            return []
        options = {}
        for prefix, weight in beam.items():
            for key, w in list(keys.items())[:12]:
                joined = prefix + key
                options[joined] = max(options.get(joined, 0), weight * w)
        beam = dict(sorted(options.items(), key=lambda item: -item[1])[:48])
    return [
        PhoneticCandidate(k, "", 0.85 * w, "homophone_approx", "近音候选")
        for k, w in beam.items()
    ]
