"""Numbered sense proposals. Only the input adapter knows the import format."""

from collections import defaultdict

from django.db.models import Exists, F, OuterRef, Q
from django.utils.crypto import salted_hmac
from rest_framework import serializers
from utils.exceptions.types.conflict import ConflictException

from lexicon.credits import public_note, public_record
from lexicon.models import (
    DictionaryEdition,
    SourceRecord,
    SourceExample,
    SourceSenseAnchor,
    SenseRelation,
)
from lexicon.parsing import CIRCLED, parse_definition
from lexicon.sources import LEGACY
from .models import (
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    LegacyReviewCandidate as Candidate,
    PronunciationVariant,
    RecordingEntryLink,
)


def accessible_candidates(scope):
    """One boundary for list, detail, workbench, history and decisions."""
    from lexicon.queries import public_entries

    entries = public_entries(scope)
    # Don't turn a withdrawn source into a suggestion or a public sense.
    unavailable = SourceRecord.objects.filter(entry_id=OuterRef("pk"))
    allowed = Q(edition__public=True)
    if scope is not None:
        allowed &= Q(edition__scope_id__in=scope)
    entries = entries.filter(~Exists(unavailable.exclude(allowed)))
    mixed = Candidate.entries.through.objects.filter(
        legacyreviewcandidate_id=OuterRef("pk")
    ).filter(~Exists(entries.filter(pk=OuterRef("entry_id"))))
    primary = Q(Exists(entries.filter(pk=OuterRef("primary_entry_id"))))
    if scope is None:
        primary |= Q(primary_entry__isnull=True)
    return Candidate.objects.filter(primary, ~Exists(mixed))


def _proposal(candidate, writing, original):
    from .legacy_import import split_numbered_senses

    if candidate.candidate_type != "sense_segmentation":
        return []
    data = candidate.payload
    if not isinstance(data, dict) or not writing or not original.strip():
        return []
    if data.get("writing") != writing or data.get("original_definition") != original:
        return []
    parts = split_numbered_senses(original)
    if (
        not parts
        or parts != data.get("segments")
        or not original.strip().startswith("①")
    ):
        return []
    parsed = parse_definition(original, source=LEGACY)
    if (
        len(parts) != len(parsed.senses)
        or not 2 <= len(parts) <= 20
        or parsed.issues
        or parsed.notes
        or parsed.references
        or any(s.usage_note for s in parsed.senses)
        or any(p["marker"] != CIRCLED[i] for i, p in enumerate(parts))
    ):
        return []
    texts = [s.gloss for s in parsed.senses]
    if len(set(texts)) != len(texts) or any(not t or len(t) > 2000 for t in texts):
        return []
    return parsed.senses


def _senses(ids):
    # A reference to the unsplit meaning cannot silently become a reference
    # to the first part. Leave these to an editor who can assign each link.
    return EntrySense.objects.filter(entry_id__in=ids).annotate(
        pinned=(
            Exists(EntrySenseConcept.objects.filter(sense_id=OuterRef("pk")))
            | Exists(RecordingEntryLink.objects.filter(sense_id=OuterRef("pk")))
            | Exists(
                SenseRelation.objects.filter(
                    Q(source_id=OuterRef("pk")) | Q(target_id=OuterRef("pk"))
                )
            )
            | Exists(SourceSenseAnchor.objects.filter(sense_id=OuterRef("pk")))
            | Exists(SourceExample.objects.filter(sense_id=OuterRef("pk")))
            | Exists(
                EvidenceLink.objects.filter(sense_id=OuterRef("pk")).exclude(
                    relation_type="submitted",
                    evidence__original_gloss=OuterRef("gloss"),
                )
            )
        )
    )


def _reading(v):
    text = v.plan_romanization or v.surface_romanization or v.base_romanization
    if v.ipa:
        text += f" /{v.ipa}/"
    return (
        f"{v.dialect.name} · {text.strip()}（{v.get_status_display()}）" if text else ""
    )


