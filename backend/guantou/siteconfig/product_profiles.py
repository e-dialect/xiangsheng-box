import json

from django.conf import settings
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.text import Truncator

from config.product_origins import product_profile_origins
from guantou.dialect_codes import canonical_qualified_code
from guantou.models import (
    Collection,
    CollectionEntry,
    CollectionRecording,
    Entry,
    Recording,
)
from localtools.models import MaterialPack

from .models import ProductProfile, ProductProfileRevision
from .profile_layout import (
    HOME_SECTION_LABELS,
    default_enabled_tools,
    default_home_sections,
)
from .stations import root_for, station_query_scope

GENERAL_KEY = "general"
GENERAL_PROFILE = {
    "key": GENERAL_KEY,
    "name": "乡声集盒",
    "credit": "",
    "default_dialect": "",
    "local_tools_dialect": "",
    "home_sections": default_home_sections(),
    "enabled_tools": default_enabled_tools(),
    "featured": [],
    "version": None,
}
FEATURE_MODELS = {
    "entry": (Entry, "summary", "词条"),
    "recording": (Recording, "original_gloss", "乡音"),
    "collection": (Collection, "title", "集盒"),
}
MAX_FEATURED = 12


def active_profile(key):
    return (
        ProductProfile.objects.select_related("active_revision")
        .filter(
            pk=key,
            active_revision__profile_id=key,
            active_revision__first_published_at__isnull=False,
        )
        .first()
    )


def registered_request_profile(request):
    origins = product_profile_origins(settings.BOX_PRODUCT_PROFILE_ORIGINS)
    host_origin = f"{request.scheme}://{request.get_host().lower()}"
    # A cross-origin browser supplies Origin. Same-origin GETs may omit it.
    # These are selectors for public data, never a signal of authentication.
    origin = request.headers.get("Origin", host_origin)
    key = origins.get(origin)
    return (active_profile(key) if key else None), origins


def resolve_profile_request(request):
    profile, origins = registered_request_profile(request)
    # A registered station can serve its own H5 directly without a second
    # per-site origin mapping. Ignore client-supplied station hints here.
    pinned = getattr(request, "pinned_station_key", None)
    if pinned:
        profile = active_profile(pinned)
    if not profile:
        return profile_payload(active_profile(GENERAL_KEY)), []

    others = {other_key for other_key in origins.values() if other_key != profile.pk}
    others = ProductProfile.objects.select_related("active_revision").filter(
        pk__in=others
    )
    names = {
        item.pk: item.active_revision.name
        for item in others
        if item.active_revision
        and item.active_revision.profile_id == item.pk
        and item.active_revision.first_published_at
    }
    switches = {}
    for target_origin, target_key in origins.items():
        if target_key in names and target_key not in switches:
            switches[target_key] = {
                "key": target_key,
                "name": names[target_key],
                "origin": target_origin,
            }
    return profile_payload(profile), list(switches.values())


def resolve_dialect_code(code):
    return canonical_qualified_code(code)


def profile_root(key):
    # An editor's current request can be served by a different station.
    code = settings.BOX_STATION_ROOTS.get(key)
    if (code and not isinstance(code, str)) or (
        not code and key not in (GENERAL_KEY, "box")
    ):
        raise LookupError("缺少有效的地区站方言根")
    return root_for(key)


def profile_dialects(revision, root):
    root_code = root.qualified_code if root else ""
    dialects, errors = {}, {}
    for name in ("default_dialect", "local_tools_dialect"):
        code = getattr(revision, name)
        resolved = resolve_dialect_code(code)
        if code and not resolved:
            errors[name] = "找不到该方言限定码。"
        elif (
            resolved
            and root_code
            and not (resolved == root_code or resolved.startswith(root_code + "."))
        ):
            errors[name] = "请选择本站范围内的方言。"
            resolved = ""
        if root and not resolved:
            resolved = dialects.get("default_dialect", root_code)
        dialects[name] = resolved
    return dialects, errors


def visible_features(features, *, root):
    if not features:
        return []
    from lexicon.atlas import public_audio
    from lexicon.reader import reader_entries

    scope = root.descendant_ids() if root else None
    clips = public_audio(scope).exclude(metadata__has_key="demo_fixture_key")
    # The editor may be signed in through a different station. The public
    # reader captures the current scope for both entries and their recordings.
    with station_query_scope(scope):
        entries = reader_entries(scope).filter(
            Q(submission_media__isnull=True) | Q(submission_media__recording__in=clips)
        )
    collections = Collection.objects.filter(is_public=True)
    if scope is not None:
        # A shared collection has no dialect. A section is visible through its
        # entry. Only recordings outside a section can stand on their own.
        sections = CollectionEntry.objects.filter(
            collection_id=OuterRef("pk"), entry__in=entries
        )
        standalone = CollectionRecording.objects.filter(
            collection_id=OuterRef("pk"), section=None, recording__in=clips
        )
        collections = collections.filter(Exists(sections) | Exists(standalone))
    sources = {Entry: entries, Recording: clips, Collection: collections}
    found = {}
    for kind, (model, title_field, label) in FEATURE_MODELS.items():
        ids = [item["id"] for item in features if item["type"] == kind]
        if not ids:
            continue
        queryset = sources[model].filter(pk__in=ids)
        for pk, title in queryset.values_list("pk", title_field):
            title = Truncator(" ".join(title.split())).chars(100) if title else label
            found[kind, pk] = {"type": kind, "id": pk, "title": title or label}
    return [
        found[key] for item in features if (key := (item["type"], item["id"])) in found
    ]


