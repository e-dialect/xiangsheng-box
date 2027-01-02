import re

from django.core.paginator import EmptyPage, Paginator
from django.db.models import (
    Case,
    Exists,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
    Prefetch,
)
from django.db.models.functions import Length
from guantou.dialect_codes import resolve_dialect
from guantou.reading_scope import reading_subtree
from guantou.legacy_recordings import recording_pronunciation, recording_proofs
from guantou.models import (
    Dialect,
    Concept,
    RecordingEntryLink,
    Recording,
    EntryWriting,
    EntrySense,
    PronunciationVariant,
)
from guantou.orthography import ranked_writings
from guantou.pronunciation_register import reading_register_annotations
from guantou.reading_scheme import display_plan_note, has_shared_contour
from .parsing import parse_definition
from .credits import ANONYMOUS, book_source, is_hidden, public_note, public_record
from .sources import (
    DICTIONARY,
    LEGACY,
    LITERARY,
    SOURCES,
    UNKNOWN,
    public_concept_note,
    public_title,
)
from guantou.shared_serializers import DialectRefSerializer
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from utils.exceptions.types.not_found import NotFoundException

from files.illustrations import public_illustrations
from files.models import MediaIllustration, MediaReference
from .models import ConceptAlias, ConceptRelation, DictionaryEdition, SenseRelation
from .presentation import public_evidenced_gloss, public_regional_note
from .queries import (
    leaf_topics_for_concepts,
    public_concepts,
    public_edges,
    public_entries,
    public_expression_links,
    public_records,
    public_topic_memberships,
    public_topics,
    semantic_neighbors,
    sense_concepts,
    topic_concepts,
    with_expression_details,
)
from .topics import public_topic_data

REVERSE_LABELS = {
    ConceptRelation.Kind.TOOL: "用于制作",
    ConceptRelation.Kind.MOTIF: "见于",
    ConceptRelation.Kind.INGREDIENT: "用作原料",
    ConceptRelation.Kind.CUSTOM: "相关事物",
    ConceptRelation.Kind.NARROWER: "上位概念",
    ConceptRelation.Kind.NEAR_SYNONYM: "近义概念",
    ConceptRelation.Kind.RELATED: "相关概念",
}


def station_scope(request):
    return getattr(request, "station_scope_ids", None)


def requested_dialect(request):
    """A selection can only narrow the station, including on malformed input."""
    scope = station_scope(request)
    code = request.GET.get("dialect", "").strip()
    root_id = getattr(request, "station_root_id", None)
    if not code or code == "all":
        root = (
            Dialect.objects.select_related("parent__parent__parent")
            .filter(pk=root_id)
            .first()
            if root_id
            else None
        )
        return root, scope
    node = resolve_dialect(code) if len(code) <= 512 else None
    if not node or (scope is not None and node.pk not in scope):
        return None, frozenset()
    if node.pk == root_id:
        return node, scope
    return node, set(reading_subtree(node, scope))


def public_object(queryset, **conditions):
    item = queryset.filter(**conditions).first()
    if item is None:
        raise NotFoundException()
    return item


def page_response(request, queryset, serializer=None, extra=None, serialize_page=None):
    try:
        first = int(request.GET.get("page", "1"))
        size = int(request.GET.get("page_size", "20"))
        if first < 1 or not 1 <= size <= 100:
            raise ValueError
    except ValueError:
        return JsonResponse({"detail": "页码或每页数量无效"}, status=400)
    paginator = Paginator(queryset, size)
    try:
        page = paginator.page(first)
    except EmptyPage:
        return JsonResponse({"detail": "这一页没有结果"}, status=404)
    next_page = None
    if page.has_next():
        query = request.GET.copy()
        query["page"] = page.next_page_number()
        next_page = f"{request.path}?{query.urlencode()}"
    return JsonResponse(
        {
            "count": paginator.count,
            "next": next_page,
            "results": (
                serialize_page(page.object_list)
                if serialize_page
                else [serializer(item) for item in page]
            ),
            **(extra or {}),
        }
    )


def concept_data(item, media=None):
    data = {
        "id": item.id,
        "code": item.code,
        "label": item.label,
        "definition": public_note(item.definition),
        "aliases": [alias.label for alias in getattr(item, "public_aliases", ())],
    }
    if media:
        data["media"] = media
    return data


