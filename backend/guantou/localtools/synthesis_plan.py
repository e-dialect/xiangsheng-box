"""Plan automatic text readings from public evidence at the requested point."""

from collections import defaultdict
from dataclasses import dataclass
import re

from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import Trim

from guantou.character_register import reading_register_fields
from guantou.dialect_codes import resolve_dialect
from guantou.models import EntryWriting, EvidenceLink, PronunciationVariant
from heritage.models import Reading
from lexicon.queries import public_records
from lexicon.reader import reader_entries
from lexicon.reading_plans import JMCH_NOTE
from lexicon.reading_examples import public_reading_records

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
    connected_rule: str = ""
    whole_word: bool = False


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


def _headwords(text, dialect, scope=None):
    if dialect is None or (scope is not None and dialect.pk not in scope):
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
    visible = reader_entries(scope).values("pk")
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
            public_records(scope)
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


CITY = "闽.莆仙.莆田.城里"
LICHENG = "闽.莆仙.洋面.城里.荔城"


def _city_book_letters(letters, point, scope=None):
    # A regional book citation is usable only at its own micro-area. Never
    # propagate a root-level or neighbouring point's register across the tree.
    rows = defaultdict(list)
    if not point or point.qualified_code != LICHENG + ".城里":
        return rows
    if scope is not None and (point.pk not in scope or point.parent_id not in scope):
        return rows
    disputes = EvidenceLink.objects.filter(
        evidence_id=OuterRef("evidence_id"),
        relation_type=EvidenceLink.RelationType.DISPUTES,
    )
    records = public_reading_records(scope).filter(
        ~Exists(disputes),
        headword__in=letters,
        owns_entry=True,
        evidence__source_type="book",
        evidence__original_writing=F("headword"),
        raw__文白读="文",
    )
    links = EvidenceLink.objects.filter(
        evidence__sourcerecord__in=records,
        pronunciation_variant__entry_id=F("evidence__sourcerecord__entry_id"),
        pronunciation_variant__dialect_id=point.parent_id,
        pronunciation_variant__status="reviewed",
        pronunciation_variant__ipa_context="citation",
        pronunciation_variant__reading_type="literary",
        pronunciation_variant__surface_romanization=Trim(
            F("evidence__original_pronunciation")
        ),
    ).exclude(evidence__original_pronunciation="")
    for letter, raw in links.values_list(
        "evidence__sourcerecord__headword", "pronunciation_variant__ipa"
    ):
        if ipa := checked_ipa(raw, 1):
            rows[letter].append((ipa, True))
    return rows


def _reviewed_word_ipa(word, point, entries):
    # Independently reviewed words may have no book record. Never use this
    # path to substitute for the dictionary's own column and licence checks.
    variants = (
        PronunciationVariant.objects.filter(
            entry_id__in=entries,
            entry__status="reviewed",
            entry__entry_writings__is_current=True,
            entry__entry_writings__status="reviewed",
            entry__entry_writings__relation_type="primary",
            entry__entry_writings__writing__text=word,
            entry__dictionary_records__isnull=True,
            dialect=point,
            status="reviewed",
            ipa_context="connected",
        )
        .exclude(usage_note=JMCH_NOTE)
        .exclude(evidence_links__relation_type=EvidenceLink.RelationType.DISPUTES)
        .exclude(evidence_links__evidence__sourcerecord__isnull=False)
    )
    for raw in variants.values_list("ipa", flat=True):
        if ipa := checked_ipa(raw, len(word)):
            yield ipa


def _city_connected_pair(text, chunks, registers):
    # 莆仙方言调查报告 pp.32,38: open oral final + h → zero;
    # 阳去 + 阳入 (5+7) retains 11 + 4. No cross-word or punctuation joins.
    if len(text) != 2 or len(chunks) != 2 or len(registers) != 2:
        return ""
    left, right = (x[1] for x in chunks)
    if (
        left
        and right
        and re.search("[aeiouyɛɔøœ]11$", left)
        and re.fullmatch("h[^0-9]+ʔ4", right)
    ):
        return left + " " + right[1:]
    return ""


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
    if not dialect or CITY not in (dialect.qualified_code, *dialect.aliases):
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
    text,
    dialect_code,
    localities,
    style,
    *,
    native_word=None,
    connected_word=None,
    scope=None,
):
    """Protect exact public words and select a unique literary reading only for unmatched units.

    A city caller can render a complete recognized word with its existing native voice.
    A sequence with no usable evidence stays on the existing provider path.
    """
    if not parseable_text(text):
        return None
    dialect = resolve_dialect(dialect_code)
    city = dialect_code == CITY
    moved = dialect is not None and dialect.qualified_code != dialect_code
    if moved and (not city or CITY not in dialect.aliases):
        return None
    if moved and len(HAN.findall(text)) == 1:
        return None
    words = _headwords(text, dialect, scope)
    exact_word = text in words or re.sub(r"\W", "", text) in words
    if exact_word and (native_word or (connected_word and len(text) > 1)):
        # On the reclassified city tree, a public attested whole-word
        # contour has priority over the provider's single-character defaults.
        if moved and style == "connected" and text in words and connected_word:
            options = {
                ipa
                for row in connected_word(text)
                if (ipa := checked_ipa(row["ipa"], len(text)))
            }
            options.update(_reviewed_word_ipa(text, dialect, words[text]))
            if len(options) == 1:
                return AutomaticReading(options.pop(), whole_word=True)
            if options:
                raise ReadingPlanError("ambiguous", text)
        return None
    letters = set(HAN.findall(text))
    single = _letter_rows(letters, localities)
    if city and len(HAN.findall(text)) > 1:
        for letter, evidence in _city_book_letters(letters, dialect, scope).items():
            single[letter].extend(evidence)
    if moved and not any(lit for rows in single.values() for _, lit in rows):
        return None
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
    if city and style == "connected":
        joined = _city_connected_pair(text, chunks, literary)
        if joined:
            return AutomaticReading(
                joined, tuple(dict.fromkeys(literary)), "city-open-h-57"
            )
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
