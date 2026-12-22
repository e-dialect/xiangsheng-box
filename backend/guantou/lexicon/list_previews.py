"""Public audio projections for a page of concept or official shelf rows."""

from collections import defaultdict

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import Case, Count, Exists, F, OuterRef, Q, Subquery, Value, When

from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)
from guantou.place_directory import query_id
from guantou.reading_scope import reading_subtree

from .credits import public_note
from .parsing import CIRCLED, parse_definition
from .queries import public_expression_links

RECORDING = "sense__entry__recording_links__recording"


def exact_concept_audio(scope, concept_ids):
    # A whole-word recording can stand for an exact meaning only if it
    # points to that sense or the entry has just one sense.
    from .atlas import available_public_audio

    other_senses = EntrySense.objects.filter(
        entry_id=OuterRef("sense__entry_id")
    ).exclude(pk=OuterRef("sense_id"))
    return public_expression_links(scope).filter(
        Q(sense__entry__recording_links__sense_id=F("sense_id"))
        | (
            Q(sense__entry__recording_links__sense_id__isnull=True)
            & ~Exists(other_senses)
        ),
        relation_type=EntrySenseConcept.RelationType.EXACT,
        concept_id__in=concept_ids,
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


def has_one_gloss(gloss):
    # Unsplit legacy glosses may encode several numbered senses in one field.
    return (
        not gloss.lstrip().startswith(CIRCLED[0])
        or len(parse_definition(gloss).senses) <= 1
    )


def preview_accent(params, scope):
    try:
        preferred = query_id(params, "preferred_dialect_id")
    except ValueError:
        return None, []
    if not preferred or (scope is not None and preferred not in scope):
        return None, []
    node = Dialect.objects.filter(pk=preferred).first()
    return (preferred, reading_subtree(node, scope)) if node else (None, [])


def public_audio_previews(scope, concept_ids, *, accent=(None, ())):
    ids = set(concept_ids)
    if not ids:
        return {}
    preferred, nearby = accent
    variants = PronunciationVariant.objects.filter(
        entry_id=OuterRef("sense__entry_id"),
        dialect_id=OuterRef(f"{RECORDING}__usage_dialect_id"),
        status__in=[
            PronunciationVariant.Status.REVIEWED,
            PronunciationVariant.Status.DISPUTED,
        ],
    ).order_by()
    ambiguous = (
        variants.values("entry_id").annotate(total=Count("pk")).filter(total__gt=1)
    )
    reading = variants.filter(status=PronunciationVariant.Status.REVIEWED)
    writing = EntryWriting.objects.filter(
        entry_id=OuterRef("sense__entry_id"),
        is_current=True,
        relation_type=EntryWriting.RelationType.PRIMARY,
        status=EntryWriting.Status.REVIEWED,
    ).order_by("pk")
    rows = (
        exact_concept_audio(scope, ids)
        .filter(
            Exists(reading),
            ~Exists(ambiguous),
            sense__entry__status=Entry.Status.REVIEWED,
            sense__status=EntrySense.Status.REVIEWED,
        )
        .annotate(
            preferred_point=Case(
                When(**{f"{RECORDING}__usage_dialect_id": preferred}, then=Value(0)),
                When(**{f"{RECORDING}__usage_dialect_id__in": nearby}, then=Value(1)),
                default=Value(2),
            ),
            headword=Subquery(writing.values("writing__text")[:1]),
            ipa=Subquery(reading.values("ipa")[:1]),
            version=Subquery(reading.values("plan_version")[:1]),
            plan=Subquery(reading.values("plan_romanization")[:1]),
            base=Subquery(reading.values("base_romanization")[:1]),
            surface=Subquery(reading.values("surface_romanization")[:1]),
            stratum=Subquery(reading.values("reading_type")[:1]),
        )
        .order_by(
            "concept_id",
            "preferred_point",
            f"{RECORDING}__usage_dialect__sort_order",
            f"{RECORDING}__usage_dialect_id",
            f"{RECORDING}__id",
        )
        .values_list(
            "concept_id",
            "sense__gloss",
            f"{RECORDING}__id",
            f"{RECORDING}__usage_dialect_id",
            f"{RECORDING}__usage_dialect__name",
            f"{RECORDING}__media_id",
            f"{RECORDING}__audio_url",
            f"{RECORDING}__recording_type",
            f"{RECORDING}__metadata__{Recording.READING_TYPE_KEY}",
            "headword",
            "ipa",
            "version",
            "plan",
            "base",
            "surface",
            "stratum",
        )
    )
    validate_url = URLValidator(schemes=["http", "https"])
    selected = defaultdict(dict)
    for row in rows.iterator():
        (
            concept,
            gloss,
            clip,
            region,
            name,
            media,
            url,
            kind,
            clip_stratum,
            headword,
            ipa,
            version,
            plan,
            base,
            surface,
            stratum,
        ) = row
        if len(selected[concept]) >= 3 or region in selected[concept]:
            continue
        if (
            kind == Recording.RecordingType.WORD
            and clip_stratum
            in (Recording.ReadingType.LITERARY, Recording.ReadingType.COLLOQUIAL)
            and stratum != clip_stratum
        ):
            continue
        # Match the atlas. An unresolved versioned plan has no citation
        # spelling yet, even when the source preserves a transcription.
        pinyin = plan if version else (surface or base or "")
        if (
            not headword
            or not (pinyin.strip() or ipa.strip())
            or not has_one_gloss(gloss)
        ):
            continue
        if not media:
            try:
                validate_url(url.strip())
            except ValidationError:
                continue
        # A recording identifier is sufficient. Playback rechecks its public
        # availability and only then resolves the current media on demand.
        selected[concept][region] = {
            "place_label": name,
            "headword": public_note(headword),
            "pinyin": pinyin,
            "ipa": ipa,
            "featured_recording_id": clip,
        }
    if selected:
        # The public directory is a tree of arbitrary depth. Hydrate the
        # parent links once per page so qualified_code makes no per-clip
        # queries. Only points with a selected in-scope clip are projected.
        directory = {
            node.pk: node for node in Dialect.objects.only("code", "parent_id")
        }
        for node in directory.values():
            node.parent = directory.get(node.parent_id)
        for regions in selected.values():
            for pk, item in regions.items():
                if pk in directory:
                    item["dialect"] = {
                        "id": pk,
                        "name": item["place_label"],
                        "qualified_code": directory[pk].qualified_code,
                    }
    return {key: list(regions.values()) for key, regions in selected.items()}