def edition_data(item):
    if item.source == UNKNOWN:
        return {
            "id": item.id,
            "source": UNKNOWN,
            "title": SOURCES[UNKNOWN],
            "edition": "",
        }
    if is_hidden(item.source, item.scope_id):
        return {"id": item.id, "source": "anonymous", "title": ANONYMOUS, "edition": ""}
    return {
        "id": item.id,
        "source": item.source,
        "title": public_title(item.source, item.title, scope_id=item.scope_id),
        "edition": item.edition,
    }


def citation(record):
    source = book_source(record)
    byline = public_record(record)
    display = edition_data(record.edition)
    credit_note = byline.get("credit_note")
    if credit_note or source != record.edition.source:
        display.update(
            {
                "id": getattr(record, "credit_edition", None),
                "source": (
                    "anonymous"
                    if is_hidden(source, record.edition.scope_id)
                    else source
                ),
                "title": byline["title"],
                "edition": "",
            }
        )
    return {
        "id": record.id,
        "source": display,
        "locator": byline["locator"],
        **({"credit_note": credit_note} if credit_note else {}),
        "headword": record.headword,
        "kind": record.kind,
        "entry_id": record.entry_id,
    }


def dialect_data(dialect):
    if dialect is None:
        return None
    return dict(DialectRefSerializer(dialect).data)


def sense_citation(record, sense):
    result = citation(record)
    # Only reproduce unambiguous regional notes from the published dictionary
    # text. Private editorial notes and comments are not part of this citation.
    if record.edition.source == DICTIONARY:
        parsed = parse_definition(record.evidence.original_gloss, source=DICTIONARY)
        if (
            len(parsed.senses) == 1
            and parsed.senses[0].number == sense.sense_number
            and parsed.senses[0].gloss == sense.gloss
            and any(
                place in parsed.notes
                for place in (
                    "莆田",
                    "仙游",
                    "游洋",
                    "新县",
                    "山里",
                    "〔莆〕",
                    "〔仙〕",
                )
            )
        ):
            result["regional_note"] = public_note(public_regional_note(parsed.notes))
    return result


def sense_data(sense, register_annotations=None):
    entry = sense.entry
    if register_annotations is None:
        register_annotations = reading_register_annotations(
            entry.lexicon_pronunciations
        )
    writings = [
        row["text"]
        for row in ranked_writings(
            entry.lexicon_writings,
            entry.lexicon_sources,
            getattr(entry, "writing_votes", ()),
        )
    ]
    gloss = public_note(
        public_evidenced_gloss(
            sense.gloss, entry.lexicon_sources, sense_number=sense.sense_number
        )
    )
    original = public_note(sense.gloss)
    return {
        "id": sense.id,
        "entry_id": entry.id,
        "sense_number": sense.sense_number,
        "gloss": gloss,
        **({"original_gloss": original} if gloss != original else {}),
        "writing": writings[0] if writings else "",
        "writings": writings,
        "region": dialect_data(entry.usage_dialect),
        "pronunciations": [
            {
                "region": dialect_data(variant.dialect),
                "id": variant.pk,
                "ipa": variant.ipa,
                "ipa_context": variant.ipa_context,
                "plan_romanization": variant.plan_romanization,
                "plan_note": public_note(display_plan_note(variant)),
                "plan_version": variant.plan_version,
                "base_romanization": variant.base_romanization,
                "surface_romanization": variant.surface_romanization,
                "shared_contour": has_shared_contour(variant),
                "usage_note": public_note(variant.display_note),
                "romanization": (
                    variant.plan_romanization
                    if variant.plan_version
                    else (variant.surface_romanization or variant.base_romanization)
                ),
                "reading_type": variant.reading_type,
                "reading_label": variant.get_reading_type_display(),
                "register_annotation": register_annotations.get(variant.pk),
                "status": variant.status,
            }
            for variant in entry.lexicon_pronunciations
        ],
        "sources": [sense_citation(record, sense) for record in entry.lexicon_sources],
    }


