"""Public reading of one written form without merging source entries or senses."""

import re
from collections import defaultdict

from django.db.models import Case, Exists, F, OuterRef, Q, Value, When
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from guantou.models import Dialect, EntrySense, EntryWriting, PronunciationVariant
from utils.exceptions.types.not_found import NotFoundException

from .models import SourceRecord
from .queries import (
    public_concepts,
    public_expression_links,
    public_records,
    with_expression_details,
)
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

    def __init__(self, scope, senses):
        super().__init__(scope, "writing", None, 1, SENSES_PER_PAGE, set())
        self.senses = senses

    def collect_senses(self):
        return len(self.senses), self.senses


def public_form_senses(scope, writing):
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
    return EntrySense.objects.filter(
        Exists(reader_entries(scope).filter(pk=OuterRef("entry_id")))
    ).filter(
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


def indexed_search_entries(scope, rows):
    requested = {
        row["id"]: row["display_writing"].strip()
        for row in rows
        if valid_writing(row["display_writing"].strip())
    }
    # Search serializes only the current primary writing. Compare the exact text
    # and reuse the same sense and scope checks as the public writing endpoint.
    senses = public_form_senses(
        scope,
        OuterRef(OuterRef("writing__text")),
    ).filter(entry_id=OuterRef("entry_id"))
    indexed = current_writings().filter(
        Exists(senses),
        entry_id__in=requested,
        relation_type=EntryWriting.RelationType.PRIMARY,
    )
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
    dialect_ids = set(dialect.descendant_ids())
    if scope is not None:
        dialect_ids.intersection_update(scope)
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
    rows = available
    concept = None
    if concept_id:
        concept = public_object(public_concepts(scope), pk=concept_id)
        matching = public_expression_links(scope).filter(concept_id=concept.pk)
        rows = available.filter(pk__in=matching.values("sense_id"))
    count = rows.count()
    start = (page - 1) * SENSES_PER_PAGE
    stop = start + SENSES_PER_PAGE
    if start >= count:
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
    items = list(
        with_expression_details(page_rows, scope, "entry").prefetch_related(
            expression_audio(scope, "entry")
        )
    )
    concepts = entry_links(scope, [item.pk for item in items])
    reader = FormReader(scope, items).data(request)
    results = []
    for item in items:
        sources = item.entry.lexicon_sources
        pronunciation_only = bool(sources) and all(
            record.kind == SourceRecord.Kind.READING for record in sources
        )
        results.append(
            {
                **sense_data(item),
                "usage_note": (
                    item.usage_note if item.status == EntrySense.Status.REVIEWED else ""
                ),
                "concepts": concepts[item.pk],
                "reading_only": pronunciation_only,
                "recordings": linked_recordings(item, limit=None),
            }
        )
    return JsonResponse(
        {
            "writing": writing,
            "concept": concept_data(concept) if concept else None,
            "other_uses": bool(concept and available.count() > count),
            "results": results,
            "senses": reader["senses"],
            "count": count,
            "next": page + 1 if stop < count else None,
        }
    )
