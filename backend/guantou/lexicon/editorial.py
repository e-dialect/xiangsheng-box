"""Small, auditable editorial index keyed by source and numbered sense."""

from config.public_materials import read_material

from guantou.models import Concept, EntrySense, EntrySenseConcept

from .models import (
    ConceptAlias,
    ConceptProfile,
    ConceptRelation,
    ExpressionSource,
    SourceRecord,
    Topic,
)

_MATERIAL = read_material("editorial-index.json", {})
CONCEPTS = _MATERIAL.get("CONCEPTS", [])

TOPICS = _MATERIAL.get("TOPICS", [])

GRAPH = _MATERIAL.get("GRAPH", [])


def install_editorial_index(editions, scope, newly_public):
    source_rows = SourceRecord.objects.filter(
        edition__in=editions, kind=SourceRecord.Kind.ENTRY
    ).select_related("edition", "entry")
    nodes = {}
    records_by_node = {}
    public_nodes = set()
    for code, label, definition, aliases, anchors in CONCEPTS:
        links = []
        for source, written, number, cue in anchors:
            records = source_rows.filter(edition__source=source, headword=written)
            for record in records:
                sense = EntrySense.objects.filter(
                    entry=record.entry,
                    sense_number=number,
                    gloss__contains=cue,
                ).first()
                if sense is not None:
                    links.append((record, sense))
        if not links:
            continue
        concept, _ = Concept.objects.get_or_create(
            code=f"hinghwa-{code}",
            defaults={"label": label, "definition": definition},
        )
        nodes[code] = concept
        records_by_node[code] = [record for record, _ in links]
        publish = any(
            record.edition.public and record.entry.visibility for record, _ in links
        )
        should_promote = any(
            record.edition_id in newly_public and record.entry.visibility
            for record, _ in links
        )
        profile, _ = ConceptProfile.objects.get_or_create(
            concept=concept,
            defaults={"scope": scope, "public": publish},
        )
        if not profile.public and should_promote:
            profile.public = True
            profile.save(update_fields=["public"])
        if publish and profile.public:
            public_nodes.add(code)
        for alias in aliases:
            row, _ = ConceptAlias.objects.get_or_create(
                concept=concept,
                label=alias,
                defaults={"public": publish},
            )
            if not row.public and should_promote:
                row.public = True
                row.save(update_fields=["public"])
        for record, sense in links:
            if not record.edition.public or not record.entry.visibility:
                continue
            link, _ = EntrySenseConcept.objects.get_or_create(
                concept=concept,
                sense=sense,
                relation_type=EntrySenseConcept.RelationType.EXACT,
                defaults={"note": f"{record.edition.title} · {record.locator}"[:300]},
            )
            ExpressionSource.objects.get_or_create(link=link, record=record)
    for slug, title, description, related_codes in TOPICS:
        related = set(related_codes)
        if not related.intersection(nodes):
            continue
        topic, _ = Topic.objects.get_or_create(
            slug=f"hinghwa-{slug}",
            defaults={
                "title": title,
                "description": description,
                "public": bool(related.intersection(public_nodes)),
            },
        )
        topic.concepts.add(*(nodes[code] for code in related.intersection(nodes)))
        if newly_public and not topic.public and related.intersection(public_nodes):
            topic.public = True
            topic.save(update_fields=["public"])
    for source, target, kind, note in GRAPH:
        if source not in nodes or target not in nodes:
            continue
        can_publish = {source, target}.issubset(public_nodes)
        edge, created = ConceptRelation.objects.get_or_create(
            source=nodes[source],
            target=nodes[target],
            kind=kind,
            region=scope,
            defaults={
                "status": (
                    ConceptRelation.Status.PUBLISHED
                    if can_publish
                    else ConceptRelation.Status.PENDING
                ),
                "origin": ConceptRelation.Origin.EDITOR,
                "locked": True,
                "note": note,
            },
        )
        if created:
            edge.evidence.add(*records_by_node[source], *records_by_node[target])
        elif edge.origin == ConceptRelation.Origin.EDITOR and edge.batch_id is None:
            # Edges staged from this fixed index may be promoted with their
            # evidence. Withdrawn edges stay withdrawn.
            edge.evidence.add(*records_by_node[source], *records_by_node[target])
            if (
                newly_public
                and can_publish
                and edge.status == ConceptRelation.Status.PENDING
            ):
                edge.status = ConceptRelation.Status.PUBLISHED
                edge.save(update_fields=["status"])
    return len(nodes)