def concept_edge(item, concept_id):
    outgoing = item.source_id == concept_id
    target = item.target if outgoing else item.source
    return {
        "id": item.id,
        "kind": item.kind,
        "direction": "outgoing" if outgoing else "incoming",
        "label": item.get_kind_display() if outgoing else REVERSE_LABELS[item.kind],
        "concept": concept_data(target),
        "note": public_concept_note(item.note),
        "region": dialect_data(item.region),
        "sources": [citation(record) for record in item.public_evidence],
    }


def sense_edge(item, entry_id):
    outgoing = item.source.entry_id == entry_id
    original = item.source if outgoing else item.target
    target = item.target if outgoing else item.source
    return {
        "id": item.id,
        "kind": item.kind,
        "direction": "outgoing" if outgoing else "incoming",
        "label": (
            "见于另条的参见"
            if not outgoing and item.kind == SenseRelation.Kind.SEE_ALSO
            else item.get_kind_display()
        ),
        "source_sense_number": original.sense_number,
        "expression": sense_data(target),
        "region": dialect_data(item.region),
        "sources": [citation(record) for record in item.public_evidence],
    }


# A quantity may suggest an attested unit in related concepts. It never
# creates a phrase, promotes a recording or changes exact entry counts.
_QUANTITY = re.compile(
    r"(?:[1-9][0-9]{0,5}|[一二两三四五六七八九]|[二三四五六七八九]?十[一二三四五六七八九]?)"
    r" *(?P<unit>[^一二三四五六七八九十百千万零〇两0-9\s]{1,4})"
)


def search_concepts(queryset, query, scope):
    if not query:
        return queryset.order_by("label", "id")
    aliases = ConceptAlias.objects.filter(
        label__icontains=query, public=True
    ).order_by()
    writings = (
        EntryWriting.objects.filter(is_current=True, writing__text=query)
        .exclude(status=EntryWriting.Status.REJECTED)
        .order_by()
        .values("entry_id")
    )
    expressions = public_expression_links(scope).filter(sense__entry_id__in=writings)
    matching = (
        Concept.objects.filter(
            Q(label__icontains=query)
            | Q(definition__icontains=query)
            | Q(code__icontains=query)
            | Q(pk__in=expressions.order_by().values("concept_id"))
            | Q(pk__in=aliases.values("concept_id"))
        )
        .order_by()
        .values("pk")
    )
    matches = Q(pk__in=matching)
    ranks = [When(label__iexact=query, then=Value(0))]
    quantity = _QUANTITY.fullmatch(query)
    if quantity:
        # Preserve every full-query hit ahead of opt-in unit suggestions,
        # including public aliases and expressions, before pagination.
        unit = quantity["unit"]
        suggestions = ConceptAlias.objects.filter(
            label=unit, concept__external_refs__quantity_unit=unit, public=True
        ).order_by()
        ranks.append(When(matches, then=Value(1)))
        matches |= Q(pk__in=suggestions.values("concept_id"))
    return (
        queryset.filter(matches)
        .annotate(
            exact_rank=Case(
                *ranks,
                default=Value(len(ranks)),
                output_field=IntegerField(),
            )
        )
        .order_by("exact_rank", "label", "id")
    )


@require_safe
def concept_search(request):
    scope = station_scope(request)
    query = request.GET.get("q", request.GET.get("search", "")).strip()
    if len(query) > 120:
        return JsonResponse({"detail": "检索词太长"}, status=400)
    rows = search_concepts(public_concepts(scope), query, scope)
    return concept_list_page(request, rows, scope)


def concept_list_page(request, rows, scope, extra=None):
    # Skip the media query for pages without illustrations. The batch lookup
    # still checks station visibility and asset permissions for every candidate.
    rows = rows.annotate(
        has_illustration=Exists(
            MediaIllustration.objects.filter(
                target_kind=MediaReference.Kind.CONCEPT,
                target_id=OuterRef("pk"),
                is_active=True,
            )
        )
    )
    audio = request.GET.get("audio_previews") == "1"
    if audio:
        from .list_previews import preview_accent, public_audio_previews

    def concepts_page(items):
        items = list(items)
        illustrations = public_illustrations(
            MediaReference.Kind.CONCEPT,
            [item.pk for item in items if item.has_illustration],
            request=request,
        )
        if not audio:
            return [concept_data(item, illustrations.get(item.pk)) for item in items]
        variants = public_audio_previews(
            scope,
            (item.pk for item in items),
            accent=preview_accent(request.GET, scope),
        )
        return [
            {
                **concept_data(item, illustrations.get(item.pk)),
                "preview_variants": variants.get(item.pk, []),
            }
            for item in items
        ]

    return page_response(request, rows, extra=extra, serialize_page=concepts_page)