def revision_payload(revision):
    try:
        root = profile_root(revision.profile_id)
    except LookupError:
        return GENERAL_PROFILE
    dialects, _ = profile_dialects(revision, root)
    return {
        "key": revision.profile_id,
        "name": revision.name,
        "credit": revision.credit,
        **dialects,
        "home_sections": revision.home_sections,
        "enabled_tools": revision.enabled_tools,
        "featured": visible_features(revision.featured, root=root),
        "version": revision.pk,
    }


def profile_payload(profile):
    return revision_payload(profile.active_revision) if profile else GENERAL_PROFILE


def valid_ordered_choices(value, choices):
    return (
        isinstance(value, list)
        and len(value) <= len(choices)
        and all(isinstance(item, str) and item in choices for item in value)
        and len(value) == len(set(value))
    )


def validate_profile_revision(revision):
    errors = {}
    if not valid_ordered_choices(revision.home_sections, HOME_SECTION_LABELS):
        errors["home_sections"] = "请选择已登记的栏目，每个栏目只能出现一次。"
    elif "featured" in revision.home_sections and any(
        key in revision.home_sections
        for key in ("entries", "recordings", "collections")
    ):
        errors["home_sections"] = "混合精选与按内容类别分列的精选只能选择一种。"
    if not valid_ordered_choices(revision.enabled_tools, MaterialPack.Kind.values):
        errors["enabled_tools"] = "请选择已登记的工具，每项工具只能出现一次。"
    try:
        root = profile_root(revision.profile_id)
    except LookupError:
        errors[NON_FIELD_ERRORS] = "请先为本站配置有效的方言根，再保存或发布。"
        raise ValidationError(errors)
    _, dialect_errors = profile_dialects(revision, root)
    errors.update(dialect_errors)
    features = revision.featured
    seen = set()
    if not isinstance(features, list) or len(features) > MAX_FEATURED:
        errors["featured"] = f"精选最多 {MAX_FEATURED} 条。"
    else:
        for item in features:
            if (
                not isinstance(item, dict)
                or item.keys() != {"type", "id"}
                or not isinstance(item["type"], str)
                or item["type"] not in FEATURE_MODELS
                or type(item["id"]) is not int
                or not 0 < item["id"] <= 2**53 - 1
                or (item["type"], item["id"]) in seen
            ):
                errors["featured"] = "精选必须为不重复的词条、录音或集盒及其编号。"
                break
            seen.add((item["type"], item["id"]))
        if "featured" not in errors and len(
            visible_features(features, root=root)
        ) != len(features):
            errors["featured"] = "精选中含有不存在、不公开或超出本站范围的内容。"
    if errors:
        raise ValidationError(errors)


PUBLIC_FIELDS = (
    "name",
    "credit",
    "default_dialect",
    "local_tools_dialect",
    "home_sections",
    "enabled_tools",
    "featured",
)


def _draft_fields(revision):
    return {name: getattr(revision, name) for name in PUBLIC_FIELDS}


def preview_confirmation(revision, payload):
    """Bind the rendered fields, including public titles, to this publication."""
    snapshot = {
        "station": revision.profile_id,
        "revision": revision.pk,
        "base": revision.base_version,
        "online": revision.profile.active_revision_id,
        "publication": revision.profile.publication_version,
        "historical": bool(revision.first_published_at),
        "fields": _draft_fields(revision),
        "display": payload,
    }
    return salted_hmac(
        "siteconfig.revision.preview",
        json.dumps(snapshot, sort_keys=True),
        algorithm="sha256",
    ).hexdigest()


@transaction.atomic
def publish_revision(revision, *, confirmation=None, restore=False):
    profile = ProductProfile.objects.select_for_update().get(pk=revision.profile_id)
    current = ProductProfileRevision.objects.select_for_update().get(
        pk=revision.pk, profile=profile
    )
    current.profile = profile
    if current.pk == profile.active_revision_id:
        return False
    if restore != bool(current.first_published_at) or (restore and not confirmation):
        raise ValidationError("请从历史版本预览页确认恢复。")
    if not restore and current.base_version != profile.publication_version:
        raise ValidationError("线上版本已更改，请核对后复制为新草稿。")
    if _draft_fields(revision) != _draft_fields(current):
        raise ValidationError("草稿已更改，请重新预览。")
    current.full_clean()
    # Internal callers supply their original draft object. The admin receives a
    # fresh object on POST, so it must additionally submit the preview receipt.
    if confirmation is not None and not constant_time_compare(
        confirmation, preview_confirmation(current, revision_payload(current))
    ):
        raise ValidationError("预览已失效，请重新核对后再确认。")
    if not current.first_published_at:
        current.first_published_at = timezone.now()
        current.save(update_fields=["first_published_at"])
    changed = ProductProfile.objects.filter(
        pk=profile.pk,
        publication_version=profile.publication_version,
        active_revision_id=profile.active_revision_id,
    ).update(active_revision=current, publication_version=F("publication_version") + 1)
    if not changed:
        raise ValidationError("线上版本已更改，请重新预览。")
    return True