def cards(rows, scope):
    """Batch-load materials only for the authorized page, never raw source data."""
    from lexicon.queries import public_records

    if not rows:
        return {}
    ids = {c.primary_entry_id for c in rows if c.primary_entry_id}
    writings, readings, senses, records = (defaultdict(list) for _ in range(4))
    for link in (
        EntryWriting.objects.filter(
            entry_id__in=ids, relation_type="primary", is_current=True
        )
        .exclude(status="rejected")
        .select_related("writing")
        .order_by("pk")
    ):
        writings[link.entry_id].append(link)
    variants = PronunciationVariant.objects.filter(entry_id__in=ids).exclude(
        status="rejected"
    )
    if scope is not None:
        variants = variants.filter(dialect_id__in=scope)
    for v in variants.select_related("dialect").order_by("pk"):
        readings[v.entry_id].append(v)
    for sense in _senses(ids):
        senses[sense.entry_id].append(sense)
    for record in (
        public_records(scope, with_credit=True)
        .filter(entry_id__in=ids)
        .select_related(None)
        .select_related("evidence", "edition")
        .only(
            "entry_id",
            "kind",
            "headword",
            "edition",
            "locator",
            "evidence__original_gloss",
        )
        .order_by("pk")
    ):
        records[record.entry_id].append(record)
    multi = set(
        Candidate.entries.through.objects.filter(
            legacyreviewcandidate_id__in=[c.pk for c in rows]
        )
        .exclude(entry_id=F("legacyreviewcandidate__primary_entry_id"))
        .values_list("legacyreviewcandidate_id", flat=True)
    )
    output = {}
    for candidate in rows:
        entry = candidate.primary_entry
        pk = candidate.primary_entry_id
        links = writings[pk]
        writing = links[0].writing.text if len(links) == 1 else ""
        original = entry.summary if entry else ""
        old = senses[pk][0] if len(senses[pk]) == 1 else None
        parts = _proposal(candidate, writing, original)
        proposed = [s.gloss for s in parts]
        titles = [
            " · ".join(
                filter(
                    None,
                    (credit["title"], credit.get("credit_note"), credit.get("locator")),
                )
            )
            for credit in map(public_record, records[pk])
        ]
        why = ""
        if candidate.candidate_type != "sense_segmentation":
            why = "这类建议需要补充具体改法与关联处理方案。"
        elif not parts:
            why = "建议与当前写法、原释义或连续的义项编号不一致，请补全后再审。"
        elif (
            not old
            or old.sense_number != 1
            or old.gloss != original
            or old.status == "disputed"
        ):
            why = "原义项已变化或存在争议，请重新核对分义范围。"
        elif (
            old.pinned
            or old.examples
            or old.usage_note
            or old.bound_pronunciation_id
            or candidate.pk in multi
        ):
            why = "已有独立关联或用法说明，需要先确认各自对应的义项。"
        elif len(records[pk]) > 1 or any(
            r.headword != writing
            or r.evidence.original_gloss != original
            or r.kind != "entry"
            for r in records[pk]
        ):
            why = "来源与原词条未一一对应，请先核对书证。"
        elif any(public_note(t) != t for t in [original, *proposed]):
            why = "原文含受限署名，请先核对公开表述。"
        digest = (
            candidate.pk,
            candidate.updated_at,
            candidate.fingerprint,
            candidate.source_system,
            candidate.source_ids,
            candidate.payload,
            pk,
            entry and entry.updated_at,
            entry and entry.usage_dialect_id,
            [(l.pk, l.writing_id, l.writing.text, l.status) for l in links],
            [(s.pk, s.updated_at, s.gloss, s.status) for s in senses[pk]],
            [(v.pk, v.updated_at, v.dialect_id, _reading(v)) for v in readings[pk]],
            [(r.pk, r.edition_id, r.evidence_id) for r in records[pk]],
            titles,
        )
        output[candidate.pk] = {
            "entry_id": pk,
            "writing": writing,
            "original_gloss": public_note(original),
            "readings": list(filter(None, map(_reading, readings[pk]))),
            "sources": titles or (["词条原释义"] if original else []),
            "examples": [
                f"义项 {s.number} · {public_note(text)}"
                for s in parts
                for text in s.examples
            ],
            "proposed_senses": [public_note(t) for t in proposed],
            "reason": "原释义用连续编号区分不同用法，可逐项整理。" if parts else "",
            "impact": (
                f"将 1 个义项拆为 {len(parts)} 个，保留原大意、原词条、收藏和录音。修订后的文字不作为原书引文。"
                if not why
                else ""
            ),
            "reviewable": not why,
            "incomplete_reason": why,
            "version": (
                salted_hmac(
                    "sense.proposal.v1", repr(digest), algorithm="sha256"
                ).hexdigest()
                if not why
                else ""
            ),
        }
    return output


