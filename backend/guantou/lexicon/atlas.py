"""Public administrative map points, never device or private recording locations."""

from collections import defaultdict

from django.apps import apps
from django.db.models import (
    Count,
    Exists,
    F,
    OuterRef,
    Prefetch,
    Q,
)
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from guantou.orthography import ranked_writings, public_books, recording_prefetch
from guantou.place_directory import mapped_places, mapping_data, query_id
from guantou.reading_scope import reading_subtree
from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.pronunciation_register import reading_register_annotations
from guantou.reading_scheme import display_plan_note, has_shared_contour

from .credits import public_note
from .reading_examples import public_reading_records

from .queries import public_concepts, public_entries, public_expression_links
from .models import SourceRecord
from .parsing import parse_definition
from .views import public_object, station_scope


def places_in_scope(scope):
    Place = apps.get_model("guantou", "AdministrativePlace")
    rows = Place.objects.filter(
        is_active=True, coverage__isnull=False, level__in=Place.Level.values
    )
    if scope is not None:
        rows = rows.filter(coverage_id__in=scope)
    return rows.order_by("code", "id")


def place_data(place):
    return {
        "id": place.pk,
        "code": place.code,
        "name": place.name,
        "full_name": place.full_name,
        "level": place.level,
        "longitude": place.longitude,
        "latitude": place.latitude,
    }


@require_safe
def place_list(request):
    rows = places_in_scope(station_scope(request))
    query = request.GET.get("q", "").strip()
    if len(query) > 120:
        return JsonResponse({"detail": "检索词太长"}, status=400)
    if query:
        rows = rows.filter(Q(name__icontains=query) | Q(full_name__icontains=query))
    try:
        dialect_id = query_id(request.GET, "dialect_id")
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    include_mapping = request.GET.get("include_mapping") == "true"
    if include_mapping or dialect_id:
        rows = mapped_places(rows, station_scope(request), dialect_id)
    return JsonResponse(
        {
            "results": [
                {
                    **place_data(place),
                    **(mapping_data(place) if include_mapping else {}),
                }
                for place in rows
            ]
        }
    )


def selected_scope(request, scope):
    code = request.GET.get("dialect_id", "").strip()
    mode = request.GET.get("dialect_scope", "exact")
    if mode not in {"exact", "subtree"}:
        raise ValueError("dialect_scope 只能是 exact 或 subtree")
    if not code:
        return scope, False
    if not code.isdecimal():
        raise ValueError("dialect_id 须为地区编号")
    rows = Dialect.objects.all()
    if scope is not None:
        rows = rows.filter(pk__in=scope)
    node = public_object(rows, pk=int(code))
    selected = set(reading_subtree(node, scope) if mode == "subtree" else [node.pk])
    return (selected if scope is None else selected.intersection(scope)), True


def eligible_senses(scope, concept):
    if concept is not None:
        links = public_expression_links(scope).filter(
            concept=concept, relation_type=EntrySenseConcept.RelationType.EXACT
        )
        return EntrySense.objects.filter(pk__in=links.values("sense_id"))
    # Unlinked but already reviewed dictionary entries belong on the regional
    # overview too. A public draft alone must not increase a map count.
    source = SourceRecord.objects.filter(entry_id=OuterRef("pk"))
    entries = (
        public_entries(scope)
        .filter(status=Entry.Status.REVIEWED)
        .filter(Q(~Exists(source)) | Q(Exists(source.filter(edition__public=True))))
    )
    return EntrySense.objects.filter(
        entry__in=entries,
        status=EntrySense.Status.REVIEWED,
    )


def public_audio(scope):
    legacy = EvidenceLink.objects.filter(
        recording_id=OuterRef("pk"),
        relation_type__in=[
            EvidenceLink.RelationType.SUBMITTED,
            EvidenceLink.RelationType.SUPPORTS,
        ],
        evidence__source_type=EvidenceRecord.SourceType.LEGACY,
        evidence__source_metadata__system=SOURCE_SYSTEM,
        evidence__source_metadata__table="word_pronunciation",
        evidence__source_metadata__id=OuterRef("metadata__legacy__id"),
        evidence__source_metadata__visibility=True,
    )
    rows = (
        Recording.objects.filter(
            visibility=True,
            status=Recording.Status.PUBLISHED,
        )
        .filter(
            Q(publication_consent="public-display-v1")
            | (
                Q(
                    publication_consent="",
                    media__isnull=True,
                    metadata__legacy__system=SOURCE_SYSTEM,
                    metadata__legacy__table="word_pronunciation",
                )
                & Q(Exists(legacy))
            )
        )
        .filter(Q(media__isnull=False) | ~Q(audio_url=""))
    )
    if scope is not None:
        rows = rows.filter(usage_dialect_id__in=scope)
    return rows


