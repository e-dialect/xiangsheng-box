from django.db.models import Case, Exists, F, OuterRef, Prefetch, Q, When, Window
from django.db.models.functions import RowNumber

from guantou.models import (
    Concept,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
)
from guantou.v2_views import visible_entries_for_user
from guantou.orthography import recording_prefetch

from .models import (
    ConceptAlias,
    ConceptRelation,
    ExpressionSource,
    SemanticNeighbor,
    SenseRelation,
    SourceRecord,
    Topic,
)
from .sources import LEGACY


def public_entries(scope):
    rows = visible_entries_for_user(None).exclude(status=Entry.Status.REDIRECTED)
    if scope is not None:
        rows = rows.filter(usage_dialect_id__in=scope)
    return rows.order_by()


def public_senses(scope):
    return EntrySense.objects.filter(
        Exists(public_entries(scope).filter(pk=OuterRef("entry_id"))),
        status=EntrySense.Status.REVIEWED,
    ).order_by()


def public_records(scope, *, with_credit=False):
    rows = SourceRecord.objects.filter(
        Exists(public_entries(scope).filter(pk=OuterRef("entry_id"))),
        edition__public=True,
    ).select_related("edition", "entry")
    if scope is not None:
        rows = rows.filter(edition__scope_id__in=scope)
    if not with_credit:
        return rows
    original = Q(book_credit__original__edition__public=True) & Q(
        Exists(
            public_entries(scope).filter(pk=OuterRef("book_credit__original__entry_id"))
        )
    )
    if scope is not None:
        original &= Q(book_credit__original__edition__scope_id__in=scope)
    return rows.annotate(
        credit_match=F("book_credit__match"),
        credit_edition=Case(
            When(original, then=F("book_credit__original__edition_id")),
        ),
    )


def public_expression_links(scope):
    proof = ExpressionSource.objects.filter(link_id=OuterRef("pk"))
    # The expression's entry has already passed public_entries. Check
    # correspondence here too, without a correlated full source scan.
    visible_proof = proof.filter(
        record__edition__public=True, record__entry_id=OuterRef("sense__entry_id")
    )
    reviewed = Q(sense__status=EntrySense.Status.REVIEWED) & (
        Q(~Exists(proof)) | Q(Exists(visible_proof))
    )
    # The snapshot importer deliberately preserves the original archived
    # entry as draft. An editorial anchor may expose an exact sense while
    # the public source, preserved text and current writing still agree.
    preserved_legacy_proof = visible_proof.filter(
        record__edition__source=LEGACY,
        record__kind=SourceRecord.Kind.ENTRY,
        record__owns_entry=False,
        record__entry_id=OuterRef("sense__entry_id"),
        record__evidence__original_gloss=OuterRef("sense__gloss"),
        record__entry__summary=F("record__evidence__original_gloss"),
        record__entry__entry_writings__is_current=True,
        record__entry__entry_writings__relation_type=EntryWriting.RelationType.PRIMARY,
        record__entry__entry_writings__status__in=[
            EntryWriting.Status.DRAFT,
            EntryWriting.Status.REVIEWED,
        ],
        record__entry__entry_writings__writing__text=F("record__headword"),
    )
    preserved_legacy = Q(
        sense__status=EntrySense.Status.DRAFT,
        sense__sense_number=1,
        relation_type=EntrySenseConcept.RelationType.EXACT,
    ) & Q(Exists(preserved_legacy_proof))
    return EntrySenseConcept.objects.filter(
        Exists(public_entries(scope).filter(pk=OuterRef("sense__entry_id")))
    ).filter(reviewed | preserved_legacy)


def public_concept_profiles():
    return Concept.objects.filter(
        Q(lexicon_profile__public=True) | Q(lexicon_profile__isnull=True)
    )


def public_concepts(scope, *, eligible_entries=None):
    scoped_expressions = public_expression_links(scope).filter(
        concept_id=OuterRef("pk")
    )
    if eligible_entries is not None:
        # One expression must satisfy both publication and search constraints.
        # Its existence already implies that a public expression exists.
        scoped_expressions = scoped_expressions.filter(
            Exists(eligible_entries.filter(pk=OuterRef("sense__entry_id")))
        )
    return (
        public_concept_profiles()
        .filter(Exists(scoped_expressions))
        .prefetch_related(
            Prefetch(
                "lexicon_aliases",
                queryset=ConceptAlias.objects.filter(public=True),
                to_attr="public_aliases",
            )
        )
    )


def visible_concept_at(scope, field):
    return Exists(public_concepts(scope).filter(pk=OuterRef(field)))


def public_topic_structure():
    return Topic.objects.filter(public=True).filter(
        Q(parent__isnull=True) | Q(parent__public=True, parent__parent__isnull=True)
    )


def public_topic_memberships():
    return Topic.concepts.through.objects.filter(topic__in=public_topic_structure())


