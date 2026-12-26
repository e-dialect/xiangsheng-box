"""Keep reviewed per-character register annotations with their exact reading."""

import re

from django.core.exceptions import ValidationError
from django.db import transaction

from .register_sources import book_registers
from .models import EntryWriting, EvidenceLink, EvidenceRecord, PronunciationVariant
from .v2_permissions import is_lexical_curator, is_regional_curator

REGISTER_KEY = "reading_register_v1"
READING_FIELDS = (
    "entry_id",
    "dialect_id",
    "ipa",
    "ipa_context",
    "base_romanization",
    "surface_romanization",
    "plan_romanization",
    "plan_version",
    "reading_type",
)
REGISTER_TYPES = (
    PronunciationVariant.ReadingType.LITERARY,
    PronunciationVariant.ReadingType.COLLOQUIAL,
)
HAN_WORD = re.compile(
    r"[〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]{1,160}"
)


def _reading(variant):
    return {field: getattr(variant, field) for field in READING_FIELDS}


def _primary_writings(entries):
    return dict(
        EntryWriting.objects.filter(
            entry_id__in=entries,
            is_current=True,
            relation_type=EntryWriting.RelationType.PRIMARY,
            status__in=(EntryWriting.Status.DRAFT, EntryWriting.Status.REVIEWED),
        )
        .order_by()
        .values_list("entry_id", "writing__text")
    )


def _public_proofs(evidence_ids):
    from lexicon.models import SourceRecord
    from lexicon.queries import public_records

    return {
        record.evidence_id: record
        for record in public_records(None, with_credit=True).filter(
            evidence_id__in=evidence_ids, kind=SourceRecord.Kind.ENTRY
        )
    }


def _proof_links(variant_ids, evidence_ids):
    links = EvidenceLink.objects.filter(
        pronunciation_variant_id__in=variant_ids, evidence_id__in=evidence_ids
    )
    supported, disputed = set(), set()
    for variant_id, evidence_id, relation in links.values_list(
        "pronunciation_variant_id", "evidence_id", "relation_type"
    ):
        destination = (
            disputed if relation == EvidenceLink.RelationType.DISPUTES else supported
        )
        destination.add((variant_id, evidence_id))
    return supported - disputed


def _units(writing, units):
    if (
        not isinstance(writing, str)
        or not HAN_WORD.fullmatch(writing)
        or not isinstance(units, list)
        or len(units) != len(writing)
    ):
        return None
    normalized = []
    for char, item in zip(writing, units):
        if (
            not isinstance(item, dict)
            or item.keys() != {"character", "stratum"}
            or item["character"] != char
            or item["stratum"] not in (*REGISTER_TYPES, None)
        ):
            return None
        normalized.append({"character": char, "stratum": item["stratum"]})
    return normalized if any(unit["stratum"] for unit in normalized) else None


def _editor_annotations(variants, *, include_evidence_id=False):
    """Return public annotations keyed by variant ID in a bounded set of queries."""
    reviewed = {
        variant.pk: variant
        for variant in variants
        if variant.status == PronunciationVariant.Status.REVIEWED
    }
    if not reviewed:
        return {}
    links = (
        EvidenceLink.objects.filter(
            pronunciation_variant_id__in=reviewed,
            relation_type=EvidenceLink.RelationType.SUPPORTS,
            **{f"evidence__source_metadata__{REGISTER_KEY}__isnull": False},
        )
        .order_by("-pk")
        .values_list("pronunciation_variant_id", "evidence__source_metadata")
    )
    latest = {}
    for variant_id, source_metadata in links:
        revision = source_metadata.get(REGISTER_KEY)
        if isinstance(revision, dict) and revision.get("variant_id") == variant_id:
            latest.setdefault(variant_id, revision.get("annotation"))
    if not latest:
        return {}

    candidates = {}
    admin = {}
    for variant_id, annotation in latest.items():
        if not isinstance(annotation, dict):
            continue
        evidence_id = annotation.get("evidence_id")
        writing = annotation.get("writing")
        units = _units(writing, annotation.get("units"))
        if (
            evidence_id is None
            and annotation.get("approved") is True
            and units
            and annotation.get("reading") == _reading(reviewed[variant_id])
        ):
            admin[variant_id] = (writing, units)
        if (
            type(evidence_id) is int
            and 0 < evidence_id <= 2**63 - 1
            and units
            and annotation.get("reading") == _reading(reviewed[variant_id])
        ):
            candidates[variant_id] = (evidence_id, writing, units)
    if not candidates and not admin:
        return {}

    from lexicon.credits import public_record

    writings = _primary_writings(
        {reviewed[variant_id].entry_id for variant_id in (*candidates, *admin)}
    )
    evidence_ids = {candidate[0] for candidate in candidates.values()}
    proofs = _public_proofs(evidence_ids)
    supported = _proof_links(candidates, proofs)
    result = {
        pk: {"writing": word, "units": units, "citation": "管理员核定"}
        for pk, (word, units) in admin.items()
        if writings.get(reviewed[pk].entry_id) == word
    }
    for variant_id, (evidence_id, writing, units) in candidates.items():
        entry_id = reviewed[variant_id].entry_id
        proof = proofs.get(evidence_id)
        if (
            proof is None
            or (variant_id, evidence_id) not in supported
            or proof.entry_id != entry_id
            or writings.get(entry_id) != writing
        ):
            continue
        credit = public_record(proof)
        result[variant_id] = {
            "writing": writing,
            "units": units,
            "citation": " · ".join(
                part for part in (credit["title"], credit["locator"]) if part
            ),
        }
        if include_evidence_id:
            result[variant_id]["evidence_id"] = evidence_id
    return result


