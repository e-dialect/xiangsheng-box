from django import template
from django.contrib import admin
from django.urls import reverse

from guantou.admin_workbench import QUEUE, admin_links, frontend_workbench, queue_access
from guantou.models import UsageSignalGroup
from guantou.v2_views import pending_curation_queues
from lexicon.models import RegisterSuggestion

register = template.Library()


def _section(app, model):
    if app["app_label"] != "guantou":
        return app["app_label"], app["name"]
    name = model["object_name"]
    if name.startswith(("Curation", "Curator")):
        return "governance", "整理授权与审核记录"
    if name.startswith(("Recording", "Location")):
        return "audio", "录音与关联"
    return "lexicon_core", "词条、读音与地区"


@register.simple_tag
def workflow_queues(request, app_label):
    if app_label and app_label != "guantou":
        return []
    kinds, regions = queue_access(request)
    queues = []
    if kinds:
        rows = pending_curation_queues(request, "entry" in kinds, regions)
        for key, label in kinds.items():
            queues.append(
                {
                    "label": f"审核{label}",
                    "path": f"{reverse(QUEUE)}?kind={key}",
                    "count": rows[key].count(),
                }
            )
    reviews = admin.site.get_model_admin(UsageSignalGroup)
    if reviews.has_view_permission(request):
        queues.append(
            {
                "label": "乡音反馈分歧",
                "path": reverse("admin:guantou_usagesignalgroup_changelist"),
                "count": reviews.get_queryset(request)
                .filter(decision=UsageSignalGroup.Decision.OPEN)
                .count(),
            }
        )
    suggestions = admin.site.get_model_admin(RegisterSuggestion)
    if "pronunciation" in kinds and suggestions.has_view_permission(request):
        rows = suggestions.get_queryset(request).filter(
            status=RegisterSuggestion.Status.PENDING
        )
        if regions is not None:
            rows = rows.filter(variant__dialect_id__in=regions)
        queues.append(
            {
                "label": "审核文白建议",
                "path": reverse("admin:lexicon_registersuggestion_changelist")
                + "?status__exact=pending",
                "count": rows.count(),
            }
        )
    return sorted(queues, key=lambda item: not item["count"])


@register.simple_tag
def workflow_sections(apps):
    sections = {}
    for app in apps:
        for model in app["models"]:
            if model.get("admin_url") or model.get("add_url"):
                key, label = _section(app, model)
                section = sections.setdefault(
                    key, {"key": key, "name": label, "models": []}
                )
                section["models"].append(model)
    return sections.values()


@register.simple_tag(takes_context=True)
def workflow_nav(context):
    request = context["request"]
    apps = context["available_apps"]
    links = admin_links(request, apps)
    if any(link["path"] == reverse(QUEUE) for link in links):
        frontend = frontend_workbench(request)
        if frontend:
            links.append({"label": "前台整理工作台", "path": frontend})
    opts = context.get("opts")
    if opts:
        for app in apps:
            if app["app_label"] != opts.app_label:
                continue
            for model in app["models"]:
                if model["object_name"] == opts.object_name:
                    key, label = _section(app, model)
                    links.insert(
                        1,
                        {
                            "label": label,
                            "path": reverse("admin:index") + "#group-" + key,
                        },
                    )
                    if model.get("admin_url") and model["admin_url"] != request.path:
                        links.insert(
                            2,
                            {
                                "label": model["name"] + "列表",
                                "path": model["admin_url"],
                            },
                        )
                    break
    return links