def available_public_audio(scope):
    """Public clips with a plausible URL or available, non-quarantined media."""
    from django.db.models.functions import Length, Trim
    from files.models import MediaAsset

    # Managed submissions keep an empty inline blob. Only older, unmanaged
    # uploads play from RecordingMedia.content itself.
    return (
        public_audio(scope)
        .alias(inline_size=Length("media__content"), clip_url=Trim("audio_url"))
        .filter(
            (
                Q(media__isnull=True)
                & (
                    Q(clip_url__istartswith="https://")
                    | Q(clip_url__istartswith="http://")
                )
            )
            | Q(media__managed_asset__isnull=True, inline_size__gt=0)
            | Q(
                media__managed_asset__kind=MediaAsset.Kind.AUDIO,
                media__managed_asset__state__in=[
                    MediaAsset.State.ATTACHED,
                    MediaAsset.State.RETAINED,
                ],
                media__managed_asset__quarantined_at__isnull=True,
                media__managed_asset__object__purged_at__isnull=True,
                media__managed_asset__object__purge_pending_at__isnull=True,
                media__managed_asset__object__size__gt=0,
                media__managed_asset__object__content_type__startswith="audio/",
            )
        )
    )


def point_expressions(point, senses, entry_dialects, readings, clips, writings):
    """Never zip independent lists of dialects, entries, variants and clips."""
    rows = []
    for dialect in point["dialects"]:
        for entry_id in point["entry_ids"]:
            key = (entry_id, dialect["id"])
            if (
                dialect["id"] not in entry_dialects[entry_id]
                or entry_id not in writings
            ):
                continue
            variants = readings.get(key) or [
                {
                    "reading_type": "",
                    "register_annotation": None,
                    "ipa": "",
                    "pinyin": "",
                    "variant_id": None,
                }
            ]
            for sense_id in senses[entry_id]:
                matched = defaultdict(set)
                for recording_id, kind in clips.get((*key, sense_id), ()):
                    # A clip identifies an entry and possibly a stratum, never a
                    # variant ID. Keep same-stratum alternatives unpaired.
                    if kind in (
                        Recording.ReadingType.LITERARY,
                        Recording.ReadingType.COLLOQUIAL,
                    ):
                        candidates = [
                            i
                            for i, row in enumerate(variants)
                            if row["reading_type"] == kind
                        ]
                    else:
                        candidates = list(range(len(variants)))
                    if len(candidates) == 1:
                        matched[candidates[0]].add(recording_id)
                for index, variant in enumerate(variants):
                    recording_ids = sorted(matched[index])
                    rows.append(
                        {
                            **variant,
                            "entry_id": entry_id,
                            "sense_id": sense_id,
                            "dialect": dialect,
                            "writing": writings[entry_id][0],
                            "writings": writings[entry_id],
                            "recording_id": recording_ids[0] if recording_ids else None,
                            "recording_ids": recording_ids,
                        }
                    )
    return rows


def representative(places, dialect):
    """Pick a single existing public point, never a centroid or a recording address."""
    if len(places) == 1:
        return places[0]
    name = dialect["name"]
    matches = [
        p
        for p in places
        if name and p["name"] in {name, name + "街道", name + "镇", name + "乡"}
    ]
    pool = matches or places
    # A single documented city/district reference is preferable to
    # arbitrarily assigning a shared urban reading to one of its streets.
    area = [p for p in pool if p["level"] in ("city", "district")]
    if len(area) == 1:
        return area[0]
    lat = sum(p["latitude"] for p in pool) / len(pool)
    lon = sum(p["longitude"] for p in pool) / len(pool)
    return min(
        pool,
        key=lambda p: (
            (p["latitude"] - lat) ** 2 + (p["longitude"] - lon) ** 2,
            len(p["dialects"]),
            p["code"],
        ),
    )