@require_safe
def concept_details(request, pk=None, code=None):
    scope = station_scope(request)
    selector = {"code": code} if code is not None else {"pk": pk}
    concept = public_object(public_concepts(scope), **selector)
    topics = public_topics(scope, concept_id=concept.pk)
    illustrations = public_illustrations(
        MediaReference.Kind.CONCEPT,
        [concept.pk],
        request=request,
    )
    return JsonResponse(
        {
            **concept_data(concept, illustrations.get(concept.pk)),
            "topics": public_topic_data(topics, scope, request=request),
        }
    )


def expression_audio(scope, prefix):
    other_primary = RecordingEntryLink.objects.filter(
        recording_id=OuterRef("recording_id"),
        role=RecordingEntryLink.Role.PRIMARY,
        status=RecordingEntryLink.Status.ACCEPTED,
        is_current=True,
    ).exclude(pk=OuterRef("pk"))
    audio = (
        RecordingEntryLink.objects.filter(
            recording__visibility=True,
            recording__status=Recording.Status.PUBLISHED,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )
        .select_related("recording__usage_dialect__parent__parent__parent")
        .annotate(other_primary=Exists(other_primary))
        .prefetch_related(recording_proofs(scope))
        .order_by("id")
    )
    if scope is not None:
        audio = audio.filter(recording__usage_dialect_id__in=scope)
    return Prefetch(
        f"{prefix}__recording_links", queryset=audio, to_attr="contributions"
    )


def clip_reading(link, sense):
    """A reader may use a published clip's own labels, never a guessed word reading."""
    clip = link.recording
    if (
        link.role != RecordingEntryLink.Role.PRIMARY
        or (link.sense_id and sense.status != EntrySense.Status.REVIEWED)
        or getattr(link, "other_primary", True)
        or not clip.visibility
        or clip.status != Recording.Status.PUBLISHED
        or not clip.audio_url.strip()
        or clip.audio_url.strip() == "null"
    ):
        return {}
    reading = recording_pronunciation(clip, link)
    return {"pronunciation": reading} if reading else {}


def linked_recordings(sense, limit=6):
    return [
        {
            "id": link.recording_id,
            "region": dialect_data(link.recording.usage_dialect),
            "sense_specific": bool(link.sense_id),
            "link_role": link.role,
            "recording_type": link.recording.recording_type,
            "reading_type": link.recording.reading_type,
            "reading_type_label": link.recording.reading_type_label,
            **clip_reading(link, sense),
        }
        for link in sense.entry.contributions
        if not link.sense_id or link.sense_id == sense.id
    ][:limit]


