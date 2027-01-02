"""Django session entry points into the existing audited curation workflow."""

from hashlib import sha256
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import OperationalError, transaction
from django.db.models import OuterRef, Subquery
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from django.utils.crypto import salted_hmac
from rest_framework import serializers

from config.product_origins import product_profile_origins
from siteconfig.capabilities import resolved_remote_capabilities
from siteconfig.models import SiteSettings
from .models import (
    Entry,
    EntryWriting,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    RecordingMedia,
    UsageSignalGroup,
)
from .review_transactions import sqlite_write_conflict
from .v2_governance import perform_curation_action
from .sense_suggestions import cards
from utils.exceptions.types.conflict import ConflictException
from .v2_serializers import CurationActionRequestSerializer

QUEUE = "admin:guantou_curation_workbench"
TONE = "admin:guantou_pronunciationvariant_tone_plan"


def queue_access(request):
    if not admin.site.has_permission(request):
        return {}, set()
    capabilities = (
        SiteSettings.objects.filter(pk=1)
        .values_list("remote_capabilities", flat=True)
        .first()
    )
    if not resolved_remote_capabilities(capabilities)["curation_workbench"]:
        return {}, set()

    from .v2_views import curation_scope

    lexical, regions = curation_scope(request)
    kinds = {}
    if regions is None or regions:
        kinds.update(
            recording="录音", pronunciation="地区读音", recording_link="录音与词条"
        )
    if lexical:
        kinds.update(entry="词条", sense="义项", legacy_candidate="词条整理建议")
    return kinds, regions


def admin_links(request, available_apps=None, *, count_disputes=False):
    """Relative links only, for the current signed-in user, never a public profile."""
    if getattr(
        request, "station_platform", "h5"
    ) != "h5" or not admin.site.has_permission(request):
        return []
    kinds, _ = queue_access(request)
    if not kinds:
        if available_apps is None:
            available_apps = admin.site.get_app_list(request)
        if not available_apps:
            return []
    links = [{"label": "管理首页", "path": reverse("admin:index")}]
    if kinds:
        links.append({"label": "后台整理工作台", "path": reverse(QUEUE)})
    if admin.site.get_model_admin(PronunciationVariant).has_view_permission(request):
        links.append({"label": "本调校订", "path": reverse(TONE)})
    reviews = admin.site.get_model_admin(UsageSignalGroup)
    if reviews.has_view_permission(request):
        label = "乡音反馈分歧"
        # Only the workbench summary needs a live count, not every admin page.
        if count_disputes:
            pending = (
                reviews.get_queryset(request)
                .filter(decision=UsageSignalGroup.Decision.OPEN)
                .count()
            )
            if pending:
                label += f" · 待核对 {pending}"
        links.append(
            {
                "label": label,
                "path": reverse("admin:guantou_usagesignalgroup_changelist"),
            }
        )
    return links


def add_review_link(request, obj, response):
    """Offer only server-authorized, object-specific H5 destinations."""
    if not request.user.is_authenticated:
        return response
    response["Cache-Control"] = "private, no-store"
    if getattr(
        request, "station_platform", "h5"
    ) != "h5" or not admin.site.has_permission(request):
        return response
    station = getattr(request, "station_scope_ids", None)
    if station is not None and obj.usage_dialect_id not in station:
        return response
    reviews = admin.site.get_model_admin(UsageSignalGroup)
    key = "entry_id" if isinstance(obj, Entry) else "recording_id"
    target = {key: obj.pk}
    if (
        reviews.has_view_permission(request)
        and reviews.target_rows(request, target)
        .filter(decision=UsageSignalGroup.Decision.OPEN)
        .exists()
    ):
        queue = reverse("admin:guantou_usagesignalgroup_changelist")
        response.data["admin_url"] = f"{queue}?{urlencode(target)}"
        return response
    kinds, regions = queue_access(request)
    if not kinds or (
        regions is not None
        and obj.usage_dialect_id not in regions
        and not (isinstance(obj, Entry) and "entry" in kinds)
    ):
        return response
    model_admin = admin.site.get_model_admin(type(obj))
    if (
        model_admin.has_view_permission(request, obj)
        and model_admin.get_queryset(request).filter(pk=obj.pk).exists()
    ):
        response.data["admin_url"] = reverse(
            f"admin:guantou_{obj._meta.model_name}_change", args=[obj.pk]
        )
    return response


def frontend_workbench(request):
    # An unconfigured host must never send an administrator to a different site.
    origins = product_profile_origins(settings.BOX_PRODUCT_PROFILE_ORIGINS or {})
    for origin, key in origins.items():
        if key == getattr(request, "station_key", None):
            return origin + "/pages/curation/index"
    return ""


