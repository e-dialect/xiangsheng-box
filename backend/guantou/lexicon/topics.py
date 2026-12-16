from collections import Counter, defaultdict

from localtools.presentations import topic_presentations

from .queries import (
    public_topic_memberships,
    public_topic_structure,
    visible_concept_at,
)


def topic_data(item, counts, presentations, children=()):
    return {
        "id": item.id,
        "slug": item.slug,
        "title": item.title,
        "description": item.description,
        "parent_id": item.parent_id,
        "concept_count": counts.get(item.id, 0),
        "sort_order": item.sort_order,
        "children": [topic_data(child, counts, presentations) for child in children],
        "presentation": presentations.get(item.pk),
    }


def public_topic_data(items, scope):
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
    memberships = (
        public_topic_memberships()
        .filter(visible_concept_at(scope, "concept_id"), topic_id__in=ids)
        .values_list("topic_id", "concept_id")
    )
    counts = Counter()
    root_members = defaultdict(set)
    # Evaluate scoped membership once for every card. Parents count the union
    # of direct and child members; each child's count is independent.
    for topic_id, concept_id in memberships.iterator(chunk_size=2000):
        counts[topic_id] += 1
        if topic_id in group:
            root_members[group[topic_id]].add(concept_id)
    for pk, concepts in root_members.items():
        counts[pk] = len(concepts)
    presentations = topic_presentations({pk for pk in ids if counts[pk]}, scope)
    return [
        topic_data(
            item,
            counts,
            presentations,
            [child for child in children[item.pk] if counts[child.pk]],
        )
        for item in items
    ]
