"""Keyset pagination across the already-authorized curation querysets."""

from datetime import datetime

from django.core import signing
from django.db.models import Q
from utils.exceptions.types.bad_request import BadRequestException


def _cursor_salt(request, lexical, regions, kind):
    # Bind the position to the current effective scope, including lexical tasks
    # that depend on the station independently of the regional grant.
    scope = (
        request.user.pk,
        request.user.is_superuser,
        getattr(request, "station_key", None),
        getattr(request, "station_root_id", None),
        (
            sorted(request.station_scope_ids)
            if getattr(request, "station_scope_ids", None) is not None
            else None
        ),
        lexical,
        sorted(regions) if regions is not None else None,
        kind,
        request.query_params.get("dialect_prefix", ""),
        request.query_params.get("status", ""),
    )
    return f"curation.tasks.v1:{scope!r}"


def task_page(request, queues, lexical, regions, kind_filter, limit):
    salt = _cursor_salt(request, lexical, regions, kind_filter)
    cursor = request.query_params.get("cursor")
    if cursor:
        try:
            timestamp, last_kind, last_id = signing.loads(cursor, salt=salt)
            created = datetime.fromisoformat(timestamp)
        except (signing.BadSignature, TypeError, ValueError) as error:
            raise BadRequestException("待办游标失效，请重新加载") from error

    # The UID is (kind, pk), not a concatenated string where 10 precedes 2.
    # Seek in each table before slicing. No COUNT or offset, even if a row
    # on the previous page has since left the queue.
    rows = []
    for kind, queryset in filtered_tasks(request, queues):
        if kind_filter and kind_filter != kind:
            continue
        if cursor:
            earlier = Q(created_at__lt=created)
            if kind < last_kind:
                earlier |= Q(created_at=created)
            elif kind == last_kind:
                earlier |= Q(created_at=created, pk__lt=last_id)
            queryset = queryset.filter(earlier)
        for item in queryset.order_by("-created_at", "-pk")[: limit + 1]:
            rows.append((item.created_at, kind, item.pk, item))
    rows.sort(key=lambda row: row[:3], reverse=True)
    next_cursor = None
    if len(rows) > limit:
        created, kind, pk, _ = rows[limit - 1]
        next_cursor = signing.dumps((created.isoformat(), kind, pk), salt=salt)
    return [(kind, item) for _, kind, _, item in rows[:limit]], next_cursor


def filtered_tasks(request, queues):
    """Narrow already authorized rows before seeking or slicing any queue."""
    from .dialect_codes import resolve_dialect

    state = request.query_params.get("status", "")
    if state not in ("", "draft", "disputed"):
        raise BadRequestException("待办状态只能是 draft 或 disputed")
    prefix = request.query_params.get("dialect_prefix", "")
    ids = None
    if prefix:
        node = resolve_dialect(prefix)
        # No existence signal or broader fallback for unrecognized paths.
        ids = node.descendant_ids() if node and node.qualified_code == prefix else []
    fields = {
        "entry": "usage_dialect_id",
        "legacy_candidate": "primary_entry__usage_dialect_id",
        "sense": "entry__usage_dialect_id",
        "recording": "usage_dialect_id",
        "pronunciation": "dialect_id",
        "recording_link": "recording__usage_dialect_id",
    }
    for kind, rows in queues.items():
        if ids is not None:
            field = fields.get(kind)
            rows = rows.filter(**{field + "__in": ids}) if field else rows.none()
        if state == "draft":
            rows = rows.exclude(status="disputed")
        elif state:
            rows = rows.filter(status=state)
        yield kind, rows


