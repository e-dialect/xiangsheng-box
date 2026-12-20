"""Build bounded, one-hop concepts for explicit dictionary cross-references."""

import re
from collections import defaultdict, Counter
from guantou.models import Concept, EntrySense, EntrySenseConcept
from .models import ConceptProfile, ExpressionSource, SenseRelation, SourceRecord
from .sources import DICTIONARY
from .anchors import address


def direct_index(editions, scope):
    """Require a unique destination, no circular or transitive inference.

    Persist the exact two proof records. Same-form, see-also, alternative,
    near and geographic-only mentions cannot create an equivalence class.
    Never rewrite a human label or overwrite an existing anchor.
    """
    editions = editions.filter(public=True, source=DICTIONARY)
    records = SourceRecord.objects.filter(edition__in=editions, entry__visibility=True)
    rows = (
        SenseRelation.objects.filter(
            origin="dictionary",
            status="published",
            kind="same_meaning",
            source__status=EntrySense.Status.REVIEWED,
            target__status=EntrySense.Status.REVIEWED,
            source__entry__in=records.values("entry_id"),
            target__entry__in=records.values("entry_id"),
        )
        .select_related("source", "target")
        .prefetch_related("evidence__edition", "evidence__evidence")
        .order_by("id")
    )
    hits = defaultdict(list)
    for edge in rows:
        hits[edge.source_id].append(edge)
    occupied = set(
        EntrySenseConcept.objects.filter(relation_type="exact").values_list(
            "sense_id", flat=True
        )
    )
    # Keep the older, edition-dependent IDs of already published targets.
    # Conflicting earlier assignments need review rather than a guessed alias.
    prior = defaultdict(set)
    for proof in ExpressionSource.objects.filter(
        record__edition__source=DICTIONARY,
        link__concept__code__startswith="hh-ref-",
        link__relation_type="exact",
        link__concept__lexicon_profile__scope=scope,
    ).select_related(
        "record__edition", "record__evidence", "link__sense", "link__concept"
    ):
        sense = proof.link.sense
        info = proof.link.concept.external_refs
        if (
            isinstance(info, dict)
            and info.get("target") == proof.record.source_key
            and info.get("sense") == sense.sense_number
            and sense.entry_id == proof.record.entry_id
        ):
            prior[address(proof.record, sense.sense_number, sense.gloss)].add(
                proof.link.concept.code
            )
    stats = Counter()
    for source_id, edges in hits.items():
        if len(edges) != 1 or edges[0].target_id in hits:
            stats["ambiguous_or_chained"] += 1
            continue
        edge = edges[0]
        cue = edge.target.gloss.strip().removesuffix("。")
        if not re.fullmatch(r"[\u3400-\u9fff𠀀-𯨟]{2,18}", cue) or cue.startswith(
            ("同", "义同", "参见", "亦称", "又称")
        ):
            stats["not_short_gloss"] += 1
            continue
        proof = {
            r.entry_id: r
            for r in edge.evidence.all()
            if r.edition.public and r.edition.source == DICTIONARY
        }
        start = proof.get(edge.source.entry_id)
        end = proof.get(edge.target.entry_id)
        if (
            not start
            or not end
            or start.edition_id != end.edition_id
            or not edge.source.gloss.strip().startswith("义同")
        ):
            stats["not_direct"] += 1
            continue
        target_key = address(end, edge.target.sense_number, edge.target.gloss)
        previous = prior[target_key]
        if len(previous) > 1:
            stats["conflicting_addresses"] += 1
            continue
        code = next(iter(previous), "hh-ref-" + target_key[4:])
        if source_id in occupied or edge.target_id in occupied:
            if not Concept.objects.filter(code=code).exists():
                stats["existing_anchor"] += 1
                continue
            if (
                EntrySenseConcept.objects.filter(
                    sense_id__in=[edge.target_id, source_id], relation_type="exact"
                )
                .exclude(concept__code=code)
                .exists()
            ):
                stats["other_concept"] += 1
                continue
        concept, created = Concept.objects.get_or_create(
            code=code,
            defaults={
                "label": cue,
                "external_refs": {
                    "source": DICTIONARY,
                    "target": end.source_key,
                    "sense": edge.target.sense_number,
                },
            },
        )
        ConceptProfile.objects.get_or_create(
            concept=concept, defaults={"scope": scope, "public": True}
        )
        stats["new_concepts"] += int(created)
        for sense, record in ((edge.source, start), (edge.target, end)):
            link, new = EntrySenseConcept.objects.get_or_create(
                concept=concept,
                sense=sense,
                relation_type="exact",
                defaults={
                    "note": f"辞书明示义同 · {start.locator} → {end.locator}"[:300]
                },
            )
            ExpressionSource.objects.get_or_create(link=link, record=record)
            stats["new_links"] += int(new)
        stats["direct_references"] += 1
    return dict(stats)
