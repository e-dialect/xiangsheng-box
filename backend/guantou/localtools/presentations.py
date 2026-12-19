from django.db.models import F

from guantou.models import Dialect
from lexicon.models import Topic
from lexicon.queries import public_topics

from .models import MaterialPack

KINSHIP_TOPIC = "hinghwa-kinship"
PXM_DIALECT = "闽.莆仙"


def bind_default_kinship_topic(pack):
    if pack.kind != MaterialPack.Kind.KINSHIP or pack.official_topic_id:
        return
    if pack.dialect.qualified_code == PXM_DIALECT:
        topic_id = (
            Topic.objects.filter(slug=KINSHIP_TOPIC)
            .values_list("pk", flat=True)
            .first()
        )
        if topic_id:
            MaterialPack.objects.filter(pk=pack.pk, official_topic__isnull=True).update(
                official_topic_id=topic_id
            )


def official_topic(revision, scope):
    pack = revision.pack
    if (
        pack.kind != MaterialPack.Kind.KINSHIP
        or not pack.official_topic_id
        or pack.active_revision_id != revision.pk
        or not revision.available
        or not revision.published_at
        or (scope is not None and pack.dialect_id not in scope)
    ):
        return None
    return (
        public_topics(scope)
        .filter(pk=pack.official_topic_id)
        .values("id", "title", "slug")
        .first()
    )


def topic_presentations(topic_ids, scope):
    packs = MaterialPack.objects.filter(
        official_topic_id__in=topic_ids,
        kind=MaterialPack.Kind.KINSHIP,
        active_revision__available=True,
        active_revision__published_at__isnull=False,
        active_revision__pack_id=F("pk"),
    )
    if scope is not None:
        packs = packs.filter(dialect_id__in=scope)
    links = list(packs.values_list("official_topic_id", "dialect_id"))
    if not links:
        return {}
    dialects = {
        pk: (parent, code)
        for pk, parent, code in Dialect.objects.values_list("pk", "parent_id", "code")
    }

    def qualified_code(dialect_id):
        parts = []
        visited = set()
        while dialect_id is not None and dialect_id not in visited:
            visited.add(dialect_id)
            dialect_id, code = dialects[dialect_id]
            parts.append(code)
        return tuple(reversed(parts))

    # If more than one published pack serves a public topic, use the
    # broadest eligible dialect and stable code ordering for the default.
    preferred = {}
    for topic_id, dialect_id in links:
        parts = qualified_code(dialect_id)
        if topic_id not in preferred or (len(parts), parts) < (
            len(preferred[topic_id]),
            preferred[topic_id],
        ):
            preferred[topic_id] = parts
    return {
        topic_id: {"kind": MaterialPack.Kind.KINSHIP, "dialect": ".".join(parts)}
        for topic_id, parts in preferred.items()
    }