def public_topics(scope, *, concept_id=None):
    direct = Topic.concepts.through.objects.filter(topic_id=OuterRef("pk"))
    children = public_topic_memberships().filter(topic__parent_id=OuterRef("pk"))
    if concept_id is None:
        # Probe each topic's indexed members until one visible concept is found.
        visible_member = visible_concept_at(scope, "concept_id")
        direct = direct.filter(visible_member)
        children = children.filter(visible_member)
    else:
        # The caller first retrieves this concept through public_concepts.
        direct = direct.filter(concept_id=concept_id)
        children = children.filter(concept_id=concept_id)
    return public_topic_structure().filter(Q(Exists(direct)) | Q(Exists(children)))


def topic_concepts(topic_id, scope):
    topics = public_topic_structure().filter(Q(pk=topic_id) | Q(parent_id=topic_id))
    members = Topic.concepts.through.objects.filter(topic__in=topics)
    return public_concepts(scope).filter(pk__in=members.values("concept_id"))


def leaf_topics_for_concepts(concept_ids):
    children = Topic.objects.filter(parent_id=OuterRef("pk"))
    return (
        public_topic_structure()
        .filter(concepts__in=concept_ids)
        .filter(~Exists(children))
        .order_by()
        .values("pk")
    )


def semantic_neighbors(scope, concept_ids, seen, limit):
    rank = [F("rank").asc(), F("score").desc(), F("pk").asc()]
    topic = public_topics(scope).filter(pk=OuterRef("topic_id"))
    return (
        SemanticNeighbor.objects.filter(source_id__in=concept_ids, public=True)
        .exclude(target_id__in=seen)
        .filter(visible_concept_at(scope, "target_id"))
        .filter(Q(topic__isnull=True) | Q(Exists(topic)))
        .annotate(
            preferred=Window(
                expression=RowNumber(), partition_by=F("target_id"), order_by=rank
            )
        )
        .filter(preferred=1)
        .select_related("target", "topic")
        .order_by(*rank)[:limit]
    )


def with_expression_details(rows, scope, prefix):
    writings = (
        EntryWriting.objects.filter(is_current=True)
        .exclude(status=EntryWriting.Status.REJECTED)
        .select_related("writing")
        .order_by("id")
    )
    pronunciations = (
        PronunciationVariant.objects.exclude(
            status=PronunciationVariant.Status.REJECTED
        )
        .select_related("dialect__parent__parent__parent")
        .order_by("dialect_id", "reading_type", "id")
    )
    if scope is not None:
        pronunciations = pronunciations.filter(dialect_id__in=scope)
    return rows.select_related(
        prefix, f"{prefix}__usage_dialect__parent__parent__parent"
    ).prefetch_related(
        recording_prefetch(f"{prefix}__"),
        Prefetch(
            f"{prefix}__entry_writings", queryset=writings, to_attr="lexicon_writings"
        ),
        Prefetch(
            f"{prefix}__pronunciation_variants",
            queryset=pronunciations,
            to_attr="lexicon_pronunciations",
        ),
        Prefetch(
            f"{prefix}__dictionary_records",
            queryset=public_records(scope, with_credit=True)
            .select_related("evidence")
            .filter(**({"edition__scope_id__in": scope} if scope is not None else {})),
            to_attr="lexicon_sources",
        ),
    )


def public_edges(model, scope):
    proof = public_records(scope).order_by()
    edge_proof = proof.filter(**{f"{model._meta.model_name}__pk": OuterRef("pk")})
    # Evidence is mandatory for an edge to be public, and only publicly
    # visible, station-scoped citations are serialized.
    rows = (
        model.objects.filter(
            Exists(edge_proof),
            status=model.Status.PUBLISHED,
        )
        .filter(Q(batch__isnull=True) | Q(batch__state="active") | Q(locked=True))
        .select_related("source", "target", "region__parent__parent__parent")
        .prefetch_related(
            Prefetch(
                "evidence",
                queryset=public_records(scope, with_credit=True).order_by("id"),
                to_attr="public_evidence",
            ),
        )
    )
    if scope is not None:
        rows = rows.filter(Q(region_id__in=scope) | Q(region__isnull=True))
    if model is SenseRelation:
        endpoints = public_senses(scope)
        rows = rows.filter(
            Exists(endpoints.filter(pk=OuterRef("source_id"))),
            Exists(endpoints.filter(pk=OuterRef("target_id"))),
        )
        rows = with_expression_details(rows, scope, "source__entry")
        return with_expression_details(rows, scope, "target__entry")
    return rows.filter(
        visible_concept_at(scope, "source_id"), visible_concept_at(scope, "target_id")
    )


def sense_concepts(entry_id, scope):
    return (
        public_expression_links(scope)
        .filter(
            Exists(public_concept_profiles().filter(pk=OuterRef("concept_id"))),
            sense__entry_id=entry_id,
        )
        .select_related("sense", "concept")
        .order_by("sense__sense_number", "concept__label", "pk")
    )