def directory_points(scope, dialect_scope, layer, single):
    place_rows = places_in_scope(scope).filter(
        longitude__isnull=False, latitude__isnull=False
    )
    dialect_rows = Dialect.objects.select_related("parent__parent__parent")
    if scope is not None:
        dialect_rows = dialect_rows.filter(pk__in=scope)
    dialect_info = {
        dialect.pk: {
            "id": dialect.pk,
            "name": dialect.name,
            "qualified_code": dialect.qualified_code,
        }
        for dialect in dialect_rows
    }
    place_rows = place_rows.prefetch_related(
        Prefetch("dialects", queryset=dialect_rows)
    )
    points = {}
    by_dialect = defaultdict(list)
    for place in place_rows:
        dialects = [
            {
                "id": dialect.pk,
                "name": dialect.name,
                "qualified_code": dialect.qualified_code,
            }
            for dialect in place.dialects.all()
            if dialect_scope is None or dialect.pk in dialect_scope
        ]
        points[place.pk] = {
            **place_data(place),
            "dialects": dialects if layer == "dialect" else [],
            "kind": layer,
            "_entries": set(),
            "_recordings": set(),
            "_audio_dialects": set(),
        }
        for dialect in dialects:
            by_dialect[dialect["id"]].append(place.pk)
    if single:
        for dialect_id, choices in by_dialect.items():
            if len(choices) > 1:
                best = representative(
                    [points[idx] for idx in choices], dialect_info[dialect_id]
                )
                by_dialect[dialect_id] = [best["id"]]
        for pk, point in points.items():
            point["dialects"] = [
                row for row in point["dialects"] if pk in by_dialect[row["id"]]
            ]
    return points, by_dialect, dialect_info


def public_references(scope, dialect_scope):
    """Lightweight map for client-side comparison of already-public readings."""
    from guantou.geography import atlas_background

    points, _, _ = directory_points(scope, dialect_scope, "dialect", True)
    public = [
        {k: v for k, v in p.items() if not k.startswith("_")}
        for p in points.values()
        if p["dialects"]
    ]
    return JsonResponse({**atlas_background(), "points": public})


