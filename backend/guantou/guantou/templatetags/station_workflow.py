from django import template
from django.urls import reverse

from guantou.admin_workbench import QUEUE, admin_links, frontend_workbench, queue_access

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
        return {}
    kinds, _ = queue_access(request)
    return kinds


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
