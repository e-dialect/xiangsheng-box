"""Convert transcriptions with an independently supplied JSON rule table."""

from functools import lru_cache
from itertools import product
import json
import os
from pathlib import Path
import re


@lru_cache(maxsize=4)
def _load(path, modified):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _rules():
    path = os.environ.get("BOX_ROMANIZATION_RULES")
    if not path:
        raise ValueError("Set BOX_ROMANIZATION_RULES to an authorized local JSON rule table")
    source = Path(path).resolve(strict=True)
    return _load(source, source.stat().st_mtime_ns)


def _parts(text, convention, rules):
    if not isinstance(text, str) or not text:
        raise ValueError("A transcription is required")
    spec = rules[convention]
    if text in spec.get("exceptions", {}):
        return tuple(spec["exceptions"][text])
    match = re.fullmatch(spec["pattern"], text)
    if not match:
        raise ValueError(f"Invalid {convention} transcription")
    return tuple(match.group(field) or "" for field in ("initial", "vowel", "coda", "tone"))


def _field(text, convention, field):
    initial, vowel, coda, tone = _parts(text, convention, _rules())
    return {"initial": initial, "final": vowel + coda, "tone": tone}[field]


def _mapped(value, tables, default):
    for rule in tables:
        if all(value.get(key) in choices for key, choices in rule.get("when", {}).items()):
            if default in rule["map"]:
                return rule["map"][default]
    return default


def _convert(text, source, destination):
    rules = _rules()
    values = dict(zip(("initial", "vowel", "coda", "tone"), _parts(text, source, rules)))
    tables = rules[source + "_to_" + destination]
    return "".join(_mapped(values, tables.get(field, []), token) for field, token in values.items())


def pinyin_to_tone(pinyin):
    return _field(pinyin, "pinyin", "tone")


def pinyin_to_initial(pinyin):
    return _field(pinyin, "pinyin", "initial")


def pinyin_to_final(pinyin):
    return _field(pinyin, "pinyin", "final")


def pinyin_to_ipa(pinyin):
    return _convert(pinyin, "pinyin", "ipa")


def ipa_to_tone(ipa):
    return _field(ipa, "ipa", "tone")


def ipa_to_initial(ipa):
    return _field(ipa, "ipa", "initial")


def ipa_to_final(ipa):
    return _field(ipa, "ipa", "final")


def ipa_to_pinyin(ipa):
    return _convert(ipa, "ipa", "pinyin")


def fuzzy_pinyin_candidates(pinyin):
    rules = _rules()
    initial, vowel, coda, tone = _parts(pinyin, "pinyin", rules)
    values = {"initial": initial, "final": vowel + coda, "tone": tone, "coda": coda}
    options = []
    for field in ("initial", "final", "tone"):
        candidate = _mapped(values, rules.get("fuzzy", {}).get(field, []), values[field])
        options.append(candidate if isinstance(candidate, list) else [candidate])
    return {"".join(row) for row in product(*options)}


# Compatibility names used by the historical spreadsheet readers.
pinyin_to_shengmu = pinyin_to_initial
pinyin_to_yunmu = pinyin_to_final
pinyin_to_IPA = pinyin_to_ipa
mohuyin = fuzzy_pinyin_candidates
IPA_to_tone = ipa_to_tone
IPA_to_shengmu = ipa_to_initial
IPA_to_yunmu = ipa_to_final
IPA_to_pinyin = ipa_to_pinyin
