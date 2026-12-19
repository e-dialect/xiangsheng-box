"""Read public connected pronunciations without borrowing another point's column."""

from django.db.models import Exists, F, OuterRef

from guantou.models import EvidenceLink, PronunciationVariant
from guantou.reading_scheme import VERSION
from lexicon.jmch_audit import audit_jmch
from lexicon.models import SourceRecord
from lexicon.queries import public_records
from lexicon.reader import reader_entries
from lexicon.reading_plans import JMCH_NOTE
from lexicon.sources import DICTIONARY, JMCH, SOURCES, public_title
from .accent_examples import SPELLING
from .accent_formants import normalize, parse

JMCH_REPAIR_VERSION = "pxm-jmch-repair-v1"


def connected_spelling(text, ipa, plan, version, note, context):
    tokens = plan.split()
    if (
        version == VERSION
        and context == "connected"
        and len(tokens) == len(text) == len(normalize(ipa).split())
        and all(SPELLING.fullmatch(token) for token in tokens)
        and "待核" not in note
        and "未核" not in note
    ):
        return " ".join(tokens)
    return ""


def _book_links(records, city):
    # Keep the public entry, edition, original point column, evidence link
    # and reviewed reading together. A neighbouring place or a private edition
    # must not supply a missing transcription.
    locality, branch = ("城里", "莆田") if city else ("城关", "仙游")
    return EvidenceLink.objects.filter(
        evidence__sourcerecord__in=records,
        pronunciation_variant__entry_id=F("evidence__sourcerecord__entry_id"),
        pronunciation_variant__status=PronunciationVariant.Status.REVIEWED,
        pronunciation_variant__dialect__code=locality,
        pronunciation_variant__dialect__parent__code=branch,
        pronunciation_variant__dialect__parent__parent__code="莆仙",
        pronunciation_variant__dialect__parent__parent__parent__code="闽",
        pronunciation_variant__dialect__parent__parent__parent__parent__isnull=True,
    ).exclude(relation_type=EvidenceLink.RelationType.DISPUTES)


def jmch_voices(words, *, variant=None):
    """One query per batch. A private/disputed/stale reading cannot make a voice."""
    records = SourceRecord.objects.filter(
        Exists(reader_entries(None).filter(pk=OuterRef("entry_id"))),
        edition__public=True,
        edition__source=JMCH,
        headword__in=words,
    )
    links = _book_links(records, True)
    if variant is not None:
        links = links.filter(pronunciation_variant_id=variant)
    voices = {}
    for (
        pk,
        word,
        py,
        ipa,
        stored,
        base,
        context,
        plan,
        version,
        note,
    ) in links.values_list(
        "pronunciation_variant_id",
        "evidence__sourcerecord__headword",
        "evidence__sourcerecord__raw__py",
        "evidence__sourcerecord__raw__ipa",
        "pronunciation_variant__ipa",
        "pronunciation_variant__base_romanization",
        "pronunciation_variant__ipa_context",
        "pronunciation_variant__plan_romanization",
        "pronunciation_variant__plan_version",
        "pronunciation_variant__plan_note",
    ):
        key = (pk, word)
        # A reviewed repair supersedes the derived plan only. The source
        # spelling (including an empty string) and IPA must remain intact.
        repaired = version == JMCH_REPAIR_VERSION
        report = audit_jmch(word, plan if repaired else py, ipa)
        if (
            not report["synthesizable"]
            or plan != report["plan_romanization"]
            or (version != VERSION and not repaired)
            or any(flag in note for flag in ("待核", "未核", "跨书异注"))
            or stored.strip() != ipa.strip()
            or not isinstance(py, str)
            or base.strip() != py.strip()
            or context != ("citation" if len(word) == 1 else "connected")
        ):
            voices[key] = None
            continue
        value = (normalize(stored), plan, report["city_ipa"])
        voices[key] = value if voices.get(key, value) == value else None
    return voices


class SourceConflict(ValueError):
    """The requested book reading cannot be tied to a compatible public source."""


