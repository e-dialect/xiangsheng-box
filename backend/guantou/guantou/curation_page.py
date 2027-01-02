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
        elif kind in ("pronunciation", "recording_link"):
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
    primary = EntryWriting.objects.filter(
        entry_id__in=entries,
        relation_type=EntryWriting.RelationType.PRIMARY,
        is_current=True,
    ).values_list("entry_id", "writing__text")
    for pk, text in primary:
        titles.setdefault(pk, text)
    for pk, entry in entries.items():
        titles.setdefault(pk, entry.summary or f"词条 {pk}")
    return titles


def pronunciation_sources(request, rows):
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
    scope = getattr(request, "station_scope_ids", None)
    literary = public_reading_records(scope).filter(pk=OuterRef("pk"))
    records = (
        public_records(scope, with_credit=True)
        .filter(~Q(edition__source=LITERARY) | Exists(literary))
        .filter(**{proof + "_id__in": ids, proof + "__entry_id": F("entry_id")})
        .annotate(
            reading_id=F(proof + "_id"),
            revision_flags=F("literary_revision__flags"),
            questionable=F("literary_revision__questionable"),
        )
        .select_related(None)
        .select_related("edition")
        .only("edition", "locator")
    )
    for record in records:
        title = public_record(record)["title"]
        titles, reasons = sources.setdefault(record.reading_id, (set(), set()))
        titles.add(title)
        if record.edition.source == LITERARY and record.questionable:
            reasons.update(
                LABELS[key]
                for key in record.revision_flags
                if key in LABELS and key != "乙2"
            )
    return sources


def reading_task(variant, label, sources, station_root_id):
    plan = variant.plan_romanization.strip()
    original = variant.surface_romanization or variant.base_romanization
    title = f"{label} · {variant.get_reading_type_display()}"
    if plan:
        title += f" · 方案转写 {plan}"
    details = []
    titles, reasons = sources or ((), ())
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