def _tasks(request, kind, kinds, regions):
    from .v2_views import pending_curation_queues

    rows = pending_curation_queues(request, "entry" in kinds, regions)[kind]
    if kind in {"recording", "legacy_candidate"}:
        return rows
    primary = (
        EntryWriting.objects.filter(
            entry_id=OuterRef("pk" if kind == "entry" else "entry_id"),
            relation_type=EntryWriting.RelationType.PRIMARY,
            is_current=True,
        )
        .exclude(status=EntryWriting.Status.REJECTED)
        .order_by("pk")
        .values("writing__text")[:1]
    )
    if kind == "recording_link":
        rows = (
            rows.select_related("sense", "recording__media__managed_asset__object")
            .defer("recording__media__content")
            .prefetch_related("evidence_links")
        )
    return rows.annotate(headword=Subquery(primary))


def _choices(kind, obj):
    if kind == "legacy_candidate":
        return {"accepted": "采纳", "rejected": "不采纳"}
    if kind == "recording":
        options = {"published": "发布", "rejected": "退回"}
        if not obj.media_id:
            options["disputed"] = "标为争议"
        return options
    if kind == "recording_link":
        return {"accepted": "确认关联", "disputed": "标为争议", "rejected": "拒绝关联"}
    options = {"reviewed": "通过", "disputed": "标为争议"}
    if kind == "pronunciation":
        options["rejected"] = "退回"
    return options


def _audio_revision(clip):
    if not clip.media_id:
        return clip.audio_url
    media = clip.media
    asset = getattr(media, "managed_asset", None)
    if asset:
        return (
            media.pk,
            asset.pk,
            asset.state,
            asset.kind,
            asset.quarantined_at,
            asset.object.sha256,
            asset.object.content_type,
            asset.object.size,
            asset.object.purged_at,
            asset.object.purge_pending_at,
            media.duration_ms,
        )
    # Legacy database-backed uploads have no stored content digest. Read only
    # this item's bytes, without retaining all blobs in the paginated queryset.
    content = RecordingMedia.objects.values_list("content", flat=True).get(pk=media.pk)
    return media.pk, media.duration_ms, sha256(content).hexdigest()


def _link_revision(link):
    clip, entry, sense = link.recording, link.entry, link.sense
    evidence = sorted(
        (row.pk, row.evidence_id, row.relation_type, row.note)
        for row in link.evidence_links.all()
    )
    state = (
        link.pk,
        link.status,
        link.role,
        link.is_current,
        link.supersedes_id,
        link.review_reason,
        link.reviewed_by_id,
        link.reviewed_at,
        clip.pk,
        clip.updated_at,
        clip.original_gloss,
        clip.status,
        clip.visibility,
        clip.usage_dialect_id,
        str(clip.usage_dialect),
        clip.speaker_consent_source,
        clip.publication_consent,
        _audio_revision(clip),
        entry.pk,
        entry.updated_at,
        link.headword,
        entry.summary,
        entry.status,
        entry.visibility,
        entry.usage_dialect_id,
        (
            (
                sense.pk,
                sense.entry_id,
                sense.updated_at,
                sense.sense_number,
                sense.gloss,
                sense.status,
            )
            if sense
            else None
        ),
        evidence,
    )
    return salted_hmac(
        "guantou.workbench-recording-link", repr(state), algorithm="sha256"
    ).hexdigest()


def _revision(obj):
    if isinstance(obj, RecordingEntryLink):
        return _link_revision(obj)
    if hasattr(obj, "updated_at"):
        return serializers.DateTimeField().to_representation(obj.updated_at)
    return obj.status


