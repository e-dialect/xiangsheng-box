"""Reuse verified credits. Each source remains independently withdrawable."""

from django.db.models import BigIntegerField, Exists, F, OuterRef
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Trim

from guantou.models import (
    Entry,
    EntrySense,
    EntryWriting,
    LegacyImportRecord,
    PronunciationVariant,
)
from .models import LegacyBookCredit
from .sources import JMCH, LEGACY


def compacted():
    ledger = LegacyImportRecord.objects.filter(
        source_system="hinghwa-dict-backend",
        source_table="word_word",
        target_model=Entry._meta.label,
        action="created",
        metadata__has_key="archived_writing_form_id",
    ).order_by()
    return LegacyBookCredit.objects.filter(
        match="exact",
        record__entry_id__in=ledger.values("target_id"),
        record__edition__source=LEGACY,
        record__owns_entry=False,
        original__edition__source=JMCH,
        original__owns_entry=True,
        record__edition__scope_id=F("original__edition__scope_id"),
    ).order_by()


def active(scope):
    # Old archive entries and the independent book must both still be public.
    # Do not collapse media submissions or promote either record's status.
    filters = {}
    checks = []
    for side, status in (("record", "draft"), ("original", "reviewed")):
        key = side + "__entry"
        if scope is not None:
            filters[key + "__usage_dialect_id__in"] = scope
            filters[side + "__edition__scope_id__in"] = scope
        for lookup, value in {
            "visibility": True,
            "senses__source_examples__isnull": True,
            "submission_media__isnull": True,
            "status": status,
            "senses__gloss": F("record__entry__summary"),
            "senses__status": status,
            "senses__examples": [],
            "senses__usage_note": "",
            "entry_writings__is_current": True,
            "entry_writings__status": status,
            "entry_writings__relation_type": "primary",
            "entry_writings__writing__text": F("record__headword"),
            "pronunciation_variants__status": status,
            "recording_links__isnull": True,
        }.items():
            filters[key + "__" + lookup] = value
        for field, source_field in (
            ("base_romanization", "standard_pinyin" if side == "record" else "py"),
            ("ipa", "standard_ipa" if side == "record" else "ipa"),
        ):
            filters[key + "__pronunciation_variants__" + field] = Trim(
                KeyTextTransform(source_field, side + "__raw")
            )
        for model in (EntrySense, EntryWriting, PronunciationVariant):
            # Offset one tests for a second row without a cross-product or count.
            others = model.objects.filter(entry_id=OuterRef(key + "_id")).order_by()[1:]
            checks.append(~Exists(others))
    for field in (
        "entry_writings__writing_id",
        "pronunciation_variants__plan_romanization",
        "pronunciation_variants__reading_type",
        "pronunciation_variants__plan_alternates",
        "pronunciation_variants__plan_note",
        "pronunciation_variants__plan_version",
        "pronunciation_variants__ipa_context",
    ):
        filters["record__entry__" + field] = F("original__entry__" + field)
    return compacted().filter(
        *checks,
        record__source_examples__isnull=True,
        record__entry__senses__bound_pronunciation__isnull=True,
        original__entry__senses__bound_pronunciation__isnull=True,
        original__source_examples__isnull=True,
        record__edition__public=True,
        original__edition__public=True,
        record__entry__identity_note="",
        original__entry__identity_note="",
        record__entry__pronunciation_variants__usage_note="",
        record__entry__pronunciation_variants__surface_romanization=F(
            "original__entry__pronunciation_variants__surface_romanization"
        ),
        # Keep both variant joins keyed by entry. A dialect-only index
        # otherwise scans every pronunciation of a common accent per pair.
        original__entry__usage_dialect_id=Cast(
            "original__entry__pronunciation_variants__dialect_id", BigIntegerField()
        ),
        record__entry__pronunciation_variants__dialect_id=Cast(
            "original__entry__pronunciation_variants__dialect_id", BigIntegerField()
        ),
        record__headword=F("original__headword"),
        record__entry__summary=F("original__entry__summary"),
        record__evidence__original_gloss=F("record__entry__summary"),
        original__evidence__original_gloss=F("record__entry__summary"),
        **filters
    )


def source_visible(rows):
    # Entries outside a compacted pair keep their original visibility policy.
    pairs = compacted()
    rows = rows.exclude(
        pk__in=pairs.filter(record__edition__public=False).values("record__entry_id")
    )
    return rows.exclude(
        pk__in=pairs.filter(original__edition__public=False).values(
            "original__entry_id"
        )
    )


def collapse_transcriptions(rows, scope, *, filtered=False):
    """Group matching list hits only. Saved entries keep their own IDs."""
    pairs = active(scope)
    if filtered:
        pairs = pairs.filter(original__entry_id__in=rows.order_by().values("pk"))
    return rows.exclude(pk__in=pairs.values("record__entry_id"))


def resolve_transcription(entry, scope):
    if entry.status != Entry.Status.DRAFT or not entry.metadata.get("legacy"):
        return None
    pair = (
        active(scope)
        .filter(record__entry=entry)
        .values_list(
            "original__entry_id",
            "record__entry__senses__pk",
            "original__entry__senses__pk",
            "record__entry__pronunciation_variants__pk",
            "original__entry__pronunciation_variants__pk",
        )
        .first()
    )
    if pair is None:
        return None
    target, sense, new_sense, reading, new_reading = pair
    return target, {
        "entry": entry.pk,
        "sense": [sense, new_sense],
        "reading": [reading, new_reading],
    }


def both_matches(ids, scope):
    # A source/region-specific search can legitimately match only the archive.
    # Collapse before pagination, keeping the rank of the first hit.
    if len(ids) < 2:
        return ids
    pairs = active(scope)
    if len(ids) < 300:
        pairs = pairs.filter(record__entry_id__in=ids)
    matches = set(ids)
    aliases = {
        a: b
        for a, b in pairs.values_list("record__entry_id", "original__entry_id")
        if b in matches
    }
    return list(dict.fromkeys(aliases.get(pk, pk) for pk in ids))