@require_safe
def concept_expressions(request, pk):
    scope = station_scope(request)
    concept = public_object(public_concepts(scope), pk=pk)
    rows = (
        public_expression_links(scope)
        .filter(concept=concept)
        .prefetch_related(expression_audio(scope, "sense__entry"))
    )
    # Character readings are evidence on the written form. A literary sound
    # cannot by itself establish another dialect word or semantic equivalence.
    names = (
        EntryWriting.objects.filter(
            entry_id__in=rows.values("sense__entry_id"),
            is_current=True,
            relation_type="primary",
        )
        .exclude(status="rejected")
        .values("writing__text")
    )
    related_readings = (
        public_records(scope)
        .filter(edition__source=LITERARY, headword__in=names)
        .prefetch_related(
            Prefetch(
                "entry__pronunciation_variants",
                queryset=PronunciationVariant.objects.exclude(
                    status="rejected"
                ).select_related("dialect__parent__parent__parent"),
                to_attr="readings",
            )
        )
    )
    reference_readings = [
        {
            "source": citation(r),
            "writing": r.headword,
            "readings": [
                {
                    "pinyin": (
                        v.plan_romanization
                        if v.plan_version
                        else (v.surface_romanization or v.base_romanization)
                    ),
                    "plan_version": v.plan_version,
                    "plan_romanization": v.plan_romanization,
                    "plan_note": public_note(display_plan_note(v)),
                    "ipa_context": v.ipa_context,
                    "base_romanization": v.base_romanization,
                    "surface_romanization": v.surface_romanization,
                    "shared_contour": has_shared_contour(v),
                    "ipa": v.ipa,
                    "kind": v.get_reading_type_display(),
                    "status": v.status,
                    "region": dialect_data(v.dialect),
                }
                for v in r.entry.readings
                if scope is None or v.dialect_id in scope
            ],
        }
        for r in related_readings[:12]
    ]
    rows = with_expression_details(rows.select_related("sense"), scope, "sense__entry")
    rows = rows.order_by(
        "sense__entry__usage_dialect_id", "sense__entry_id", "sense__sense_number", "id"
    )

    def expressions_page(items):
        from .literary_revision import entry_revisions

        items = list(items)
        revisions = entry_revisions(scope, {item.sense.entry_id for item in items})
        annotations = reading_register_annotations(
            variant
            for item in items
            for variant in item.sense.entry.lexicon_pronunciations
        )
        return [
            {
                **sense_data(item.sense, annotations),
                "revision": revisions.get(item.sense.entry_id),
                "relation_type": item.relation_type,
                "relation_label": item.get_relation_type_display(),
                "recordings": linked_recordings(item.sense),
            }
            for item in items
        ]

    return page_response(
        request,
        rows,
        extra={"character_readings": reference_readings},
        serialize_page=expressions_page,
    )


def ranked_edges(scope, concept_ids):
    return (
        public_edges(ConceptRelation, scope)
        .filter(Q(source_id__in=concept_ids) | Q(target_id__in=concept_ids))
        .annotate(
            direction_rank=Case(
                When(source_id__in=concept_ids, then=Value(0)), default=Value(1)
            ),
            origin_rank=Case(
                When(origin=ConceptRelation.Origin.EDITOR, then=Value(0)),
                default=Value(1),
            ),
        )
        .order_by("direction_rank", "origin_rank", "id")
    )


def recommendation_card(target, kind, label, topic_id, topic_title):
    return {
        "id": f"{kind}-{target.pk}",
        "kind": kind,
        "direction": "outgoing",
        "label": label,
        "note": "",
        "sources": [],
        "topic_id": topic_id,
        "topic_title": topic_title,
        "concept": concept_data(target),
    }


def recommendations(scope, concept_ids, edges, limit=6):
    if not concept_ids:
        return []
    selected = []
    seen = set(concept_ids)
    for edge in edges[:100]:
        anchor, target = (
            (edge.source_id, edge.target_id)
            if edge.source_id in concept_ids
            else (edge.target_id, edge.source_id)
        )
        if target in seen:
            continue
        seen.add(target)
        selected.append(concept_edge(edge, anchor))
        if len(selected) == limit:
            return selected

    for neighbor in semantic_neighbors(scope, concept_ids, seen, limit - len(selected)):
        seen.add(neighbor.target_id)
        selected.append(
            {
                **recommendation_card(
                    neighbor.target,
                    "similar",
                    neighbor.get_reason_display(),
                    neighbor.topic_id,
                    neighbor.topic.title if neighbor.topic is not None else None,
                ),
                "reason": neighbor.reason,
            }
        )
    if len(selected) == limit:
        return selected

    leaves = leaf_topics_for_concepts(concept_ids)
    memberships = public_topic_memberships().filter(topic_id__in=leaves)
    topic = (
        memberships.filter(concept_id=OuterRef("pk"))
        .annotate(
            broad=Case(When(topic__parent_id=None, then=Value(1)), default=Value(0))
        )
        .order_by("broad", "topic__sort_order", "topic_id")
    )
    neighbors = (
        public_concepts(scope)
        .filter(pk__in=memberships.values("concept_id"))
        .exclude(pk__in=seen)
        .annotate(
            related_topic_id=Subquery(topic.values("topic_id")[:1]),
            related_topic_title=Subquery(topic.values("topic__title")[:1]),
            broad_topic=Subquery(topic.values("broad")[:1]),
            label_length=Length("label"),
        )
        .annotate(
            # Prefer navigable dictionary headings to sentence-length
            # labels. This is only a fallback after attested and ranked links.
            concise=Case(
                When(label_length__range=(2, 4), then=Value(0)),
                When(label_length=1, then=Value(1)),
                default=Value(2),
            )
        )
        .order_by("broad_topic", "concise", "label_length", "label", "pk")[
            : limit - len(selected)
        ]
    )
    selected.extend(
        recommendation_card(
            target,
            "topic",
            "同一主题",
            target.related_topic_id,
            target.related_topic_title,
        )
        for target in neighbors
    )
    return selected


