"""Public reading of one written form without merging source entries or senses."""

import re
from collections import defaultdict

from django.db import connection
from django.db.models import Case, Exists, F, OuterRef, Q, Value, When
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from siteconfig.stations import _scope
from guantou.reading_scope import reading_subtree
from guantou.models import Dialect, EntrySense, EntryWriting, PronunciationVariant
from guantou.pronunciation_register import reading_register_annotations
from utils.exceptions.types.not_found import NotFoundException

from files.illustrations import public_illustrations
from files.models import MediaReference
from .models import SourceRecord
from .queries import (
    public_concepts,
    public_expression_links,
    public_records,
    with_expression_details,
)
from .reading_examples import example_rows
from .reading_correspondence import character_annotations
from .reader import ReaderPage, SENSES_PER_PAGE, current_writings, reader_entries
from .sources import LEGACY
from .views import (
    concept_data,
    expression_audio,
    linked_recordings,
    public_object,
    sense_data,
    station_scope,
)


class FormReader(ReaderPage):
    """Tokenize one bounded page together, preserving each sense's own evidence."""

    # Raw page excerpts and their full word indices belong on the source
    # entry, which is linked explicitly by the evidence section.
    include_source_excerpts = False

    def __init__(self, scope, senses, writing):
        super().__init__(scope, "writing", None, 1, SENSES_PER_PAGE, set())
        self.senses = senses
        self.heading = writing

    def collect_senses(self):
        return len(self.senses), self.senses


def public_form_senses(scope, writing, *, include_archived=True):
    senses = EntrySense.objects.filter(
        Exists(reader_entries(scope).filter(pk=OuterRef("entry_id")))
    )
    if not include_archived:
        return senses.filter(status=EntrySense.Status.REVIEWED)
    # The archived site's original, publicly displayed text can be read as-is.
    # Do not widen that exception to other drafts, edits or rejected forms.
    archived = public_records(scope).filter(
        entry_id=OuterRef("entry_id"),
        kind=SourceRecord.Kind.ENTRY,
        edition__source=LEGACY,
        owns_entry=False,
        headword=writing,
        evidence__original_gloss=OuterRef("gloss"),
    )
    return senses.filter(
        Q(status=EntrySense.Status.REVIEWED)
        | (
            Q(
                status=EntrySense.Status.DRAFT,
                sense_number=1,
                gloss=F("entry__summary"),
            )
            & Exists(archived)
        )
    )


def matching_senses(scope, writing):
    # A variant or a coincidental occurrence inside a gloss is not the headword.
    primary = current_writings().filter(relation_type=EntryWriting.RelationType.PRIMARY)
    spelling = (
        current_writings()
        .filter(writing__text=writing)
        .filter(
            Q(relation_type=EntryWriting.RelationType.PRIMARY)
            | ~Exists(primary.filter(entry_id=OuterRef("entry_id")))
        )
    )
    return public_form_senses(scope, writing).filter(
        entry_id__in=spelling.values("entry_id")
    )


def valid_writing(writing):
    return 1 <= len(writing) <= 160 and not re.search(r"[\x00-\x1f\x7f]", writing)


def indexed_writings(scope, *, include_archived):
    # Search serializes only the current primary writing. Compare the exact text
    # and reuse the same sense and scope checks as the public writing endpoint.
    senses = public_form_senses(
        scope,
        OuterRef(OuterRef("writing__text")),
        include_archived=include_archived,
    ).filter(entry_id=OuterRef("entry_id"))
    return current_writings().filter(
        Exists(senses),
        relation_type=EntryWriting.RelationType.PRIMARY,
    )


def indexed_search_entries(scope, rows, *, snapshot=None):
    requested = {
        row["id"]: row["display_writing"].strip()
        for row in rows
        if valid_writing(row["display_writing"].strip())
    }
    if not requested:
        return set()
    if snapshot is not None and not (snapshot.scope == scope == _scope.get()):
        snapshot = None
    if (
        scope
        and snapshot is not None
        and snapshot.version is not None
        and connection.vendor == "sqlite"
        and connection.get_autocommit()
        and not connection.in_atomic_block
    ):
        # Let the same live public-form query decide the archived exception.
        # SQLite pushes this page filter down to the entry_id index.
        sql, params = snapshot.writing_index_sql
        if len(params) + len(requested) <= connection.features.max_query_params:
            placeholders = ", ".join(["%s"] * len(requested))
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT box_entry, box_text FROM ({sql}) WHERE box_entry IN ({placeholders})",
                    (*params, *requested),
                )
                return {pk for pk, text in cursor if text == requested[pk]}
    # An archived draft is the only exception to the reviewed-sense rule.
    has_drafts = EntrySense.objects.filter(
        entry_id__in=requested, status=EntrySense.Status.DRAFT
    ).exists()
    if not has_drafts and snapshot is not None:
        primary = snapshot.reviewed_writings
    else:
        primary = indexed_writings(scope, include_archived=has_drafts)
    indexed = primary.filter(entry_id__in=requested)
    return {
        entry_id
        for entry_id, text in indexed.values_list("entry_id", "writing__text")
        if text == requested[entry_id]
    }


def identifier(request, name):
    if name not in request.GET:
        return None
    value = request.GET[name]
    if not re.fullmatch(r"[1-9][0-9]{0,17}", value):
        raise ValueError
    return int(value)


def entry_links(scope, ids):
    linked = defaultdict(list)
    for link in (
        public_expression_links(scope)
        .filter(sense_id__in=ids)
        .exclude(concept__lexicon_profile__public=False)
        .select_related("concept")
        .order_by("sense_id", "relation_type", "concept__label", "id")
    ):
        linked[link.sense_id].append(
            {
                "id": link.concept_id,
                "code": link.concept.code,
                "label": link.concept.label,
                "relation_type": link.relation_type,
                "relation_label": link.get_relation_type_display(),
            }
        )
    return linked