def _row(kind, obj, models, suggestions=None):
    row = {
        "id": obj.pk,
        "status": obj.get_status_display(),
        "revision": _revision(obj),
        "choices": _choices(kind, obj),
    }
    if kind == "legacy_candidate":
        card = suggestions[obj.pk]
        row.update(
            title=(card["writing"] or "待补全")
            + " · "
            + obj.get_candidate_type_display(),
            summary=card["incomplete_reason"] or card["reason"],
            suggestion=card,
            revision=card["version"],
            choices=row["choices"] if card["reviewable"] else {},
        )
    elif kind == "recording":
        row.update(
            title=obj.original_gloss or f"录音 {obj.pk}",
            dialect=obj.usage_dialect,
            summary=obj.get_speaker_consent_source_display() or "同意来源未记录",
        )
        if obj.recording_type == Recording.RecordingType.WORD:
            row["summary"] += " · " + obj.reading_type_label
    else:
        entry = obj if kind == "entry" else obj.entry
        row.update(title=obj.headword or entry.summary or f"词条 {entry.pk}")
        if kind == "pronunciation":
            row.update(
                dialect=obj.dialect,
                summary=" · ".join(
                    filter(
                        None,
                        [
                            obj.ipa,
                            obj.base_romanization,
                            obj.surface_romanization,
                            obj.get_reading_type_display(),
                        ],
                    )
                ),
                detail=reverse(TONE + "_edit", args=[obj.pk]),
            )
        elif kind == "recording_link":
            row.update(
                dialect=obj.recording.usage_dialect,
                summary=f"录音 {obj.recording_id} · {obj.recording.original_gloss} · {obj.get_role_display()}",
            )
        else:
            row.update(
                dialect=entry.usage_dialect,
                summary=(
                    entry.summary
                    if kind == "entry"
                    else f"义项 {obj.sense_number} · {obj.gloss}"
                ),
            )
    if kind in ("recording", "recording_link"):
        audio = obj if kind == "recording" else obj.recording
        row["player"] = admin.site.get_model_admin(Recording).player(audio)
    if "detail" not in row and obj._meta.model_name in models:
        row["detail"] = reverse(
            f"admin:guantou_{obj._meta.model_name}_change", args=[obj.pk]
        )
    return row


@transaction.atomic
def _review(request, kind, tasks):
    try:
        pk = serializers.IntegerField(
            min_value=1, max_value=2**63 - 1
        ).run_validation(request.POST.get("target_id"))
    except serializers.ValidationError:
        raise PermissionDenied
    if kind != "recording_link":
        tasks = tasks.select_related(None)
    obj = tasks.select_for_update(of=("self",)).filter(pk=pk).first()
    if obj is None:
        raise PermissionDenied
    status = request.POST.get("status")
    if status not in _choices(kind, obj) or (
        kind != "legacy_candidate" and request.POST.get("revision") != _revision(obj)
    ):
        raise serializers.ValidationError("请刷新后重试")
    changes = {"status": status}
    if kind == "legacy_candidate":
        if obj.candidate_type != "sense_segmentation":
            raise serializers.ValidationError("缺少可执行的整理方案")
        changes["suggestion_version"] = request.POST.get("revision")
    if kind == "recording" and obj.media_id:
        changes["revision"] = request.POST["revision"]
    decision = CurationActionRequestSerializer(
        data={
            "action_type": "resolve_legacy" if kind == "legacy_candidate" else "review",
            "target_type": kind,
            "target_id": pk,
            "changes": changes,
            "reason": request.POST.get("reason"),
        }
    )
    decision.is_valid(raise_exception=True)
    perform_curation_action(
        request.user,
        decision.validated_data,
        station_scope=getattr(request, "station_scope_ids", None),
    )


@require_http_methods(["GET", "POST"])
def workbench(request):
    kinds, regions = queue_access(request)
    kind = request.GET.get("kind", next(iter(kinds), None))
    if kind not in kinds:
        raise PermissionDenied
    tasks = _tasks(request, kind, kinds, regions).order_by("pk")
    if request.method == "POST":
        try:
            _review(request, kind, tasks)
        except OperationalError as exc:
            if not sqlite_write_conflict(exc):
                raise
            messages.warning(request, "材料正被更新，请重新核对。")
        except (serializers.ValidationError, ConflictException):
            messages.error(
                request, "未保存，请核对当前状态、授权与审核理由后重新处理。"
            )
        else:
            messages.success(request, "审核完成，已写入整理操作记录。")
        return redirect(
            reverse(QUEUE)
            + "?"
            + urlencode({"kind": kind, "page": request.GET.get("page", 1)})
        )

    context = admin.site.each_context(request)
    models = {
        model["object_name"].lower()
        for app in context["available_apps"]
        if app["app_label"] == "guantou"
        for model in app["models"]
        if model.get("admin_url")
    }
    # The displayed rows and their tokens must describe the same read snapshot.
    with transaction.atomic():
        page = Paginator(tasks, 20).get_page(request.GET.get("page"))
        suggestions = (
            cards(list(page), getattr(request, "station_scope_ids", None))
            if kind == "legacy_candidate"
            else {}
        )
        rows = [_row(kind, obj, models, suggestions) for obj in page]
    context.update(
        title="整理工作台",
        kinds=kinds,
        kind=kind,
        page=page,
        rows=rows,
    )
    return TemplateResponse(request, "admin/guantou/workbench.html", context)
