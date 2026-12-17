from collections import defaultdict

from django.db.models import Exists, F, OuterRef, Q

from guantou.models import EntrySense, EntrySenseConcept, Recording, RecordingEntryLink

from localtools.presentations import topic_presentations

from .parsing import CIRCLED, parse_definition
from .queries import (
    public_expression_links,
    public_topic_memberships,
    public_topic_structure,
    visible_concept_at,
)


def recorded_concepts(scope, topic_ids):
    # Join only accepted whole-word clips. Like the concept atlas, never
    # attribute an ambiguous whole-entry recording to a specific meaning.
    from .atlas import available_public_audio

    members = public_topic_memberships().filter(topic_id__in=topic_ids)
    other_senses = EntrySense.objects.filter(
        entry_id=OuterRef("sense__entry_id")
    ).exclude(pk=OuterRef("sense_id"))
    rows = (
        public_expression_links(scope)
        .filter(
            Q(sense__entry__recording_links__sense_id=F("sense_id"))
            | (
                Q(sense__entry__recording_links__sense_id__isnull=True)
                & ~Exists(other_senses)
            ),
            relation_type=EntrySenseConcept.RelationType.EXACT,
            concept_id__in=members.values("concept_id"),
            sense__entry__recording_links__is_current=True,
            sense__entry__recording_links__status=RecordingEntryLink.Status.ACCEPTED,
            sense__entry__recording_links__role=RecordingEntryLink.Role.PRIMARY,
            sense__entry__recording_links__recording__in=available_public_audio(
                scope
            ).filter(
                recording_type__in=[
                    Recording.RecordingType.WORD,
                    Recording.RecordingType.PHRASE,
                ]
            ),
        )
        .order_by()
        .values_list("concept_id", "sense__gloss")
        .distinct()
    )
    covered = set()
    for concept_id, gloss in rows.iterator(chunk_size=1000):
        if concept_id in covered:
            continue
        # definition_sections only treats a run beginning with ① as numbered
        # senses. Plain glosses need no notes, references or example parsing.
        if (
            not gloss.lstrip().startswith(CIRCLED[0])
            or len(parse_definition(gloss).senses) <= 1
        ):
            covered.add(concept_id)
    return covered


def topic_data(item, counts, presentations, previews, children=()):
    return {
        "id": item.id,
        "slug": item.slug,
        "title": item.title,
        "description": item.description,
        "parent_id": item.parent_id,
        "concept_count": counts.get(item.id, 0),
        "sort_order": item.sort_order,
        "children": [
            topic_data(child, counts, presentations, previews) for child in children
        ],
        "presentation": presentations.get(item.pk),
        **previews.get(item.pk, {}),
    }


def public_topic_data(items, scope, *, shelf=False):
    items = list(items)
    if not items:
        return []
    root_ids = [item.pk for item in items if item.parent_id is None]
    children = defaultdict(list)
    group = {pk: pk for pk in root_ids}
    if root_ids:
        for child in public_topic_structure().filter(parent_id__in=root_ids):
            children[child.parent_id].append(child)
            group[child.pk] = child.parent_id
    ids = {item.pk for item in items} | set(group)
    memberships = public_topic_memberships().filter(
        visible_concept_at(scope, "concept_id"), topic_id__in=ids
    )
    columns = ["topic_id", "concept_id"]
    if shelf:
        columns.append("concept__label")
    members = defaultdict(set)
    labels = {}
    # Parents count the union of direct and child members. Resolve the whole
    # page in one pass, including previews for only the requested shelf.
    for row in memberships.values_list(*columns).iterator(chunk_size=2000):
        topic_id, concept_id = row[:2]
        members[topic_id].add(concept_id)
        if topic_id in group:
            members[group[topic_id]].add(concept_id)
        if shelf:
            labels[concept_id] = row[2]
    counts = {pk: len(members[pk]) for pk in ids}
    previews = {}
    if shelf and labels:
        covered = recorded_concepts(scope, ids)
        for pk, concepts in members.items():
            # Prefer audible examples, then stable concept order. A repeated
            # label or membership never consumes two preview slots.
            examples = []
            for key in sorted(concepts, key=lambda key: (key not in covered, key)):
                if labels[key] and labels[key] not in examples:
                    examples.append(labels[key])
                    if len(examples) == 3:
                        break
            previews[pk] = {
                "preview_labels": examples,
                "recorded_concept_count": len(covered.intersection(concepts)),
            }
    presentations = topic_presentations({pk for pk in ids if counts[pk]}, scope)
    return [
        topic_data(
            item,
            counts,
            presentations,
            previews,
            [child for child in children[item.pk] if counts[child.pk]],
        )
        for item in items
    ]