@require_safe
def atlas(request):
    layer = request.GET.get("layer", "dialect")
    if layer not in {"dialect", "recording"}:
        return JsonResponse({"detail": "layer 只能是 dialect 或 recording"}, status=400)
    scope = station_scope(request)
    try:
        dialect_scope, narrowed = selected_scope(request, scope)
    except ValueError as error:
        return JsonResponse({"detail": str(error)}, status=400)
    raw_concept = request.GET.get("concept", "").strip()
    if request.GET.get("reference") == "1":
        if layer != "dialect" or raw_concept:
            return JsonResponse({"detail": "代表点目录只支持口音图层"}, status=400)
        return public_references(scope, dialect_scope)
    if raw_concept and not raw_concept.isdecimal():
        return JsonResponse({"detail": "concept 须为概念编号"}, status=400)
    concept = (
        public_object(public_concepts(scope), pk=int(raw_concept))
        if raw_concept
        else None
    )
    senses = eligible_senses(scope, concept).order_by("entry_id", "sense_number", "id")
    matrix = concept is not None and layer == "dialect"
    by_sense = defaultdict(list)
    readings = defaultdict(list)
    clips = defaultdict(list)
    entry_sense_ids = {}
    entry_dialects = defaultdict(set)
    sense_ids = set()
    for entry_id, sense_id, dialect_id in senses.values_list(
        "entry_id", "id", "entry__usage_dialect_id"
    ):
        entry_sense_ids.setdefault(entry_id, sense_id)
        if matrix:
            by_sense[entry_id].append(sense_id)
        sense_ids.add(sense_id)
        if dialect_id is not None:
            entry_dialects[entry_id].add(dialect_id)
    entry_ids = set(entry_sense_ids)
    variants = PronunciationVariant.objects.filter(
        status__in=[
            PronunciationVariant.Status.REVIEWED,
            PronunciationVariant.Status.DISPUTED,
        ],
    )
    if scope is not None:
        variants = variants.filter(dialect_id__in=scope)
    # Small concept queries use their entry index. For the corpus overview a
    # large IN-list is slower than one scoped pass and membership in this
    # already-authorized ID set; no unselected variant contributes a count.
    if len(entry_ids) <= 500:
        variants = variants.filter(entry_id__in=entry_ids)
    if matrix:
        matrix_variants = list(
            variants.filter(entry_id__in=entry_ids)
            .order_by("pk")
            .only(
                "entry_id",
                "dialect_id",
                "ipa",
                "ipa_context",
                "reading_type",
                "plan_romanization",
                "plan_version",
                "plan_note",
                "base_romanization",
                "surface_romanization",
                "usage_note",
                "status",
            )
        )
        register_annotations = reading_register_annotations(matrix_variants)
        questionable = set(
            public_reading_records(scope)
            .filter(entry_id__in=entry_ids, literary_revision__questionable=True)
            .values_list("entry_id", flat=True)
        )
        for variant in matrix_variants:
            key = (variant.entry_id, variant.dialect_id)
            entry_dialects[variant.entry_id].add(variant.dialect_id)
            readings[key].append(
                {
                    "variant_id": variant.pk,
                    "ipa": variant.ipa,
                    "ipa_context": variant.ipa_context,
                    "plan_version": variant.plan_version,
                    "plan_note": public_note(display_plan_note(variant)),
                    "questionable": variant.entry_id in questionable,
                    "plan_romanization": variant.plan_romanization,
                    "base_romanization": variant.base_romanization,
                    "surface_romanization": variant.surface_romanization,
                    "shared_contour": has_shared_contour(variant),
                    "pinyin": (
                        variant.plan_romanization
                        if variant.plan_version
                        else (variant.surface_romanization or variant.base_romanization)
                    ),
                    "reading_type": variant.reading_type,
                    "register_annotation": register_annotations.get(variant.pk),
                    "status": variant.status,
                }
            )
    else:
        for pk, dialect_id in variants.values_list("entry_id", "dialect_id"):
            if pk in entry_ids:
                entry_dialects[pk].add(dialect_id)

    recordings = public_audio(scope)
    if dialect_scope is not None:
        recordings = recordings.filter(usage_dialect_id__in=dialect_scope)
    recording_rows = (
        None
        if concept is not None
        else list(
            recordings.order_by("pk").values_list(
                "pk", "usage_dialect_id", "recorded_place_id"
            )
        )
    )
    links = RecordingEntryLink.objects.filter(
        status=RecordingEntryLink.Status.ACCEPTED,
        is_current=True,
    ).filter(Q(sense__isnull=True) | Q(sense__entry_id=F("entry_id")))
    links = (
        links.filter(recording__in=recordings)
        if recording_rows is None
        else links.filter(recording_id__in=[row[0] for row in recording_rows])
    )
    if concept is not None:
        links = links.filter(entry_id__in=entry_ids)
        # An unspecific whole-word clip cannot prove which meaning of a
        # polysemous entry was spoken. Count only a matching sense or a truly
        # single-sense entry, not merely the one currently selected sense.
        polysemous = EntrySense.objects.filter(entry_id__in=entry_ids).values(
            "entry_id"
        )
        polysemous = (
            polysemous.annotate(total=Count("pk"))
            .filter(total__gt=1)
            .values("entry_id")
        )
        unsplit = set()
        unsplit_senses = set()
        for entry_id, sense_id, gloss in EntrySense.objects.filter(
            entry_id__in=entry_ids
        ).values_list("entry_id", "id", "gloss"):
            if len(parse_definition(gloss).senses) > 1:
                unsplit.add(entry_id)
                unsplit_senses.add(sense_id)
        links = links.filter(
            Q(sense_id__in=sense_ids - unsplit_senses)
            | (
                Q(sense__isnull=True)
                & ~Q(entry_id__in=polysemous)
                & ~Q(entry_id__in=unsplit)
            )
        )
    recording_entries = defaultdict(set)
    extra = (
        (
            "sense_id",
            "role",
            "recording__recording_type",
            "recording__metadata__submitted_reading_type",
        )
        if matrix
        else ()
    )
    link_rows = (
        links.values_list(
            "recording_id", "entry_id", "recording__usage_dialect_id", *extra
        )
        if recording_rows is None or recording_rows
        else ()
    )
    for recording_id, entry_id, dialect_id, *detail in link_rows:
        if entry_id in entry_ids:
            recording_entries[recording_id].add(entry_id)
            entry_dialects[entry_id].add(dialect_id)
            if matrix:
                sense_id, role, rec_type, kind = detail
                if role == RecordingEntryLink.Role.PRIMARY and rec_type in (
                    Recording.RecordingType.WORD,
                    Recording.RecordingType.PHRASE,
                ):
                    key = (entry_id, dialect_id, sense_id or entry_sense_ids[entry_id])
                    clips[key].append(
                        (
                            recording_id,
                            kind if rec_type == Recording.RecordingType.WORD else None,
                        )
                    )
    if concept is not None:
        recordings = recordings.filter(pk__in=recording_entries)
        recording_rows = recordings.order_by("pk").values_list(
            "pk", "usage_dialect_id", "recorded_place_id"
        )
    if narrowed:
        entry_ids = {
            pk for pk in entry_ids if entry_dialects[pk].intersection(dialect_scope)
        }

    points, by_dialect, dialect_info = directory_points(
        scope, dialect_scope, layer, matrix
    )
    if layer == "dialect":
        for entry_id in entry_ids:
            for dialect_id in entry_dialects[entry_id]:
                for place_id in by_dialect.get(dialect_id, ()):
                    points[place_id]["_entries"].add(entry_id)
    for recording_id, dialect_id, place_id in recording_rows:
        related = recording_entries[recording_id].intersection(entry_ids)
        destinations = (
            by_dialect.get(dialect_id, ()) if layer == "dialect" else [place_id]
        )
        for destination in destinations:
            if destination not in points:
                continue
            points[destination]["_recordings"].add(recording_id)
            points[destination]["_entries"].update(related)
            points[destination]["_audio_dialects"].add(dialect_id)
    # Feedback can decorate an existing match only. Never acquire a new
    # dictionary association, map location or extra point through a vote.
    community = defaultdict(set)
    if layer == "dialect" and points:
        from guantou.usage_signals import public_agreement, signal_totals

        displayed = {
            pk
            for point in points.values()
            for pk in (
                point["_entries"]
                if concept is not None
                else sorted(point["_entries"])[:3]
            )
        }
        for entry_id, area_id in public_agreement(
            signal_totals(scope, entry_ids=displayed)
        ).values_list("entry_id", "area_id"):
            destinations = by_dialect.get(area_id, ())
            if area_id in entry_dialects[entry_id] and len(destinations) == 1:
                community[destinations[0]].add(entry_id)

    placed = set()
    results = []
    summary_ids = set()
    recording_labels = {}
    for point in points.values():
        point_entries = sorted(point.pop("_entries"))
        point_recordings = sorted(point.pop("_recordings"))
        audio_dialects = point.pop("_audio_dialects")
        if layer == "recording":
            point["dialects"] = [
                dialect_info[pk] for pk in sorted(audio_dialects) if pk in dialect_info
            ]
        if not point_entries and not point_recordings:
            continue
        placed.update(point_entries)
        summary_ids.update(point_entries[:3])
        for pk in point_recordings[:3]:
            candidates = recording_entries[pk].intersection(entry_ids)
            if candidates:
                recording_labels[pk] = min(candidates)
                summary_ids.add(recording_labels[pk])
        point.update(
            entry_count=len(point_entries),
            recording_count=len(point_recordings),
            entry_ids=point_entries if concept is not None else point_entries[:3],
            recording_ids=(
                point_recordings if concept is not None else point_recordings[:3]
            ),
            _entry_summaries=point_entries[:3],
            _recording_summaries=point_recordings[:3],
        )
        if point["id"] in community:
            waiting = community[point["id"]].intersection(point["entry_ids"])
            for recording_id in point_recordings:
                waiting.difference_update(recording_entries[recording_id])
            if waiting:
                point["community_entry_ids"] = sorted(waiting)
        results.append(point)
    # Counts above use current reviewed claims. Fetch text only for the small
    # public summaries, never materialize every glossary in the overview.
    glosses = dict(
        EntrySense.objects.filter(
            pk__in=[entry_sense_ids[pk] for pk in summary_ids]
        ).values_list("entry_id", "gloss")
    )
    entries = {
        pk: {"id": pk, "writing": "", "gloss": glosses[pk]} for pk in summary_ids
    }
    point_writings = {}
    forms = (
        EntryWriting.objects.filter(is_current=True)
        .exclude(status=EntryWriting.Status.REJECTED)
        .select_related("writing")
    )
    words = (
        Entry.objects.filter(pk__in=placed if matrix else summary_ids)
        .only("pk")
        .prefetch_related(
            Prefetch("entry_writings", queryset=forms, to_attr="map_forms"),
            Prefetch(
                "dictionary_records", queryset=public_books(), to_attr="map_books"
            ),
            recording_prefetch(),
        )
    )
    for entry in words:
        texts = [
            row["text"]
            for row in ranked_writings(
                entry.map_forms, entry.map_books, entry.writing_votes
            )
        ]
        if texts and entry.pk in entries:
            entries[entry.pk]["writing"] = texts[0]
        if (
            matrix
            and texts
            and any(form.relation_type == "primary" for form in entry.map_forms)
        ):
            point_writings[entry.pk] = texts
    for point in results:
        if matrix:
            point["expressions"] = point_expressions(
                point, by_sense, entry_dialects, readings, clips, point_writings
            )
        point["entries"] = [entries[pk] for pk in point.pop("_entry_summaries")]
        point["recordings"] = [
            (
                {
                    "id": pk,
                    "label": entries[recording_labels[pk]]["writing"] or f"录音 {pk}",
                }
                if pk in recording_labels
                else {"id": pk, "label": f"录音 {pk}"}
            )
            for pk in point.pop("_recording_summaries")
        ]
    unplaced = sorted(entry_ids - placed)
    from guantou.geography import atlas_background

    return JsonResponse(
        {
            **atlas_background(),
            "points": results,
            "unplaced_entry_ids": unplaced if concept is not None else unplaced[:3],
            "unplaced_entry_count": len(unplaced),
        }
    )
