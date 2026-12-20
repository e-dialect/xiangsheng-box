"""Per-recording labels are independent of a headword's standard reading."""

from django.db.models import Exists, OuterRef, Prefetch

from .legacy_import import SOURCE_SYSTEM
from .models import Entry, EvidenceLink, EvidenceRecord, LegacyImportRecord, Recording

CLIP_TABLE = "word_pronunciation"
WORD_TABLE = "word_word"


def ledger(table, model):
    return LegacyImportRecord.objects.filter(
        source_system=SOURCE_SYSTEM, source_table=table, target_model=model._meta.label
    ).order_by()


def recording_proofs(scope):
    """Load only the original claim attached to both the clip and its primary link."""
    from lexicon.reader import reader_entries

    submitted = EvidenceLink.RelationType.SUBMITTED
    direct = EvidenceLink.objects.filter(
        evidence_id=OuterRef("evidence_id"),
        recording_id=OuterRef("recording_entry_link__recording_id"),
        relation_type=submitted,
    )
    imported = ledger(CLIP_TABLE, Recording).filter(
        target_id=OuterRef("recording_entry_link__recording_id"),
        metadata__evidence_record_id=OuterRef("evidence_id"),
        metadata__recording_entry_link_id=OuterRef("recording_entry_link_id"),
        metadata__entry_id=OuterRef("recording_entry_link__entry_id"),
    )
    proofs = (
        EvidenceLink.objects.filter(
            Exists(direct),
            Exists(imported),
            relation_type=submitted,
            recording_entry_link__entry__in=reader_entries(scope),
            evidence__source_type=EvidenceRecord.SourceType.LEGACY,
            evidence__source_metadata__system=SOURCE_SYSTEM,
            evidence__source_metadata__table=CLIP_TABLE,
            evidence__source_metadata__visibility=True,
        )
        .select_related("evidence")
        .only(
            "recording_entry_link_id", "evidence__citation", "evidence__source_metadata"
        )
        .order_by()
    )
    return Prefetch("evidence_links", queryset=proofs, to_attr="recording_proofs")


def original_labels(clip, link, proof):
    """Require numeric source identity, never a matching title, accent or spelling."""
    meta = proof.source_metadata
    clip_key = (clip.metadata or {}).get("legacy") or {}
    word_key = (link.entry.metadata or {}).get("legacy") or {}
    if not all(isinstance(item, dict) for item in (meta, clip_key, word_key)):
        return None
    source, word = meta.get("id"), meta.get("word_id")
    if not (
        type(source) is int
        and source > 0
        and type(word) is int
        and word > 0
        and proof.citation == f"{SOURCE_SYSTEM}:{CLIP_TABLE}:{source}"
        and clip_key.get("system")
        == word_key.get("system")
        == meta.get("system")
        == SOURCE_SYSTEM
        and clip_key.get("table") == meta.get("table") == CLIP_TABLE
        and word_key.get("table") == WORD_TABLE
        and clip_key.get("id") == source
        and clip_key.get("word_id") == word_key.get("id") == word
        and clip.media_id is None
        and clip.recording_type == Recording.RecordingType.WORD
        and isinstance(meta.get("pinyin"), str)
        and isinstance(meta.get("ipa"), str)
    ):
        return None
    return meta["pinyin"].strip(), meta["ipa"].strip()


def recording_pronunciation(clip, link):
    claims = getattr(link, "recording_proofs", ())
    if len(claims) != 1:
        return None
    proof = claims[0].evidence
    labels = original_labels(clip, link, proof)
    if (
        not labels
        or not any(labels)
        or proof.source_metadata.get("visibility") is not True
    ):
        return None
    pinyin, ipa = labels
    return {
        "source": "legacy_recording",
        "pinyin": pinyin,
        "base_romanization": pinyin,
        "ipa": ipa,
        "ipa_context": "connected" if ipa else "original",
    }