def task_labels(rows):
    """Resolve titles and parent paths for just the visible, merged page."""
    from .models import Dialect, EntryWriting

    entries = {}
    dialects = []
    for kind, obj in rows:
        if kind == "legacy_candidate":
            if obj.primary_entry and obj.primary_entry.usage_dialect:
                dialects.append(obj.primary_entry.usage_dialect)
            continue
        if kind == "entry":
            entries[obj.pk] = obj
        elif kind in ("pronunciation", "recording_link", "sense"):
            entries[obj.entry_id] = obj.entry
        if kind == "pronunciation":
            dialect = obj.dialect
        elif kind == "sense":
            dialect = obj.entry.usage_dialect
        elif kind == "recording_link":
            dialect = obj.recording.usage_dialect
        else:
            dialect = obj.usage_dialect
        if dialect:
            dialects.append(dialect)

    # Share ancestors for repeated regions. One query per level even if a
    # dialect is deeper than the common five levels.
    known = {row.pk: row for row in dialects}
    while dialects:
        missing = {row.parent_id for row in dialects if row.parent_id} - known.keys()
        parents = Dialect.objects.only("pk", "parent", "code", "name").in_bulk(missing)
        known.update(parents)
        for row in dialects:
            if row.parent_id in known:
                row.parent = known[row.parent_id]
        dialects = list(parents.values())

    titles = {}
    primary = (
        EntryWriting.objects.filter(
            entry_id__in=entries,
            relation_type=EntryWriting.RelationType.PRIMARY,
            is_current=True,
        )
        .exclude(status="rejected")
        .order_by("pk")
        .values_list("entry_id", "writing__text")
    )
    for pk, text in primary:
        titles.setdefault(pk, text)
    writings = titles.copy()
    for pk, entry in entries.items():
        titles.setdefault(pk, entry.summary or f"词条 {pk}")
    return titles, writings


def pronunciation_sources(request, rows):
    return _pronunciation_sources(getattr(request, "station_scope_ids", None), rows)


def _pronunciation_sources(scope, rows):
    """Only public, station-scoped attributions with direct evidence for this reading."""
    from django.db.models import Exists, F, OuterRef
    from lexicon.reading_examples import public_reading_records
    from lexicon.sources import LITERARY
    from lexicon.literary_revision import LABELS
    from lexicon.credits import public_record
    from lexicon.queries import public_records

    ids = [obj.pk for kind, obj in rows if kind == "pronunciation"]
    if not ids:
        return {}
    sources = {}
    proof = "evidence__claim_links__pronunciation_variant"
    literary = public_reading_records(scope).filter(pk=OuterRef("pk"))
    records = (
        public_records(scope, with_credit=True)
        .filter(~Q(edition__source=LITERARY) | Exists(literary))
        .filter(**{proof + "_id__in": ids, proof + "__entry_id": F("entry_id")})
        .annotate(
            reading_id=F(proof + "_id"),
            link_id=F("evidence__claim_links__pk"),
            link_relation=F("evidence__claim_links__relation_type"),
            revision_flags=F("literary_revision__flags"),
            questionable=F("literary_revision__questionable"),
        )
        .select_related(None)
        .select_related("edition")
        .only("edition", "locator")
    )
    for record in records:
        title = public_record(record)["title"]
        titles, reasons, proofs = sources.setdefault(
            record.reading_id, (set(), set(), set())
        )
        labels = ()
        if record.edition.source == LITERARY and record.questionable:
            labels = tuple(
                sorted(
                    LABELS[key]
                    for key in record.revision_flags
                    if key in LABELS and key != "乙2"
                )
            )
        titles.add(title)
        reasons.update(labels)
        # Keep source/edition/link identity in the opaque revision even when
        # two direct proofs share the same byline or display anonymously.
        proofs.add(
            (
                record.pk,
                record.edition_id,
                record.link_id,
                record.link_relation,
                title,
                labels,
            )
        )
    return sources


def reading_task(variant, label, sources, station_root_id):
    plan = variant.plan_romanization.strip()
    original = variant.surface_romanization or variant.base_romanization
    title = label + (f" · {_register(variant)}" if _register(variant) else "")
    if plan:
        title += f" · 方案转写 {plan}"
    details = []
    titles, reasons, _ = sources or ((), (), ())
    if titles:
        details.append("来源：" + "、".join(sorted(titles)))
    if original:
        details.append("原标音 " + original)
    details.append("IPA " + variant.ipa if variant.ipa else "未标 IPA")
    details.append("适用范围 " + variant.dialect.qualified_code)
    if variant.dialect_id == station_root_id:
        details.append("未细分口音")
    if reasons:
        details.extend(sorted(reasons))
    elif variant.status == "disputed":
        details.append("有分歧，请复核原标音和适用范围")
    else:
        details.append("待核对标音和适用范围")
    return title, " · ".join(details)


