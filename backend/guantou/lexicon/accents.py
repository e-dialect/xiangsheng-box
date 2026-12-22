"""Public accent catalogue. No speaker, recording position or profile inputs."""

from collections import Counter
from functools import cache

from django.db.models import Count, Max, Min, Q
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from config.public_materials import read_material
from guantou.dialect_profiles_v2 import MACRO_ZONES, public_taxonomy_v2
from guantou.hinghwa_accents import accent_catalog, ROOT
from guantou.models import Dialect
from heritage.models import Reading
from .atlas import places_in_scope, public_audio
from .views import station_scope

_MATERIAL = read_material("character-sites.json", {})
CHARACTER_SITES = _MATERIAL.get("CHARACTER_SITES", {})


def point_paths():
    """Map material addresses to (current physical path, ID), before scope filtering."""
    root = Dialect.objects.filter(code="莆仙", parent__code="闽", parent__parent=None)
    root_id = root.values_list("pk", flat=True).first()
    if not root_id:
        return {}
    # Old points were two or three levels down. A converted site lives
    # *under* a microzone, even when it shares a name with the zone.
    paths = Dialect.objects.filter(
        Q(parent__parent_id=root_id)
        | Q(parent__parent__parent_id=root_id)
        | Q(
            parent__parent__parent__parent_id=root_id,
            parent__external_refs__taxonomy_v2__level="micro",
        )
    ).values_list(
        "pk",
        "parent__parent__parent__parent__parent__code",
        "parent__parent__parent__parent__code",
        "parent__parent__parent__code",
        "parent__parent__code",
        "parent__code",
        "code",
    )
    physical = {}
    migrated = {}
    for pk, *path in paths:
        actual = ".".join(part for part in path if part is not None)
        physical[actual] = (actual, pk)
        if path[0] is not None:
            migrated[pk] = (actual, pk)
    if not migrated:
        return physical
    # Only a converted point can be a new target, but every installed node
    # can make its historical address ambiguous. Match resolve_dialect before
    # applying the station's scope. A physical address always wins.
    owners = {}
    candidates = Dialect.objects.exclude(aliases=[]).values_list("pk", "aliases")
    for pk, aliases in candidates.iterator():
        if not isinstance(aliases, list):
            continue
        for alias in aliases:
            if not isinstance(alias, str) or not alias.startswith(ROOT + "."):
                continue
            if owners.setdefault(alias, pk) != pk:
                owners[alias] = None
    return {
        key: migrated[pk] for key, pk in owners.items() if pk in migrated
    } | physical


def visible_points(scope):
    return {
        code: pk
        for code, (_, pk) in point_paths().items()
        if scope is None or pk in scope
    }


def zone_directory(rows):
    """Build only the visible paths. A zone is never a default survey site."""
    groups = {}
    branches = []
    for row in rows:
        path = row["code"].split(".")
        if len(path) != 6:
            continue
        parent = ROOT
        ref = [ROOT]
        labels = []
        children = branches
        for name, suffix in zip(path[2:5], ("大片", "小片", "微片"), strict=True):
            parent += "." + name
            ref.append(parent)
            labels.append(name + suffix)
            if parent not in groups:
                group = {
                    "key": parent,
                    "label": labels[-1],
                    "dialect_code": parent,
                    "default_dialect": None,
                    "features": [],
                    "hint": "",
                    "children": [],
                }
                groups[parent] = group
                children.append(group)
            children = groups[parent]["children"]
        row["dialect_slice"] = " › ".join(labels)
        row["fallback_codes"] = ref[::-1]
        row["reference_path"] = [row["code"], *ref[::-1]]
    order = [short + "大片" for short, _ in MACRO_ZONES.values()]
    return sorted(
        branches,
        key=lambda b: order.index(b["label"]) if b["label"] in order else len(order),
    )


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
    installed = point_paths()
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
            actual, pk = installed[codes[0]]
            if scope is None or pk in scope:
                points[canonical] = (actual, pk)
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
    branches = zone_directory(rows)
    places = available_places(catalog, points, scope) if points else []
    if branches:
        labels = {
            row["code"]: row["dialect_slice"]
            for row in rows
            if row.get("dialect_slice")
        }
        for place in places:
            for area in place["sub_areas"]:
                if area["dialect_leaf"] in labels:
                    area["dialect_slice"] = labels[area["dialect_leaf"]]
    return JsonResponse(
        {
            "root": ROOT,
            "branches": branches
            or restrict_groups(
                catalog["branches"], points, {row["slice_key"] for row in rows}
            ),
            "dialects": rows,
            "places": places,
            "phonology": phonology_in_scope(points),
        },
        json_dumps_params={"ensure_ascii": False, "separators": (",", ":")},
    )