def _align(record, by_number):
    """Only attach exact, still unassigned source slots. Never infer a concept."""
    from lexicon.anchors import address
    from lexicon.example_index import source_digest

    aligned = {}
    for anchor in record.sense_anchors.select_for_update().filter(
        sense__isnull=True, reviewed_proof__isnull=True
    ):
        sense = by_number.get(anchor.number)
        if (
            sense
            and anchor.gloss == sense.gloss
            and anchor.code == address(record, anchor.number, sense.gloss)
        ):
            anchor.sense = sense
            anchor.save(update_fields=["sense"])
            aligned[anchor.number] = sense
    for item in record.source_examples.select_for_update().filter(
        sense__isnull=True,
        input_digest=source_digest(record),
        source_sense_number__in=aligned,
    ):
        if (
            item.review_flags == ["unaligned"]
            and item.fragment
            and item.fragment in record.evidence.original_gloss
            and item.fragment.strip("。 ") in aligned[item.source_sense_number].examples
        ):
            item.sense = aligned[item.source_sense_number]
            item.review_flags = []
            item.save(update_fields=["sense", "review_flags"])


def decide(candidate, actor, changes, scope):
    """Inside the existing audited action transaction. Lock before re-projection."""
    if candidate.status != "pending" or candidate.primary_entry_id is None:
        raise ConflictException("此建议已处理，请刷新。")
    entry = Entry.objects.select_for_update().get(pk=candidate.primary_entry_id)
    candidate.primary_entry = entry
    list(EntrySense.objects.select_for_update().filter(entry=entry))
    records = list(
        SourceRecord.objects.select_for_update()
        .filter(entry=entry)
        .defer("raw", "notes")
    )
    list(
        DictionaryEdition.objects.select_for_update().filter(
            pk__in=[r.edition_id for r in records]
        )
    )
    for queryset in (EntryWriting.objects, PronunciationVariant.objects):
        list(
            queryset.select_for_update()
            .filter(entry=entry)
            .values_list("pk", flat=True)
        )
    if not accessible_candidates(scope).filter(pk=candidate.pk).exists():
        raise ConflictException("词条或来源已变化，请刷新。")
    card = cards([candidate], scope)[candidate.pk]
    if not card["reviewable"] or changes.get("suggestion_version") != card["version"]:
        raise ConflictException("建议或原始材料已变化，请刷新后重新核对。")
    before = {
        "id": candidate.pk,
        "status": "pending",
        "entry_id": entry.pk,
        "version": card["version"],
        "proposed_senses": card["proposed_senses"],
        "source_record_ids": [r.pk for r in records],
        "senses": list(entry.senses.values("id", "gloss", "status")),
    }
    if changes["status"] == "accepted":
        values = changes.get("proposed_senses", card["proposed_senses"])
        if (
            not isinstance(values, list)
            or len(values) != len(card["proposed_senses"])
            or not all(
                isinstance(t, str) and 0 < len(t.strip()) <= 2000 and "\x00" not in t
                for t in values
            )
            or len(set(t.strip() for t in values)) != len(values)
        ):
            raise serializers.ValidationError(
                {"proposed_senses": "请逐项填写不同的释义并保留编号。"}
            )
        old = entry.senses.get()
        parsed = parse_definition(entry.summary, source=LEGACY)
        by_number = {}
        for part, value in zip(parsed.senses, values):
            sense = (
                old
                if part.number == 1
                else EntrySense(entry=entry, sense_number=part.number, created_by=actor)
            )
            sense.gloss = value.strip()
            sense.examples = part.examples
            sense.status = EntrySense.Status.REVIEWED
            sense.save()
            by_number[part.number] = sense
        for record in records:
            _align(record, by_number)
        entry.save(update_fields=["updated_at"])
    candidate.status = changes["status"]
    candidate.save(update_fields=["status", "updated_at"])
    after = {
        **before,
        "status": candidate.status,
        "senses": list(entry.senses.values("id", "gloss", "status", "examples")),
    }
    return before, after, (card["writing"] + " · 建议分义")[:240]