def _reading_signature(item):
    return (
        item.plan_romanization.strip(),
        (item.surface_romanization or item.base_romanization).strip(),
        item.ipa.strip(),
        item.reading_type,
        item.ipa_context,
    )


def _register(item):
    return item.get_reading_type_display() if item.reading_type != "general" else ""


def _reading_evidence(readings, scope, *, lock=False):
    """Load the exact same candidate set and eligible clip on GET and decision."""
    from collections import defaultdict
    from django.db.models import Exists, OuterRef
    from lexicon.queries import public_entries
    from .models import PronunciationVariant
    from .orthography import recording_votes

    pairs = {(item.entry_id, item.dialect_id) for item in readings}
    entries, regions = zip(*pairs)
    variants = defaultdict(list)
    peers = PronunciationVariant.objects.filter(
        entry_id__in=entries, dialect_id__in=regions
    ).order_by("pk")
    if lock:
        # Parent and recordings already locked in withdrawal order. Include
        # currently rejected peers in the lock, not in the actual evidence.
        from .models import RecordingEntryLink

        peers = peers.select_for_update()
        list(
            RecordingEntryLink.objects.select_for_update(of=("self",))
            .filter(entry_id__in=entries, recording__usage_dialect_id__in=regions)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
    else:
        peers = peers.exclude(status="rejected")
    for item in peers:
        key = (item.entry_id, item.dialect_id)
        if key in pairs and item.status in ("draft", "reviewed", "disputed"):
            variants[key].append(item)

    # Accepted primary word links prove word and place, not which competing
    # pronunciation the speaker used. Never attach a clip to competing readings.
    clips = {}
    for entry_id, dialect_id, recording_id, register, *reference in (
        recording_votes()
        .filter(
            Exists(public_entries(scope).filter(pk=OuterRef("entry_id"))),
            entry_id__in=entries,
            recording__usage_dialect_id__in=regions,
        )
        .order_by("recording_id")
        .values_list(
            "entry_id",
            "recording__usage_dialect_id",
            "recording_id",
            "recording__metadata__submitted_reading_type",
            "pk",
            "sense_id",
            "recording__updated_at",
            "recording__media_id",
            "recording__audio_url",
            "recording__publication_consent",
        )
    ):
        candidates = variants.get((entry_id, dialect_id), ())
        if len(candidates) == 1 and (
            not register
            or register == "unknown"
            or register == candidates[0].reading_type
        ):
            clips.setdefault(candidates[0].pk, (recording_id, register, *reference))
    return variants, clips


def _reading_revision(item, peers, clip, sources):
    """Opaque token: no reference URLs, hidden metadata or peer IDs in the response."""
    from django.utils.crypto import salted_hmac

    def stamp(row):
        return row.pk, row.updated_at, row.status, _reading_signature(row)

    snapshot = (
        item.entry_id,
        item.dialect_id,
        stamp(item),
        tuple(stamp(peer) for peer in peers),
        clip,
        tuple(sorted(sources[2])) if sources else (),
    )
    return salted_hmac(
        "curation.reading.v2", repr(snapshot), algorithm="sha256"
    ).hexdigest()


def locked_reading_revision(item, scope):
    from lexicon.models import DictionaryEdition, SourceRecord
    from .models import EvidenceLink

    # The action already holds the entry and target locks. Match the
    # suggestion decision's source-record then edition order. In particular
    # a simultaneous edition withdrawal must finish before re-projection or
    # wait for this decision, not silently change the card mid-decision.
    edition_ids = list(
        SourceRecord.objects.select_for_update()
        .filter(entry_id=item.entry_id)
        .order_by("pk")
        .values_list("edition_id", flat=True)
    )
    list(
        DictionaryEdition.objects.select_for_update()
        .filter(pk__in=edition_ids)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    list(
        EvidenceLink.objects.select_for_update()
        .filter(pronunciation_variant_id=item.pk)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    variants, clips = _reading_evidence([item], scope, lock=True)
    sources = _pronunciation_sources(scope, [("pronunciation", item)])
    return _reading_revision(
        item,
        variants[item.entry_id, item.dialect_id],
        clips.get(item.pk),
        sources.get(item.pk),
    )


def _reading_details(rows, scope, root_id, sources):
    """Compare only authorized (entry, dialect) pairs; never infer a dispute from a difference."""
    readings = [item for kind, item in rows if kind == "pronunciation"]
    if not readings:
        return {}
    variants, clips = _reading_evidence(readings, scope)
    results = {}
    for item in readings:
        key = (item.entry_id, item.dialect_id)
        signature = _reading_signature(item)
        alternatives = []
        for other in variants[key]:
            other_signature = _reading_signature(other)
            if signature == other_signature:
                continue
            plan, raw, ipa = other_signature[:3]
            if not any((plan, raw, ipa)):
                continue
            label = " · ".join(
                filter(
                    None,
                    [
                        other.get_status_display(),
                        _register(other),
                        plan or raw,
                        f"IPA {ipa}" if ipa else "",
                        other.get_ipa_context_display(),
                    ],
                )
            )
            if label not in alternatives:
                alternatives.append(label)
            if len(alternatives) >= 5:
                break
        titles, reasons, _ = sources.get(item.pk, ((), (), ()))
        results[item.pk] = {
            "plan": signature[0],
            "original": signature[1],
            "ipa": signature[2],
            "context": item.get_ipa_context_display(),
            "register": _register(item),
            "unspecified": item.dialect_id == root_id or not item.dialect.parent_id,
            "alternatives": alternatives,
            "sources": sorted(titles),
            "reasons": sorted(reasons),
            "recording_id": clips[item.pk][0] if item.pk in clips else None,
            "revision": _reading_revision(
                item, variants[key], clips.get(item.pk), sources.get(item.pk)
            ),
        }
    return results


def task_reviews(request, rows, writings, sources):
    """Page-local objects for status review, distinct from proposed content changes."""
    from collections import defaultdict
    from lexicon.credits import public_note, public_record
    from lexicon.queries import public_records, public_senses

    scope = getattr(request, "station_scope_ids", None)
    tasks = [
        (kind, item, item if kind == "entry" else item.entry)
        for kind, item in rows
        if kind in ("pronunciation", "entry", "sense")
    ]
    if not tasks:
        return {}
    entries = {entry.pk for _, _, entry in tasks}
    credits = defaultdict(set)
    for record in (
        public_records(scope, with_credit=True)
        .filter(entry_id__in=entries)
        .select_related(None)
        .select_related("edition")
        .only("edition", "locator", "entry_id")
    ):
        credits[record.entry_id].add(public_record(record)["title"])

    senses = defaultdict(list)
    for sense in (
        public_senses(scope).filter(entry_id__in=entries).order_by("sense_number", "pk")
    ):
        senses[sense.entry_id].append(sense)

    readings = _reading_details(
        rows, scope, getattr(request, "station_root_id", None), sources
    )
    reviews = {}
    for kind, item, entry in tasks:
        selected = (
            [item]
            if kind == "sense"
            else [
                sense
                for sense in senses[entry.pk]
                if not sense.bound_pronunciation_id
                or (kind == "pronunciation" and sense.bound_pronunciation_id == item.pk)
            ]
        )
        gloss = item.gloss if kind == "sense" else entry.summary
        if not gloss and selected:
            gloss = selected[0].gloss
        examples = [
            public_note(text)
            for sense in selected
            if isinstance(sense.examples, list)
            for text in sense.examples
            if isinstance(text, str) and text.strip()
        ]
        review = {
            "entry_id": entry.pk,
            "writing": writings.get(entry.pk, ""),
            "gloss": public_note(gloss),
            "status": item.status,
            "examples": examples[:3],
            "entry_sources": sorted(credits[entry.pk]),
        }
        if kind == "pronunciation":
            review.update(readings[item.pk])
        reviews[kind, item.pk] = review
    return reviews
