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
    for kind, queryset in queues.items():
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
