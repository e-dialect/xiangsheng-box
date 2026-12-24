from collections import defaultdict
from types import SimpleNamespace

from files.illustrations import public_illustrations
from files.models import MediaReference
from localtools.presentations import topic_presentations

from .list_previews import exact_concept_audio, has_one_gloss, public_audio_previews
from .queries import (
    public_topic_memberships,
    public_topic_structure,
    visible_concept_at,
)


def recorded_concepts(scope, topic_ids):
    members = public_topic_memberships().filter(topic_id__in=topic_ids)
    rows = (
        exact_concept_audio(scope, members.values("concept_id"))
        .order_by()
        .values_list("concept_id", "sense__gloss")
        .distinct()
    )
    covered = set()
    for concept_id, gloss in rows.iterator(chunk_size=1000):
        if concept_id in covered:
            continue
        if has_one_gloss(gloss):
            covered.add(concept_id)
    return covered


def topic_data(item, counts, presentations, previews, children=(), illustrations=None):
    data = {
        "id": item.id,
        "slug": item.slug,
        "title": item.title,
        "description": item.description,
        "parent_id": item.parent_id,
        "concept_count": counts.get(item.id, 0),
        "sort_order": item.sort_order,
        "children": [
            topic_data(
                child,
                counts,
                presentations,
                previews,
                illustrations=illustrations,
            )
            for child in children
        ],
        "presentation": presentations.get(item.pk),
        **previews.get(item.pk, {}),
    }
    media = illustrations.get(item.pk) if illustrations else None
    if media:
        data["media"] = media
    return data


def public_topic_data(items, scope, *, shelf=False, audio_accent=None, request=None):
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
    examples_by_topic = {}
    if shelf and labels:
        covered = recorded_concepts(scope, ids)
        for pk, concepts in members.items():
            # Prefer audible examples, then stable concept order. A repeated
            # label or membership never consumes two preview slots.
            examples = []
            example_ids = []
            for key in sorted(concepts, key=lambda key: (key not in covered, key)):
                if labels[key] and labels[key] not in examples:
                    examples.append(labels[key])
                    example_ids.append(key)
                    if len(examples) == 3:
                        break
            examples_by_topic[pk] = example_ids
            previews[pk] = {
                "preview_labels": examples,
                "recorded_concept_count": len(covered.intersection(concepts)),
            }
    if audio_accent is not None and examples_by_topic:
        spoken = public_audio_previews(
            scope,
            (pk for ids in examples_by_topic.values() for pk in ids),
            accent=audio_accent,
        )
        for pk, concepts in examples_by_topic.items():
            previews[pk]["preview_variants"] = next(
                (spoken[key][:1] for key in concepts if spoken.get(key)), []
            )
    presentations = topic_presentations({pk for pk in ids if counts[pk]}, scope)
    illustrations = public_illustrations(
        MediaReference.Kind.TOPIC,
        ids,
        request=(
            request if request is not None else SimpleNamespace(station_scope_ids=scope)
        ),
    )
    return [
        topic_data(
            item,
            counts,
            presentations,
            previews,
            [child for child in children[item.pk] if counts[child.pk]],
            illustrations=illustrations,
        )
        for item in items
    ]