@require_safe
def concept_relations(request, pk, recommend=False):
    scope = station_scope(request)
    public_object(public_concepts(scope), pk=pk)
    concept_ids = {pk}
    rows = ranked_edges(scope, concept_ids)
    if recommend:
        selected = recommendations(scope, concept_ids, rows)
        return JsonResponse({"count": len(selected), "next": None, "results": selected})
    return page_response(request, rows, lambda item: concept_edge(item, pk))


@require_safe
def entry_relations(request, pk):
    scope = station_scope(request)
    entry = public_object(public_entries(scope), pk=pk)
    rows = (
        public_edges(SenseRelation, scope)
        .filter(Q(source__entry_id=pk) | Q(target__entry_id=pk))
        .order_by("id")
    )
    concepts = [
        {
            "sense_number": item.sense.sense_number,
            "relation_type": item.relation_type,
            "concept": concept_data(item.concept),
        }
        for item in sense_concepts(pk, scope)
    ]
    concept_ids = {item["concept"]["id"] for item in concepts}
    followups = recommendations(scope, concept_ids, ranked_edges(scope, concept_ids))
    return page_response(
        request,
        rows,
        lambda item: sense_edge(item, entry.id),
        extra={
            "concepts": concepts,
            "recommendations": followups,
            "sources": [
                citation(record)
                for record in public_records(scope, with_credit=True).filter(
                    entry=entry
                )
            ],
        },
    )


@require_safe
def source_list(request):
    records = public_records(station_scope(request))
    rows = DictionaryEdition.objects.filter(
        pk__in=records.values("edition_id")
    ).order_by("title", "id")
    return page_response(request, rows, edition_data)


@require_safe
def source_detail(request, pk):
    scope = station_scope(request)
    records = public_records(scope).filter(edition_id=pk)
    edition = public_object(
        DictionaryEdition.objects.all(), pk=pk, pk__in=records.values("edition_id")
    )
    if edition.source == LEGACY:
        records = public_records(scope, with_credit=True).filter(edition_id=pk)
    query = request.GET.get("q", "").strip()
    if len(query) > 120:
        return JsonResponse({"detail": "检索词太长"}, status=400)
    if query:
        records = records.filter(headword__icontains=query)
    return page_response(
        request, records.order_by("id"), citation, {"source": edition_data(edition)}
    )


@require_safe
def topic_list(request):
    # No root metadata is returned here. Reuse the station scope directly
    # unless the caller requested a specific dialect.
    scope = station_scope(request)
    if request.GET.get("dialect", "").strip() not in ("", "all"):
        _, scope = requested_dialect(request)
    from .list_previews import preview_accent

    shelf = request.GET.get("shelf") == "1"
    accent = (
        preview_accent(request.GET, scope)
        if shelf and request.GET.get("audio_previews") == "1"
        else None
    )
    topics = public_topics(scope)
    if request.GET.get("roots") == "1":
        topics = topics.filter(parent__isnull=True)
    return page_response(
        request,
        topics,
        serialize_page=lambda items: public_topic_data(
            items, scope, shelf=shelf, audio_accent=accent, request=request
        ),
    )


@require_safe
def topic_detail(request, pk):
    _, scope = requested_dialect(request)
    topic = public_object(public_topics(scope), pk=pk)
    query = request.GET.get("q", "").strip()
    if len(query) > 120:
        return JsonResponse({"detail": "检索词太长"}, status=400)
    concepts = search_concepts(topic_concepts(topic.pk, scope), query, scope)
    return concept_list_page(
        request,
        concepts,
        scope,
        {
            "topic": public_topic_data(
                [topic],
                scope,
                shelf=request.GET.get("shelf") == "1",
                request=request,
            )[0]
        },
    )