def city_mapping(reference, expected, notation, text):
    if reference is None:
        return None
    if not isinstance(reference, dict):
        raise SourceConflict
    pk = reference.get("variant_id")
    word = reference.get("writing")
    spelling = reference.get("spelling")
    if (
        type(pk) is not int
        or not 0 < pk < 2**63
        or not expected
        or not isinstance(word, str)
        or not 1 <= len(word) <= 24
        or not isinstance(spelling, str)
        or not 0 < len(spelling) <= 256
        or (notation == "pinyin" and text != spelling)
    ):
        raise SourceConflict
    rows = jmch_voices([word], variant=pk)
    voice = rows.get((pk, word))
    if (
        voice
        and voice[:2] == (expected, spelling)
        and (notation == "ipa" or len(word) == 1)
    ):
        return voice[2]
    if (
        rows
        or not PronunciationVariant.objects.filter(
            Exists(reader_entries(None).filter(pk=OuterRef("entry_id"))),
            pk=pk,
            status="reviewed",
            dialect__code="城里",
            dialect__parent__code="莆田",
            dialect__parent__parent__code="莆仙",
            dialect__parent__parent__parent__code="闽",
            dialect__parent__parent__parent__parent__isnull=True,
            plan_romanization=spelling,
        )
        .exclude(usage_note=JMCH_NOTE)
        .exists()
    ):
        raise SourceConflict
    # Other sources retain the original exact-IPA request. Never apply JMCH rules to them.
    return None


def dictionary_options(text, *, city_variant=None, city_point=False):
    city = city_point or city_variant is not None
    if city:
        for (_, word), voice in jmch_voices([text], variant=city_variant).items():
            if voice and len(word) > 1:
                source, plan, target = voice
                # The parametric fallback reads the exact original contours.
                # Only inventory synthesis uses the city equivalent.
                yield dict(
                    text=word,
                    ipa=source if city_variant is not None else target,
                    source_ipa=source,
                    spelling=plan,
                    style="connected",
                    evidence_type="source_transcription",
                    spelling_basis="citation_plan",
                    tone="",
                    spelling_note="",
                    sources=[public_title(JMCH, SOURCES[JMCH])],
                )
    records = public_records(None).filter(edition__source=DICTIONARY, headword=text)
    links = _book_links(records, city).filter(
        pronunciation_variant__ipa_context__in=("connected", "original")
    )
    if city_variant is not None:
        links = links.filter(
            pronunciation_variant_id=city_variant,
            pronunciation_variant__ipa_context="connected",
        )
    for (
        ipa,
        source,
        original,
        plan,
        version,
        note,
        context,
    ) in links.values_list(
        "pronunciation_variant__ipa",
        "evidence__sourcerecord__edition__source",
        (
            "evidence__sourcerecord__raw__莆田IPA"
            if city
            else "evidence__sourcerecord__raw__仙游IPA"
        ),
        "pronunciation_variant__plan_romanization",
        "pronunciation_variant__plan_version",
        "pronunciation_variant__plan_note",
        "pronunciation_variant__ipa_context",
    ):
        if ipa and isinstance(original, str) and ipa.strip() == original.strip():
            spelling = connected_spelling(text, ipa, plan, version, note, context)
            yield dict(
                text=text,
                ipa=normalize(ipa.strip()),
                tone="",
                style="connected",
                evidence_type="source_transcription",
                source_ipa=original,
                spelling=spelling,
                spelling_basis="citation_plan" if spelling else "",
                spelling_note=(
                    "据同点资料整理的逐字本调拼写，试听采用整词连读记音。"
                    if spelling
                    else ""
                ),
                sources=[public_title(source, SOURCES[source])],
            )


def city_transcription(reference, expected_ipa):
    """Recheck the exact public variant before rendering, even after a successful preview check."""
    if not isinstance(reference, dict) or not expected_ipa:
        return None
    variant = reference.get("variant_id")
    word = reference.get("writing")
    plan = reference.get("spelling")
    if (
        type(variant) is not int
        or not 0 < variant < 2**63
        or not isinstance(word, str)
        or not 2 <= len(word) <= 24
        or not isinstance(plan, str)
        or not 0 < len(plan) <= 256
    ):
        return None
    for row in dictionary_options(word, city_variant=variant):
        if row["ipa"] != expected_ipa or row["spelling"] != plan:
            continue
        try:
            if len(parse(row["ipa"])) == len(word):
                return row
        except ValueError:
            continue
    return None
