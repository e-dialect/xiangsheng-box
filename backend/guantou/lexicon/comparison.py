"""Opt-in comparison of reviewed readings for one public concept."""

from contextlib import contextmanager

from django.http import JsonResponse
from django.db.models import Prefetch
from django.views.decorators.http import require_GET
from .credits import public_note

from guantou.models import (
    Concept,
    Dialect,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
)
from guantou.orthography import ranked_writings
from guantou.shared_serializers import DialectRefSerializer
from guantou.reading_scheme import display_plan_note, has_shared_contour
from siteconfig.stations import _scope

from .queries import public_concepts, public_expression_links


@contextmanager
def unscoped_public_query():
    """Temporarily query public records outside the current station subtree."""
    token = _scope.set(None)
    try:
        yield
    finally:
        _scope.reset(token)


def _reference(dialect):
    return DialectRefSerializer(dialect).data


def _current_region(request, concept):
    station_root_id = getattr(request, "station_root_id", None)
    if station_root_id:
        return Dialect.objects.filter(pk=station_root_id).first()
    profile = getattr(concept, "lexicon_profile", None)
    return profile.scope if profile else None


def _peer_regions(current_region):
    if current_region is None:
        return Dialect.objects.none()
    return Dialect.objects.filter(parent_id=current_region.parent_id).exclude(
        pk=current_region.pk
    )


def _public_exact_links(concept):
    with unscoped_public_query():
        return list(
            public_expression_links(None)
            .filter(
                concept_id=concept.pk,
                relation_type=EntrySenseConcept.RelationType.EXACT,
            )
            .values_list("sense__entry_id", flat=True)
            .distinct()
        )


def _variants_for_regions(entry_ids, regions):
    # This comparison projects reviewed reading variants only. It does not
    # expose recording rows or audio URLs, including controlled media assets.
    dialect_ids = {
        dialect_id for region in regions for dialect_id in region.descendant_ids()
    }
    if not entry_ids or not dialect_ids:
        return []
    writings = (
        EntryWriting.objects.filter(
            is_current=True,
            status=EntryWriting.Status.REVIEWED,
        )
        .select_related("writing")
        .order_by("relation_type", "id")
    )
    return list(
        PronunciationVariant.objects.filter(
            entry_id__in=entry_ids,
            dialect_id__in=dialect_ids,
            status=PronunciationVariant.Status.REVIEWED,
        )
        .select_related("entry", "dialect__parent__parent__parent")
        .prefetch_related(
            Prefetch(
                "entry__entry_writings", queryset=writings, to_attr="public_writings"
            )
        )
        .order_by("dialect_id", "entry_id", "reading_type", "id")
    )


def _region_data(region, variants):
    descendant_ids = set(region.descendant_ids())
    count = sum(variant.dialect_id in descendant_ids for variant in variants)
    return {"region": _reference(region), "reading_count": count}


def _dialect_groups(variants, allowed_dialect_ids):
    groups = {}
    for variant in variants:
        if variant.dialect_id not in allowed_dialect_ids:
            continue
        dialect = variant.dialect
        group = groups.setdefault(
            dialect.pk,
            {"dialect": _reference(dialect), "readings": []},
        )
        writings = [
            row["text"] for row in ranked_writings(variant.entry.public_writings)
        ]
        group["readings"].append(
            {
                "writing": writings[0] if writings else "",
                "writings": writings,
                "ipa": variant.ipa,
                "romanization": variant.surface_romanization
                or variant.base_romanization,
                "base_romanization": variant.base_romanization,
                "surface_romanization": variant.surface_romanization,
                "shared_contour": has_shared_contour(variant),
                "plan_version": variant.plan_version,
                "plan_romanization": variant.plan_romanization,
                "plan_note": public_note(display_plan_note(variant)),
                "ipa_context": variant.ipa_context,
                "reading_type": variant.get_reading_type_display(),
                "usage_note": public_note(variant.display_note),
            }
        )
    return list(groups.values())


@require_GET
def compare_concept(request, pk):
    """Return other peer-region readings only after an explicit compare request."""
    scope = getattr(request, "station_scope_ids", None)
    concept = public_concepts(scope).filter(pk=pk).first()
    if concept is None:
        return JsonResponse({"detail": "概念不存在"}, status=404)

    current_region = _current_region(request, concept)
    if current_region is None:
        return JsonResponse({"detail": "当前地区暂不支持跨地区对照"}, status=404)
    peer_regions = list(_peer_regions(current_region).order_by("sort_order", "id"))
    entry_ids = _public_exact_links(concept)
    variants = _variants_for_regions(entry_ids, peer_regions)
    available_regions = [
        region
        for region in peer_regions
        if any(variant.dialect_id in region.descendant_ids() for variant in variants)
    ]
    region_data = [_region_data(region, variants) for region in available_regions]

    selected_code = request.GET.get("region", "").strip()
    selected_region = None
    dialects = []
    if selected_code:
        selected_region = next(
            (
                region
                for region in available_regions
                if region.qualified_code == selected_code
            ),
            None,
        )
        if selected_region is None:
            return JsonResponse({"detail": "该地区暂无可对照的公开读音"}, status=404)
        allowed_dialect_ids = set(selected_region.descendant_ids())
        dialects = _dialect_groups(variants, allowed_dialect_ids)

    return JsonResponse(
        {
            "concept": {"id": concept.pk, "label": concept.label},
            "regions": region_data,
            "selected_region": (
                selected_region.qualified_code if selected_region else None
            ),
            "dialects": dialects,
        }
    )
