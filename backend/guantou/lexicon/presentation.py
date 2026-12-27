"""Prepare default dictionary text while preserving the source excerpts."""

import re

from .parsing import MARKER, parse_definition
from .sources import DICTIONARY, JMCH, LEGACY, LITERARY

# Both printed books and the archived word table use explicit note boundaries.
# Ordinary list numbers, page references and examples are not note markers.
BOOK_NOTE = re.compile(r"‖|[◆■▲●]|○(?=\s*(?:另|参|见|也|又|音|按))")
_LETTERS = r"[a-zà-öø-ÿ\u0100-\u017fɑ-ʯʰⁿ\u0300-\u036f\u1e01-\u1eff'’\-]"
_VOWEL = r"[aeiouyàáâãäåæèéêëìíîïòóôõöøùúûüɑɐɒɔəɛɘɤʊʌøœɿʅẹệ]"
_TONE = r"(?:533|453|55|54|53|45|44|42|33|32|31|24|23|22|21|13|11|[1-7])"
_SYLLABIC_NASAL = r"(?:[mnŋ]|[tdk]?nn?[gɡŋ])[\u0300-\u036f]*"
_UNIT = rf"(?:(?={_LETTERS}*{_VOWEL}){_LETTERS}+|{_SYLLABIC_NASAL}){_TONE}"
_SEQUENCE = rf"(?:{_UNIT})+(?:(?:[ \t]+|[ \t]*[或、][ \t]*)(?:{_UNIT})+)*"
_TOKEN_BOUNDARY = r"A-Za-zà-öø-ÿ\u0100-\u017fɑ-ʯ\u1e01-\u1eff0-9"
BOOK_TRANSCRIPTION = re.compile(
    rf"(?<![{_TOKEN_BOUNDARY}])"
    rf"(?P<cue>另见|参看|参见|读如|读作|读为|音同|音为|也可念为|也念|又念|另念|则念|念为|念作|念)?\s*"
    rf"(?:\[{_SEQUENCE}\]|{_SEQUENCE})(?![{_TOKEN_BOUNDARY}])"
)
WRITTEN_CONTEXT = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af】」”》]")
_REGION_CODES = {
    "〔仙游游洋〕": "游洋",
    "〔山里游洋〕": "游洋",
    "〔莆田新县〕": "新县",
    "〔山里新县〕": "新县",
    "〔游洋〕": "游洋",
    "〔新县〕": "新县",
    "〔山里〕": "山里",
    "〔莆〕": "莆田",
    "〔仙〕": "仙游",
    "仙游游洋": "游洋",
    "莆田新县": "新县",
}


def book_body(text):
    return BOOK_NOTE.split(text, maxsplit=1)[0].rstrip()


def has_book_apparatus(text):
    return bool(BOOK_NOTE.search(text) or BOOK_TRANSCRIPTION.search(text))


def _show_reading_reference(match):
    cue = match["cue"]
    if cue in {"另见", "参看", "参见"}:
        return "读音参见原文"
    if cue in {"也可念为", "也念", "又念", "另念", "则念"}:
        return "另有读音，见原文"
    if cue:
        return "读音见原文"
    if WRITTEN_CONTEXT.fullmatch(match.string[: match.start()].rstrip()[-1:]):
        return ""
    return "〔原书标音见原文〕"


def _without_transcription(text):
    display = BOOK_TRANSCRIPTION.sub(_show_reading_reference, text)
    return re.sub(r"(?:〔原书标音见原文〕){2,}", "〔原书标音见原文〕", display)


def public_book_gloss(text, *, archived=False):
    """Format book text confirmed by the caller; leave authored prose alone."""
    if not archived or not has_book_apparatus(text):
        return text
    body = book_body(text)
    return _without_transcription(body) if body else "见原书说明"


def public_evidenced_gloss(text, records, *, sense_number=1):
    if not has_book_apparatus(text):
        return text
    for record in records:
        if record.edition.source not in (DICTIONARY, JMCH, LEGACY, LITERARY):
            continue
        original = record.evidence.original_gloss or record.evidence.original_text
        if text.strip() == original.strip() or any(
            sense.number == sense_number and sense.gloss == text.strip()
            for sense in parse_definition(original, source=record.edition.source).senses
        ):
            return public_book_gloss(text, archived=True)
    return text


def public_regional_note(note):
    """Display the geography and usage without the book's phonetic notation."""
    value = MARKER.sub("", note).strip()
    for original, public in _REGION_CODES.items():
        value = value.replace(original, public)
    return _without_transcription(value)
