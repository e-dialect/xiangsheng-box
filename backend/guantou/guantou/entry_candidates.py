"""Exact matches for the contribution form. Never infer or change identity."""

import re
from collections import defaultdict
from unicodedata import normalize

from django.db.models import Q

from utils.exceptions.types.bad_request import BadRequestException

from .models import (
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
)
from .reading_scheme import flat_spelling
from .shared_serializers import DialectRefSerializer

PAGE_SIZE = 12
MAX_ENTRY_ID = (1 << 63) - 1


def attachment_candidates(request, public_links):
    # Import here to avoid loading the reader while the entry API initializes.
    from lexicon.atlas import available_public_audio
    from lexicon.reader import current_writings, reader_entries
    from lexicon.views import requested_dialect

    raw = request.query_params.get("writing", "").strip()
    normalized = normalize("NFKC", raw)
    if not raw or max(len(raw), len(normalized)) > 160:
        raise BadRequestException("请填写不超过 160 字的写法")
    cursor = request.query_params.get("after", "")
    if cursor and (
        not re.fullmatch(r"[1-9][0-9]{0,18}", cursor) or int(cursor) > MAX_ENTRY_ID
    ):
        raise BadRequestException("查找位置无效")
    after = int(cursor) if cursor else 0
    _, scope = requested_dialect(request)
    current = current_writings().filter(status=EntryWriting.Status.REVIEWED)
    keys = {raw, normalized}
    matched = current.filter(
        Q(writing__text__in=keys) | Q(writing__normalized_text__in=keys)
    )
    # Only accept reviewed alternates attached to this very entry. Traversing
    # a shared spelling through a different entry would conflate homographs.
    primary = current.filter(relation_type=EntryWriting.RelationType.PRIMARY)
    entries = list(
        reader_entries(scope)
        .filter(
            Q(submission_media__isnull=True)
            | Q(submission_media__recording__in=available_public_audio(scope))
        )
        .filter(
            status=Entry.Status.REVIEWED,
            pk__gt=after,
            pk__in=matched.values("entry_id"),
        )
        .filter(pk__in=primary.values("entry_id"))
        .select_related("usage_dialect__parent__parent__parent")
        .order_by("pk")[: PAGE_SIZE + 1]
    )
    if not entries:
        return {"results": [], "next_cursor": None}
    next_cursor = str(entries[PAGE_SIZE - 1].pk) if len(entries) > PAGE_SIZE else None
    entries = entries[:PAGE_SIZE]
    ids = [item.pk for item in entries]
    writings = dict(
        primary.filter(entry_id__in=ids).values_list("entry_id", "writing__text")
    )
    variants = PronunciationVariant.objects.filter(
        entry_id__in=ids, status=PronunciationVariant.Status.REVIEWED
    )
    if scope is not None:
        variants = variants.filter(dialect_id__in=scope)
    sounds = defaultdict(set)
    for entry_id, base, plan in variants.values_list(
        "entry_id", "base_romanization", "plan_romanization"
    ):
        for spelling in (base, plan):
            if key := flat_spelling(spelling):
                sounds[entry_id].add(key)
    meanings = defaultdict(set)
    links = public_links.filter(
        sense__entry_id__in=ids,
        sense__status=EntrySense.Status.REVIEWED,
        relation_type=EntrySenseConcept.RelationType.EXACT,
    )
    for entry_id, label in links.values_list("sense__entry_id", "concept__label"):
        meanings[entry_id].add(label)
    results = [
        {
            "id": item.pk,
            "writing": writings[item.pk],
            "dialect": (
                DialectRefSerializer(item.usage_dialect).data
                if item.usage_dialect_id
                else None
            ),
            "sounds": sorted(sounds[item.pk])[:32],
            "concepts": sorted(meanings[item.pk])[:12],
        }
        for item in entries
        if item.pk in writings
    ]
    return {"results": results, "next_cursor": next_cursor}
