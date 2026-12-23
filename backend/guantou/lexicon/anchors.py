"""Address all word senses before deciding what belongs to the same concept."""

import hashlib
import json
import re
from collections import Counter, defaultdict

from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery

from guantou.models import Concept, EntrySense, EntrySenseConcept
from .models import ConceptProfile, ExpressionSource, SourceRecord, SourceSenseAnchor
from .parsing import parse_source_definition
from .queries import public_concepts, public_expression_links


def address(record, number, gloss):
    # A reimport or a new snapshot with the same citation and text keeps the key.
    # A different headword, wording or numbering must not inherit an approval.
    raw = json.dumps(
        [
            record.edition.source,
            record.source_key,
            record.headword,
            number,
            gloss,
            record.evidence.original_gloss,
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return "hhs-" + hashlib.sha256(raw.encode()).hexdigest()[:40]


def cue_for(gloss):
    """Short lookup hints for editors. No equivalence or publication implied."""
    cue = gloss.strip().removesuffix("。")
    if re.fullmatch(r"[\u3400-\u9fff𠀀-𯨟]{2,18}", cue) and not cue.startswith(
        ("义同", "同上", "参看", "参见", "另见", "又称", "也叫", "亦称", "又叫")
    ):
        return cue
    return ""


def aligns(record, number, gloss, source_count, current):
    if not current or not gloss:
        return False
    if current[1].strip() == gloss.strip():
        return True
    return (
        not record.owns_entry
        and source_count == 1
        and number == 1
        and current[1].strip() == record.evidence.original_gloss.strip()
    )


def with_match_state(rows):
    exact = ExpressionSource.objects.filter(
        record_id=OuterRef("record_id"),
        link__sense_id=OuterRef("sense_id"),
        link__relation_type=EntrySenseConcept.RelationType.EXACT,
    )
    return rows.annotate(
        has_match=Exists(exact),
        concept_code=Subquery(exact.order_by("id").values("link__concept__code")[:1]),
    )


@transaction.atomic
def prepare_anchors(editions):
    """Number immutable source meanings, leaving editor changes untouched."""
    records = SourceRecord.objects.filter(
        edition__in=editions, kind=SourceRecord.Kind.ENTRY
    )
    rows = SourceSenseAnchor.objects.filter(record__in=records)
    existing = {
        (record, number): code
        for record, number, code in rows.values_list("record_id", "number", "code")
    }
    sense_map = {
        (entry, n): (pk, gloss)
        for entry, n, pk, gloss in EntrySense.objects.filter(
            entry_id__in=records.order_by().values("entry_id")
        )
        .order_by()
        .values_list("entry_id", "sense_number", "pk", "gloss")
    }
    create = []
    added = 0
    for record in (
        records.select_related("edition", "evidence")
        .defer("raw", "notes")
        .iterator(chunk_size=500)
    ):
        senses = parse_source_definition(
            record.edition.source, record.evidence.original_gloss
        ).senses
        for item in senses:
            code = address(record, item.number, item.gloss)
            old = existing.pop((record.pk, item.number), None)
            if old:
                if old != code:
                    raise ValueError(
                        f"{record.locator} 的原义项已变化，请另建版次后复核"
                    )
                continue
            current = sense_map.get((record.entry_id, item.number))
            aligned = aligns(record, item.number, item.gloss, len(senses), current)
            create.append(
                SourceSenseAnchor(
                    record_id=record.pk,
                    number=item.number,
                    code=code,
                    gloss=item.gloss,
                    cue=cue_for(item.gloss),
                    sense_id=current[0] if aligned else None,
                )
            )
            if len(create) >= 500:
                SourceSenseAnchor.objects.bulk_create(create)
                added += len(create)
                create.clear()
    if existing:
        raise ValueError("存在旧编号无法对应的义项，请检查分义规则，不会重排现有编号")
    if create:
        SourceSenseAnchor.objects.bulk_create(create)
        added += len(create)
    return added


def anchor_report(editions, scope):
    """Report actual source-sense coverage, not a ratio of concepts to rows."""
    rows = SourceSenseAnchor.objects.filter(record__edition__in=editions)
    public = public_concepts(scope).order_by()
    exact = (
        public_expression_links(scope)
        .filter(relation_type="exact", concept__in=public)
        .order_by()
    )
    matches = set(
        ExpressionSource.objects.filter(
            link__in=exact,
            record__edition__in=editions,
            record__edition__public=True,
        ).values_list("record_id", "link__sense_id", "link__concept_id")
    )
    covered = {(record_id, sense_id) for record_id, sense_id, _ in matches}
    sources = defaultdict(Counter)
    counts = Counter()
    groups = defaultdict(set)
    for source, record_id, sense_id, status, cue, form in (
        rows.order_by()
        .values_list(
            "record__edition__source",
            "record_id",
            "sense_id",
            "sense__status",
            "cue",
            "record__headword",
        )
        .iterator()
    ):
        key = (
            "unaligned"
            if not sense_id
            else ("linked" if (record_id, sense_id) in covered else "awaiting_concept")
        )
        for total in (sources[source], counts):
            total["source_senses"] += 1
            total[key] += 1
            if key == "awaiting_concept" and status != EntrySense.Status.REVIEWED:
                total["awaiting_sense_review"] += 1
        if cue and sense_id and key == "awaiting_concept":
            groups[cue].add(form)
    return {
        "source_records": SourceRecord.objects.filter(
            edition__in=editions, kind="entry"
        ).count(),
        "reading_records": SourceRecord.objects.filter(
            edition__in=editions, kind="reading"
        ).count(),
        **{
            key: counts[key]
            for key in (
                "source_senses",
                "linked",
                "awaiting_concept",
                "awaiting_sense_review",
                "unaligned",
            )
        },
        "public_concepts": len({concept for _, _, concept in matches}),
        "multi_form_hints": sum(len(forms) > 1 for forms in groups.values()),
        "by_source": {k: dict(v) for k, v in sources.items()},
    }


@transaction.atomic
def attach_reviewed(codes, editions, scope, *, concept_code, label, reviewer=None):
    """One explicit editorial decision. Existing semantic identities win."""
    if (
        not isinstance(codes, list)
        or not 1 <= len(codes) <= 100
        or not all(
            isinstance(x, str) and re.fullmatch(r"hhs-[a-f0-9]{40}", x) for x in codes
        )
        or len(codes) != len(set(codes))
    ):
        raise ValueError("每组需要 1 至 100 个不同的来源义项编号")
    if not isinstance(concept_code, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9_-]{0,79}", concept_code
    ):
        raise ValueError("请使用稳定的概念代码")
    if not isinstance(label, str) or not label.strip() or len(label) > 160:
        raise ValueError("请核对概念名称")
    anchors = list(
        SourceSenseAnchor.objects.select_for_update()
        .filter(
            record__edition__in=editions,
            record__edition__scope=scope,
            record__edition__public=True,
            code__in=codes,
        )
        .select_related("record__entry", "record__edition", "record__evidence")
    )
    if len(anchors) != len(codes) or {a.code for a in anchors} != set(codes):
        raise ValueError("有不存在、未公开或跨版次的来源义项")
    ids = scope.descendant_ids()
    current = EntrySense.objects.select_for_update().in_bulk(
        [a.sense_id for a in anchors if a.sense_id]
    )
    for a in anchors:
        record, original = a.record, current.get(a.sense_id)
        if (
            not original
            or not record.entry.visibility
            or record.entry.usage_dialect_id not in ids
            or record.entry.status == record.entry.Status.REDIRECTED
            or original.entry_id != record.entry_id
            or original.sense_number != a.number
            or original.status != EntrySense.Status.REVIEWED
            or original.gloss.strip() != a.gloss.strip()
            or not a.gloss.strip()
            or address(record, a.number, a.gloss) != a.code
        ):
            raise ValueError(f"{a.code} 尚未整理、已变化或超出范围，不能自动关联")
    if (
        EntrySenseConcept.objects.filter(sense_id__in=current, relation_type="exact")
        .exclude(concept__code=concept_code)
        .exists()
    ):
        raise ValueError("已有其他精确概念，请核对后再调整")
    node, created = Concept.objects.get_or_create(
        code=concept_code, defaults={"label": label}
    )
    if created:
        ConceptProfile.objects.create(concept=node, scope=scope, public=True)
    elif (
        node.label != label
        or not ConceptProfile.objects.filter(
            concept=node, scope=scope, public=True
        ).exists()
    ):
        raise ValueError("概念代码已被其他名称、地区或非公开概念占用")
    links = 0
    for anchor in anchors:
        link, inserted = EntrySenseConcept.objects.get_or_create(
            concept=node,
            sense_id=anchor.sense_id,
            relation_type="exact",
            defaults={"note": f"编辑核对 · {anchor.code}", "created_by": reviewer},
        )
        proof, _ = ExpressionSource.objects.get_or_create(
            link=link, record=anchor.record
        )
        if anchor.reviewed_proof_id != proof.pk:
            anchor.reviewed_proof = proof
            anchor.save(update_fields=["reviewed_proof"])
        links += int(inserted)
    return {"code": node.code, "created": created, "new_links": links}


def export_reviewed(editions, scope):
    """Only carry forward explicit editorial approvals on unchanged sources."""
    proofs = SourceSenseAnchor.objects.filter(
        record__edition__in=editions,
        record__edition__scope=scope,
        reviewed_proof__isnull=False,
    ).select_related(
        "record__edition",
        "record__evidence",
        "sense",
        "reviewed_proof__link__concept__lexicon_profile",
    )
    eligible = set(
        public_expression_links(scope.descendant_ids())
        .filter(
            relation_type="exact",
            concept__lexicon_profile__public=True,
            concept__lexicon_profile__scope=scope,
            sense__status=EntrySense.Status.REVIEWED,
            lexicon_sources__record__edition__in=editions,
        )
        .values_list("id", flat=True)
    )
    grouped = defaultdict(list)
    for row in proofs.iterator(chunk_size=500):
        proof = row.reviewed_proof
        if (
            proof.link_id not in eligible
            or not row.record.edition.public
            or proof.record_id != row.record_id
            or proof.link.sense_id != row.sense_id
            or not row.sense
            or row.sense.entry_id != row.record.entry_id
            or row.sense.sense_number != row.number
            or row.sense.gloss.strip() != row.gloss.strip()
            or address(row.record, row.number, row.gloss) != row.code
        ):
            raise ValueError(f"{row.code} 已变动或不可公开，请复核后再导出")
        concept = proof.link.concept
        grouped[(concept.code, concept.label)].append(row.code)
    result = []
    for (code, label), codes in sorted(grouped.items()):
        codes.sort()
        for offset in range(0, len(codes), 100):
            result.append(
                {"code": code, "label": label, "anchors": codes[offset : offset + 100]}
            )
    return result
