"""Plan automatic text readings from public evidence at the requested point."""

from collections import defaultdict
from dataclasses import dataclass
import re

from django.db.models import Q

from guantou.character_register import reading_register_fields
from guantou.dialect_codes import resolve_dialect
from guantou.models import EntryWriting, PronunciationVariant
from heritage.models import Reading
from lexicon.queries import public_records
from lexicon.reader import reader_entries
from lexicon.reading_plans import JMCH_NOTE

from .accent_formants import normalize
from .connected_speech import jmch_voices

HAN = re.compile(r"[㐀-䶿一-鿿𠀀-𲎯]")
TEXT = re.compile(r"[㐀-䶿一-鿿𠀀-𲎯\s，。！？、；：,.!?;:]+")
TONE = re.compile(r"[^\s\d]+[1-5]{1,3}")
MAX_WORD = 24
MAX_NATIVE_WORDS = 4


@dataclass(frozen=True)
class AutomaticReading:
    ipa: str
    literary: tuple = ()


class ReadingPlanError(ValueError):
    def __init__(self, reason, text):
        super().__init__(text)
        self.reason = reason
        self.text = text


def marked_literary(value):
    return (value or "").strip().lower() in {"literary", "文", "文读", "文讀"}


def parseable_text(text):
    return bool(TEXT.fullmatch(text) and HAN.search(text))


def checked_ipa(value, length):
    """Preserve attested contours and require one complete toned token per Han character."""
    value = normalize(value)
    units = value.split()
    return (
        value
        if len(units) == length and all(TONE.fullmatch(unit) for unit in units)
        else ""
    )


def _headwords(text, dialect):
    if dialect is None:
        return {}
    spellings = {text}
    for phrase in re.findall(HAN.pattern + "+", text):
        spellings.update(
            phrase[start:stop]
            for start in range(len(phrase))
            for stop in range(start + 1, min(len(phrase), start + MAX_WORD) + 1)
        )
    words = defaultdict(set)
    # Small IN chunks keep the same query portable to the SQLite test/staging database.
    ordered = sorted(spellings)
    visible = reader_entries(None).values("pk")
    local = PronunciationVariant.objects.filter(
        dialect=dialect, status=PronunciationVariant.Status.REVIEWED
    ).values("entry_id")
    for start in range(0, len(ordered), 400):
        names = ordered[start : start + 400]
        for writing, entry_id in (
            EntryWriting.objects.filter(
                entry_id__in=visible,
                is_current=True,
                relation_type=EntryWriting.RelationType.PRIMARY,
                status__in=(EntryWriting.Status.DRAFT, EntryWriting.Status.REVIEWED),
                writing__text__in=names,
            )
            .filter(entry_id__in=local)
            .values_list("writing__text", "entry_id")
        ):
            words[writing].add(entry_id)
        for writing, entry_id in (
            public_records(None)
            .filter(entry_id__in=local, headword__in=names)
            .values_list("headword", "entry_id")
        ):
            words[writing].add(entry_id)
    return words


def _letter_rows(letters, localities):
    rows = defaultdict(list)
    for item in Reading.objects.filter(locality__in=localities).filter(
        Q(character__in=letters) | Q(traditional__in=letters)
    ):
        ipa = checked_ipa(item.ipa, 1)
        if not ipa:
            continue
        literary = marked_literary(reading_register_fields(item)["reading_type"])
        for letter in {item.character, item.traditional} & letters:
            rows[letter].append((ipa, literary))
    return rows


def _choose(rows, text, *, fallback=False):
    preferred = {ipa for ipa, literary in rows if literary}
    sounds = preferred if fallback and preferred else {ipa for ipa, _ in rows}
    if not sounds:
        raise ReadingPlanError("missing", text)
    if len(sounds) > 1:
        raise ReadingPlanError("ambiguous", text)
    return next(iter(sounds)), bool(fallback and preferred)


def fixed_headword(text, dialect_code):
    dialect = resolve_dialect(dialect_code)
    return bool(
        dialect
        and dialect.qualified_code == dialect_code
        and text in _headwords(text, dialect)
    )


