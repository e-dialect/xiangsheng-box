"""Station-filtered reference data. Directory lookups never join recordings."""

from django.db.models import Exists, F, OuterRef, Prefetch, Q
from rest_framework import serializers

from .models import AdministrativePlace, Dialect, LocalPlace


def mapped_places(rows, scope, dialect_id=None):
    dialects = Dialect.objects.only("pk").order_by("pk")
    if scope is not None:
        dialects = dialects.filter(pk__in=scope)
    if dialect_id:
        if scope is not None and dialect_id not in scope:
            return rows.none()
        rows = rows.filter(dialects__pk=dialect_id)
    return rows.prefetch_related(
        Prefetch("dialects", queryset=dialects, to_attr="public_dialects")
    )


def mapping_data(place):
    return {
        "dialect_ids": [d.pk for d in place.public_dialects],
        "administrative_code": place.administrative_code,
        "administrative_source": place.administrative_source,
        "administrative_source_version": place.administrative_source_version,
    }


def active_local_places(scope):
    rows = LocalPlace.objects.filter(
        town__level=AdministrativePlace.Level.TOWN,
        town__is_active=True,
        town__coverage__isnull=False,
        is_active=True,
    ).filter(
        Q(parent=None)
        | Q(parent__town_id=F("town_id"), parent__is_active=True, parent__parent=None)
    )
    if scope is not None:
        rows = rows.filter(town__coverage_id__in=scope)
    return rows.select_related("town", "parent")


def local_place_label(place):
    return {
        "id": place.pk,
        "name": place.name,
        "level": place.level,
        "full_name": place.full_name,
    }


def query_id(params, key):
    if key not in params:
        return None
    value = params[key]
    if (
        len(params.getlist(key)) != 1
        or not value.isascii()
        or not value.isdigit()
        or len(value) > 18
        or int(value) < 1
    ):
        raise ValueError(f"{key} 须为有效编号")
    return int(value)


def local_directory(request):
    scope = getattr(request, "station_scope_ids", None)
    try:
        town_id = query_id(request.query_params, "town_id")
        parent_id = query_id(request.query_params, "parent_id")
        dialect_id = query_id(request.query_params, "dialect_id")
    except ValueError as exc:
        raise serializers.ValidationError(str(exc)) from None
    query = request.query_params.get("q", "").strip()
    if "q" in request.query_params and (
        len(request.query_params.getlist("q")) != 1 or not 2 <= len(query) <= 80
    ):
        raise serializers.ValidationError("村社地名须为 2 至 80 个字。")
    if not query and town_id is None and (parent_id or dialect_id is None):
        raise serializers.ValidationError("请选择乡镇或口音，或输入村社地名。")
    rows = active_local_places(scope)
    if town_id:
        rows = rows.filter(town_id=town_id)
    if parent_id or (town_id and not query):
        rows = rows.filter(parent_id=parent_id)
    if query:
        rows = rows.filter(name__icontains=query)
    rows = mapped_places(rows, scope, dialect_id).annotate(
        has_children=Exists(
            LocalPlace.objects.filter(
                parent_id=OuterRef("pk"), town_id=OuterRef("town_id"), is_active=True
            )
        )
    )
    if query:
        rows = rows.order_by("town__full_name", "name", "pk")[:40]
    return [
        {
            **local_place_label(row),
            "town_id": row.town_id,
            "town_code": row.town.code,
            "parent_id": row.parent_id,
            "has_children": row.has_children,
            "dialect_ids": [d.pk for d in row.public_dialects],
            "statistical_code": row.statistical_code,
            "source": row.source,
            "source_version": row.source_version,
        }
        for row in rows
    ]
