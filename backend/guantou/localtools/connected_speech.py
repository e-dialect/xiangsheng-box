"""Read public connected pronunciations without borrowing another point's column."""

from django.db.models import F

from guantou.models import EvidenceLink, PronunciationVariant
from guantou.reading_scheme import VERSION
from lexicon.queries import public_records
from lexicon.sources import DICTIONARY, JMCH, SOURCES, public_title
from .accent_examples import SPELLING
from .accent_formants import normalize, parse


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


def dictionary_options(text, *, city_variant=None):
    # Keep the public entry, edition, original point column, evidence link
    # and reviewed reading together. A neighbouring place or a private edition
    # must not supply a missing transcription.
    city = city_variant is not None
    locality, branch = ("城里", "莆田") if city else ("城关", "仙游")
    books = (DICTIONARY, JMCH) if city else (DICTIONARY,)
    records = public_records(None).filter(edition__source__in=books, headword=text)
    links = EvidenceLink.objects.filter(
        evidence__sourcerecord__in=records,
        pronunciation_variant__entry_id=F("evidence__sourcerecord__entry_id"),
        pronunciation_variant__status=PronunciationVariant.Status.REVIEWED,
        pronunciation_variant__ipa_context__in=("connected", "original"),
        pronunciation_variant__dialect__code=locality,
        pronunciation_variant__dialect__parent__code=branch,
        pronunciation_variant__dialect__parent__parent__code="莆仙",
        pronunciation_variant__dialect__parent__parent__parent__code="闽",
        pronunciation_variant__dialect__parent__parent__parent__parent__isnull=True,
    ).exclude(relation_type=EvidenceLink.RelationType.DISPUTES)
    if city:
        links = links.filter(
            pronunciation_variant_id=city_variant,
            pronunciation_variant__ipa_context="connected",
        )
    for (
        ipa,
        source,
        original,
        jmch_ipa,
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
        "evidence__sourcerecord__raw__ipa",
        "pronunciation_variant__plan_romanization",
        "pronunciation_variant__plan_version",
        "pronunciation_variant__plan_note",
        "pronunciation_variant__ipa_context",
    ):
        if source == JMCH:
            original = jmch_ipa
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