def rank_accent(rows, scope, dialect_id):
    dialects = Dialect.objects.filter(pk=dialect_id)
    if scope is not None:
        dialects = dialects.filter(pk__in=scope)
    dialect = dialects.first()
    if dialect is None:
        return rows, []
    dialect_ids = set(reading_subtree(dialect, scope))
    pronunciations = PronunciationVariant.objects.filter(
        entry_id=OuterRef("entry_id"), dialect_id__in=dialect_ids
    ).exclude(status=PronunciationVariant.Status.REJECTED)
    recordings = expression_audio(dialect_ids, "entry").queryset.filter(
        Q(sense_id=OuterRef("pk")) | Q(sense_id__isnull=True),
        entry_id=OuterRef("entry_id"),
    )
    rank = Case(
        When(Exists(pronunciations) | Exists(recordings), then=Value(0)),
        default=Value(1),
    )
    return rows.annotate(accent_rank=rank), ["accent_rank"]


@require_safe
def written_form(request):
    writing = request.GET.get("writing", "").strip()
    if not valid_writing(writing):
        return JsonResponse({"detail": "请指定一种完整写法"}, status=400)
    try:
        page = int(request.GET.get("page", "1"))
        if not 1 <= page <= 1000:
            raise ValueError
        concept_id = identifier(request, "concept_id")
        preferred = identifier(request, "entry_id")
        preferred_dialect = identifier(request, "preferred_dialect_id")
    except ValueError:
        return JsonResponse({"detail": "页码或编号无效"}, status=400)
    scope = station_scope(request)
    available = matching_senses(scope, writing)
    from .transcription_alias import active

    rows = available.exclude(
        entry_id__in=active(scope)
        .filter(record__headword=writing)
        .values("record__entry_id")
    )
    concept = None
    if concept_id:
        concept = public_object(public_concepts(scope), pk=concept_id)
        matching = public_expression_links(scope).filter(concept_id=concept.pk)
        rows = available.filter(pk__in=matching.values("sense_id"))
    count = rows.count()
    # A compact pronunciation index needs all the readings of common polyphones,
    # including the examples after the first twenty senses.
    view = request.GET.get("view", "") if len(writing) == 1 else ""
    size = 64 if view in {"readings", "character"} else SENSES_PER_PAGE
    start = (page - 1) * size
    stop = start + size
    examples = example_rows(scope, writing) if page == 1 and not concept_id else []
    if start >= count and not examples:
        raise NotFoundException()
    # This ID only ranks already visible data. It cannot disclose an unrelated
    # record, add another accent, or grant access to non-public evidence.
    if preferred:
        rows = rows.annotate(
            preferred=Case(When(entry_id=preferred, then=Value(0)), default=Value(1))
        )
    order = ["preferred"] if preferred else []
    if preferred_dialect:
        rows, accent_order = rank_accent(rows, scope, preferred_dialect)
        order.extend(accent_order)
    page_rows = rows.order_by(*order, "entry_id", "sense_number", "pk")[start:stop]
    compact = view == "readings"
    details = with_expression_details(page_rows, scope, "entry")
    items = list(
        details
        if compact
        else details.prefetch_related(expression_audio(scope, "entry"))
    )
    concepts = {} if compact else entry_links(scope, [item.pk for item in items])
    revisions, correspondences = character_annotations(scope, writing, items)
    register_annotations = reading_register_annotations(
        variant for item in items for variant in item.entry.lexicon_pronunciations
    )
    form_reader = FormReader(scope, items, writing)
    if compact:
        # Search shows plain summaries. Leave tokenization, full source details
        # and audio URLs to the selected word page.
        _, _, sense_rows, _ = form_reader.collect()
        reader = {
            "heading": {"text": writing},
            "senses": [
                {
                    "id": fields["id"],
                    "gloss": {"text": gloss.text},
                    "examples": [
                        {"text": body.text} for _, body, _ in example_items[:3]
                    ],
                }
                for fields, gloss, example_items in sense_rows
            ],
        }
    else:
        reader = form_reader.data(request)
    results = []
    for item in items:
        sources = item.entry.lexicon_sources
        pronunciation_only = bool(sources) and all(
            record.kind == SourceRecord.Kind.READING for record in sources
        )
        detail = sense_data(item, register_annotations)
        if item.pk in correspondences:
            detail["reading_correspondence"] = correspondences[item.pk]
        if compact:
            detail.pop("sources", None)
            detail.pop("original_gloss", None)
        results.append(
            {
                **detail,
                "revision": (
                    revisions.get(item.entry_id) if pronunciation_only else None
                ),
                "usage_note": (
                    item.usage_note if item.status == EntrySense.Status.REVIEWED else ""
                ),
                "concepts": concepts.get(item.pk, []),
                "reading_only": pronunciation_only,
                "recordings": [] if compact else linked_recordings(item, limit=None),
            }
        )
    concept_media = (
        public_illustrations(
            MediaReference.Kind.CONCEPT,
            [concept.pk],
            request=request,
        ).get(concept.pk)
        if concept
        else None
    )
    return JsonResponse(
        {
            "writing": writing,
            "heading": reader["heading"],
            "example_uses": examples,
            "concept": concept_data(concept, concept_media) if concept else None,
            "other_uses": bool(concept and available.count() > count),
            "results": results,
            "senses": reader["senses"],
            "count": count,
            "next": page + 1 if stop < count else None,
        }
    )
