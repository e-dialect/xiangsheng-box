"""Public accent catalogue. No speaker, recording position or profile inputs."""

from collections import Counter
from functools import cache

from django.db.models import Count, Max, Min, Q
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from config.public_materials import read_material
from guantou.dialect_profiles_v2 import public_taxonomy_v2
from guantou.hinghwa_accents import accent_catalog, ROOT
from guantou.models import Dialect
from heritage.models import Reading
from .atlas import places_in_scope, public_audio
from .views import station_scope

_MATERIAL = read_material("character-sites.json", {})
CHARACTER_SITES = _MATERIAL.get("CHARACTER_SITES", {})


def visible_points(scope):
    nodes = Dialect.objects.filter(code="莆仙", parent__code="闽", parent__parent=None)
    root_id = nodes.values_list("pk", flat=True).first()
    if not root_id:
        return {}
    points = Dialect.objects.filter(
        Q(parent__parent_id=root_id) | Q(parent__parent__parent_id=root_id)
    )
    if scope is not None:
        points = points.filter(pk__in=scope)
    # These points are exactly two or three levels below the two-part root.
    # Project the path instead of materializing up to five full Dialect rows
    # (including aliases and external references) for every point.
    paths = points.values_list(
        "pk",
        "parent__parent__parent__parent__code",
        "parent__parent__parent__code",
        "parent__parent__code",
        "parent__code",
        "code",
    )
    return {
        ".".join(part for part in path if part is not None): pk for pk, *path in paths
    }


def restrict_groups(groups, points, slices):
    retained = []
    for group in groups:
        children = restrict_groups(group["children"], points, slices)
        if not children and group["key"] not in slices:
            continue
        group = {**group, "children": children}
        point = points.get(group["default_dialect"])
        group["default_dialect"] = point[0] if point else None
        retained.append(group)
    return retained


def available_places(catalog, points, scope):
    active = dict(places_in_scope(scope).values_list("code", "id"))
    places = []
    for item in catalog["places"]:
        if item["code"] not in active:
            continue
        areas = [
            {**area, "dialect_leaf": points[area["dialect_leaf"]][0]}
            for area in item["sub_areas"]
            if area["dialect_leaf"] in points
        ]
        default = item["default_dialect"]
        if default and default not in points and not areas:
            continue
        places.append(
            {
                **item,
                "id": active[item["code"]],
                "sub_areas": areas,
                "default_dialect": points[default][0] if default in points else None,
            }
        )
    return [
        place
        for place in places
        if place["default_dialect"]
        or place["sub_areas"]
        or any(
            other["full_name"].startswith(place["full_name"])
            and (other["default_dialect"] or other["sub_areas"])
            for other in places
        )
    ]


@cache
def load_phonology():
    return read_material("phonology.json", {"source": "", "points": [], "pairs": []})


def phonology_in_scope(points):
    data = load_phonology()
    samples = [
        {**sample, "code": points[sample["code"]][0]}
        for sample in data["points"]
        if sample["code"] in points
    ]
    keys = {sample["key"] for sample in samples}
    return {
        "source": data["source"],
        "points": samples,
        "pairs": [
            pair for pair in data["pairs"] if pair["a"] in keys and pair["b"] in keys
        ],
    }


@require_safe
def accents(request):
    scope = station_scope(request)
    installed = visible_points(None)
    catalog = accent_catalog()
    points = {}
    for row in catalog["dialects"]:
        canonical = row["code"]
        codes = (
            [canonical]
            if canonical in installed
            else [alias for alias in row["aliases"] if alias in installed]
        )
        if len(codes) == 1:
            actual = codes[0]
            if scope is None or installed[actual] in scope:
                points[canonical] = (actual, installed[actual])
    # Reuse the public counts query. Only media IDs are surfaced, and only
    # from the exact language point, independent of the collection location.
    audio = {
        dialect_id: (total, sorted({first, last}))
        for dialect_id, total, first, last in public_audio(
            {pk for _, pk in points.values()}
        )
        .order_by()
        .values("usage_dialect_id")
        .annotate(total=Count("pk"), first=Min("pk"), last=Max("pk"))
        .values_list("usage_dialect_id", "total", "first", "last")
    }
    counts = Counter()
    readings = Reading.objects.filter(locality__in=CHARACTER_SITES).exclude(ipa="")
    for locality, count in (
        readings.values("locality").annotate(n=Count("id")).values_list("locality", "n")
    ):
        counts[CHARACTER_SITES[locality]] += count
    taxonomy = {
        pk: public_taxonomy_v2(refs)
        for pk, refs in Dialect.objects.filter(
            pk__in={point_id for _, point_id in points.values()}
        ).values_list("pk", "external_refs")
    }
    rows = []
    for row in catalog["dialects"]:
        canonical = row["code"]
        point = points.get(canonical)
        if point is None:
            continue
        actual, pk = point
        rows.append(
            {
                **row,
                "id": pk,
                "code": actual,
                "aliases": [
                    code for code in [canonical, *row["aliases"]] if code != actual
                ],
                "reference_path": [actual, *row["reference_path"][1:]],
                "recording_count": audio[pk][0] if pk in audio else 0,
                "sample_recording_ids": audio[pk][1] if pk in audio else [],
                "character_count": counts[canonical],
                **({"taxonomy_v2": taxonomy[pk]} if taxonomy.get(pk) else {}),
            }
        )
    return JsonResponse(
        {
            "root": ROOT,
            "branches": restrict_groups(
                catalog["branches"], points, {row["slice_key"] for row in rows}
            ),
            "dialects": rows,
            "places": available_places(catalog, points, scope) if points else [],
            "phonology": phonology_in_scope(points),
        },
        json_dumps_params={"ensure_ascii": False, "separators": (",", ":")},
    )
