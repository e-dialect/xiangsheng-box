from django.apps import AppConfig


class AdminThemeConfig(AppConfig):
    """Register theme templates and static files without SimpleUI's ready hook.

    The packaged hook removes Django's clickjacking middleware for the entire
    project. Only the change history dialog needs a same-origin frame here.
    """

    name = "simpleui"


def history_dialog(get_response):
    def middleware(request):
        response = get_response(request)
        match = getattr(request, "resolver_match", None)
        if (
            match
            and match.namespace == "admin"
            and (match.url_name or "").endswith("_history")
            and response.status_code == 200
        ):
            response.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response

    return middleware
