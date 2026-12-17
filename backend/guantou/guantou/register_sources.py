"""Look up a book's explicit single-character register without widening station scope."""

from collections import defaultdict
import re
from unicodedata import normalize

from django.db.models import F
from siteconfig.stations import scoped

from .models import Dialect, EvidenceLink, PronunciationVariant


def _identity(variant):
    raw = variant.plan_romanization or variant.base_romanization
    plan = normalize("NFC", raw.strip().lower())
    if (
        not re.fullmatch("[a-z]+ⁿ?[1-7]", plan)
        or any(s in variant.plan_note for s in ("推导", "待核", "未核", "跨书异注"))
        or variant.ipa_context == "connected"
    ):
        return None
    return plan


def _lineages(points):
    # Scope can start below the root. Never read the missing parent implicitly.
    parents = dict(scoped(Dialect.objects.all(), "id").values_list("pk", "parent_id"))
    result = {}
    for point in points:
        route = set()
        cur = point
        while cur in parents and cur not in route:
            route.add(cur)
            cur = parents[cur]
        result[point] = route
    return result


def book_registers(variants, writings):
    """A single supported book suffices, an uncertain or contradictory one does not.

    Match the *complete* citation (nasality and tone included), exact character
    and ancestry. No use of search aliases, place defaults or predicted IPA.
    """
    from lexicon.credits import public_record
    from lexicon.queries import public_records

    requests = defaultdict(list)
    for variant in variants:
        word = writings.get(variant.entry_id, "")
        if len(word) == 1 and (key := _identity(variant)):
            requests[(word, key)].append(variant)
    if not requests:
        return {}

    proof_rows = (
        public_records(None, with_credit=True)
        .filter(
            headword__in={key[0] for key in requests},
            entry__status="reviewed",
            entry__entry_writings__relation_type="primary",
            entry__entry_writings__writing__text=F("headword"),
            entry__entry_writings__is_current=True,
            entry__entry_writings__status__in=("reviewed", "draft"),
        )
        .exclude(literary_revision__questionable=True)
    )
    proofs = {record.evidence_id: record for record in proof_rows}
    if not proofs:
        return {}
    links = scoped(
        EvidenceLink.objects.filter(
            evidence_id__in=proofs,
            pronunciation_variant__entry_id=F("evidence__sourcerecord__entry_id"),
            pronunciation_variant__status=PronunciationVariant.Status.REVIEWED,
            pronunciation_variant__reading_type__in=("literary", "colloquial"),
        ),
        "pronunciation_variant__dialect_id",
    ).select_related("pronunciation_variant")
    disputed = {
        (link.evidence_id, link.pronunciation_variant_id)
        for link in links
        if link.relation_type == "disputes"
    }
    registered = defaultdict(dict)
    ancestors = _lineages({v.dialect_id for rows in requests.values() for v in rows})
    for link in links:
        source = link.pronunciation_variant
        record = proofs[link.evidence_id]
        if (link.evidence_id, source.pk) in disputed:
            continue
        for target in requests.get((record.headword, _identity(source)), ()):
            if source.dialect_id not in ancestors[target.dialect_id]:
                continue
            if (
                source.ipa
                and target.ipa
                and normalize("NFC", source.ipa.strip())
                != normalize("NFC", target.ipa.strip())
            ):
                continue
            if (
                target.reading_type in ("literary", "colloquial")
                and target.reading_type != source.reading_type
            ):
                continue
            registered[target.pk].setdefault(source.reading_type, record)

    result = {}
    for pk, matches in registered.items():
        if len(matches) != 1:
            continue
        ((stratum, record),) = matches.items()
        credit = public_record(record)
        result[pk] = {
            "writing": record.headword,
            "units": [{"character": record.headword, "stratum": stratum}],
            "citation": " · ".join(
                x for x in (credit["title"], credit["locator"]) if x
            ),
        }
    return result
