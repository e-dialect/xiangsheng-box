"""Expand a public phonological filter while preserving physical ownership."""

from .dialect_profiles_v2 import public_taxonomy_v2
from .hinghwa_accents import ROOT
from .models import Dialect


def reading_zone(node):
    refs = node.external_refs
    if not isinstance(refs, dict) or not refs.get("puxian_v2_zone"):
        return None
    tag = public_taxonomy_v2(refs)
    level = tag.get("level")
    if not level or refs["puxian_v2_zone"] != tag.get(level + "_code"):
        return None
    path = ROOT
    for part in ("macro", "sub", "micro"):
        path += "." + tag.get(part + "_2char", "")
        if part == level:
            break
    return (level, tag[level + "_code"]) if node.qualified_code == path else None


def reading_subtree(node, station=None):
    """Read filter only. Grants, edits, station boundaries and exact queries use real IDs."""
    if station is not None and node.pk not in station:
        return []
    ids = node.descendant_ids()
    zone = reading_zone(node)
    if zone:
        level, code = zone
        candidates = (
            Dialect.objects.filter(
                **{f"external_refs__taxonomy_v2__{level}_code": code}
            )
            .exclude(pk__in=ids)
            .select_related("parent__parent__parent__parent")
        )
        # Administrative towns with multiple accents can have children in
        # different zones. Include each assigned point only, never its subtree.
        for item in candidates:
            if item.external_refs.get("puxian_v2_zone"):
                continue
            if item.qualified_code.startswith(ROOT + "."):
                ids.append(item.pk)
    return ids if station is None else [pk for pk in ids if pk in station]


def reading_caption(node):
    if not node:
        return ""
    tag = public_taxonomy_v2(node.external_refs)
    if not tag.get("macro_2char") and node.parent_id:
        tag = public_taxonomy_v2(node.parent.external_refs)
    if tag.get("macro_2char") and tag.get("sub_2char"):
        return f"{tag['macro_2char']} · {tag['sub_2char']}"
    return ""