def city_inventory_word(word, style):
    """After a native miss, only an unambiguous *whole* JMCH reading may replace it."""
    if not 1 <= len(word) <= MAX_WORD or not all(HAN.fullmatch(ch) for ch in word):
        return None
    if len(word) > 1 and style != "connected":
        return None
    voices = jmch_voices([word])
    options = set(voices.values())
    if len(options) != 1 or None in options:
        return None
    source, _, target = options.pop()
    dialect = resolve_dialect("闽.莆仙.莆田.城里")
    if not dialect or dialect.qualified_code != "闽.莆仙.莆田.城里":
        return None
    entries = _headwords(word, dialect).get(word)
    if not entries:
        return None
    alternatives = (
        PronunciationVariant.objects.filter(
            dialect=dialect,
            entry_id__in=entries,
            status=PronunciationVariant.Status.REVIEWED,
        )
        .exclude(pk__in=[pk for pk, _ in voices])
        .values_list("ipa", flat=True)
    )
    if any(normalize(ipa) not in {source, target} for ipa in alternatives):
        return None
    if len(word) == 1 and any(
        ipa != target for ipa, _ in _letter_rows({word}, ("莆田 城里",)).get(word, [])
    ):
        return None
    return source, target


def automatic_reading(
    text, dialect_code, localities, style, *, native_word=None, connected_word=None
):
    """Protect exact public words and select a unique literary reading only for unmatched units.

    A city caller can render a complete recognized word with its existing native voice.
    A sequence with no usable evidence stays on the existing provider path.
    """
    if not parseable_text(text):
        return None
    dialect = resolve_dialect(dialect_code)
    if dialect is not None and dialect.qualified_code != dialect_code:
        return None
    words = _headwords(text, dialect)
    exact_word = text in words or re.sub(r"\W", "", text) in words
    if exact_word and (native_word or (connected_word and len(text) > 1)):
        return None
    letters = set(HAN.findall(text))
    single = _letter_rows(letters, localities)
    fields = (
        PronunciationVariant.objects.filter(
            dialect=dialect,
            status=PronunciationVariant.Status.REVIEWED,
            entry_id__in=set().union(*words.values()),
        ).values_list(
            "entry_id", "ipa", "ipa_context", "reading_type", "id", "usage_note"
        )
        if words
        else []
    )
    variants = defaultdict(list)
    # The phrase path already takes connected words through dictionary_options.
    # Resolve single-character JMCH variants in one batch at the same point.
    city = dialect_code == "闽.莆仙.莆田.城里"
    approved = jmch_voices(letters) if city and words else {}
    for entry_id, ipa, context, register, pk, note in fields:
        variants[entry_id].append((ipa, context, marked_literary(register), pk, note))

    def word_rows(word):
        contexts = {style} if len(word) > 1 else {"citation", "original"}
        rows = []
        for entry_id in words.get(word, ()):
            for value, context, literary, pk, note in variants[entry_id]:
                if context not in contexts:
                    continue
                if city and (note == JMCH_NOTE or (pk, word) in approved):
                    voice = approved.get((pk, word))
                    if not voice:
                        continue
                    value = voice[2]
                if ipa := checked_ipa(value, len(word)):
                    rows.append((ipa, literary))
        return rows

    if not any(single.values()) and not variants:
        return None
    chunks = []
    literary = []
    for phrase in re.findall(HAN.pattern + "+", text):
        offset = 0
        while offset < len(phrase):
            word = next(
                (
                    phrase[offset:end]
                    for end in range(
                        min(len(phrase), offset + MAX_WORD), offset + 1, -1
                    )
                    if phrase[offset:end] in words
                ),
                "",
            )
            if word:
                if style == "connected" and connected_word:
                    choices = [
                        (ipa, False)
                        for row in connected_word(word)
                        if (ipa := checked_ipa(row["ipa"], len(word)))
                    ]
                else:
                    choices = word_rows(word)
                if not choices and native_word:
                    chunks.append((word, None))
                else:
                    ipa, _ = _choose(choices, word)
                    chunks.append((word, ipa))
                offset += len(word)
                continue
            letter = phrase[offset]
            ipa, is_literary = _choose(
                single.get(letter, []) + word_rows(letter), letter, fallback=True
            )
            if is_literary:
                literary.append(letter)
            chunks.append((letter, ipa))
            offset += 1
    audio = []
    native = {}
    for word, ipa in chunks:
        if ipa is not None:
            audio.append(ipa)
            continue
        if word not in native:
            if len(native) >= MAX_NATIVE_WORDS:
                raise ReadingPlanError("missing", word)
            native[word] = checked_ipa(native_word(word, style), len(word))
        if not native[word]:
            raise ReadingPlanError("missing", word)
        audio.append(native[word])
    return AutomaticReading(" ".join(audio), tuple(dict.fromkeys(literary)))