def reading_register_annotations(variants, *, include_evidence_id=False):
    rows = list(variants)
    public = [v for v in rows if v.status in ("draft", "reviewed")]
    if not public:
        return {}
    current = _editor_annotations(public, include_evidence_id=include_evidence_id)
    writings = _primary_writings({v.entry_id for v in public})
    current.update(book_registers(public, writings))
    return current


def reading_register_editor_state(variant):
    writing = _primary_writings([variant.entry_id]).get(variant.entry_id, "")
    choices = []
    if variant.status == PronunciationVariant.Status.REVIEWED and HAN_WORD.fullmatch(
        writing
    ):
        linked_ids = EvidenceLink.objects.filter(pronunciation_variant=variant).values(
            "evidence_id"
        )
        proofs = _public_proofs(linked_ids)
        supported = _proof_links([variant.pk], proofs)
        choices = [
            (
                proof.evidence_id,
                f"{proof.edition.title} · {proof.locator} · {proof.headword}",
            )
            for proof in proofs.values()
            if proof.entry_id == variant.entry_id
            and (variant.pk, proof.evidence_id) in supported
        ]
    return {
        "writing": writing,
        "reading": _reading(variant),
        "choices": choices,
        "editable": bool(variant.status == "reviewed" and HAN_WORD.fullmatch(writing)),
        "current": _editor_annotations([variant], include_evidence_id=True).get(
            variant.pk
        ),
        "book": book_registers([variant], {variant.entry_id: writing}).get(variant.pk),
    }


@transaction.atomic
def store_reading_register(
    variant, value, actor, *, expected_reading=None, reviewed_suggestion=None
):
    """Append a reviewed annotation or withdrawal, leaving its evidence intact."""
    variant = PronunciationVariant.objects.select_for_update().get(pk=variant.pk)
    if not (is_lexical_curator(actor) or is_regional_curator(actor, variant.dialect)):
        raise ValidationError("只有词汇整理员或对应地区整理员可以标注逐字文白读")
    reading = _reading(variant)
    if expected_reading is not None and expected_reading != reading:
        raise ValidationError("这条读音已更新，请刷新页面后重新核对")

    annotation = None
    if value is not None:
        if variant.status != PronunciationVariant.Status.REVIEWED:
            raise ValidationError("请先整理确认这条地区读音")
        if not isinstance(value, dict) or value.keys() != {
            "evidence_id",
            "writing",
            "units",
        }:
            raise ValidationError("请提供证据编号、当前主写法和逐字标注")
        evidence_id = value["evidence_id"]
        writing = value["writing"]
        units = _units(writing, value["units"])
        if (
            units is None
            or _primary_writings([variant.entry_id]).get(variant.entry_id) != writing
        ):
            raise ValidationError(
                "请按当前词语写法逐字标注，至少一字有确证的文读或白读"
            )
        if book_registers([variant], {variant.entry_id: writing}).get(variant.pk):
            raise ValidationError("这条读音已有明确书证，请先核对资料标注")
        if len(writing) == 1 and variant.reading_type in REGISTER_TYPES:
            raise ValidationError("此单字已有文白标注，请先核对原读音")
        if evidence_id is None:
            # Ordinary direct edits still require staff or published evidence.
            from lexicon.models import RegisterSuggestion

            authorized_review = (
                isinstance(reviewed_suggestion, RegisterSuggestion)
                and reviewed_suggestion.variant_id == variant.pk
                and reviewed_suggestion.status == "pending"
                and reviewed_suggestion.reading == reading
                and reviewed_suggestion.writing == writing
                and is_regional_curator(actor, variant.dialect)
            )
            if not actor.is_staff and not authorized_review:
                raise ValidationError("无书证标注仅限获授权的管理员核定")
        else:
            if type(evidence_id) is not int or not 0 < evidence_id <= 2**63 - 1:
                raise ValidationError("请提供有效证据编号")
            proof = _public_proofs([evidence_id]).get(evidence_id)
            if (
                proof is None
                or proof.entry_id != variant.entry_id
                or not _proof_links([variant.pk], [evidence_id])
            ):
                raise ValidationError("请选用当前读音已有的公开词语书证")
        annotation = {
            "approved": evidence_id is None,
            "evidence_id": evidence_id,
            "writing": writing,
            "units": units,
            "reading": reading,
        }
    revision = EvidenceRecord.objects.create(
        source_type=EvidenceRecord.SourceType.OTHER,
        source_metadata={
            REGISTER_KEY: {"variant_id": variant.pk, "annotation": annotation}
        },
    )
    EvidenceLink.objects.create(
        evidence=revision,
        pronunciation_variant=variant,
        relation_type=EvidenceLink.RelationType.SUPPORTS,
        note="逐字文白读整理" if annotation else "撤回逐字文白读标注",
        created_by=actor,
    )
