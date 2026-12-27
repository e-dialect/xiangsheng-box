"""Station boundaries shared by public API queries, actions and the editor."""

from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from rest_framework.exceptions import PermissionDenied

from config.product_origins import product_profile_origins
from guantou.dialect_codes import resolve_dialect
from guantou.models import Dialect
from .models import RegionalGrant, SiteSettings, StationRule
from .capabilities import resolved_remote_capabilities

_scope = ContextVar("station_scope", default=None)


@contextmanager
def station_query_scope(dialect_ids):
    """Apply a resolved station's dialects, then restore the enclosing query scope."""
    token = _scope.set(dialect_ids)
    try:
        yield
    finally:
        _scope.reset(token)


def scoped(queryset, field="usage_dialect_id"):
    ids = _scope.get()
    if ids is None:
        return queryset
    return queryset.filter(**{field + "__in": ids})


def role_ids(user, role):
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        return set()
    if user.is_superuser:
        return set(Dialect.objects.values_list("id", flat=True))
    grants = RegionalGrant.objects.filter(
        user=user, role=role, valid_until__gt=timezone.now()
    ).select_related("dialect")
    return {pk for grant in grants for pk in grant.dialect.descendant_ids()}


def root_for(key):
    code = settings.BOX_STATION_ROOTS.get(key)
    if not code:
        if key in ("general", "box"):
            return None
        raise LookupError("缺少地区站方言根配置")
    if not isinstance(code, str):
        raise LookupError("方言根配置无效")
    node = resolve_dialect(code)
    if not node:
        raise LookupError("站点范围不可用")
    return node


def effective_actions(request, dialect_id=None, *, settings_row=None):
    """Resolve per-platform rules, keeping every explicit ancestor denial."""
    item = settings_row or SiteSettings.objects.filter(pk=1).first()
    remote = resolved_remote_capabilities(item.remote_capabilities if item else {})
    result = {key: remote.get(key, True) for key in StationRule.Action.values}
    platform = getattr(request, "station_platform", "h5")
    current = dialect_id or getattr(request, "station_root_id", None)
    ancestors = set()
    while current and current not in ancestors:
        ancestors.add(current)
        current = (
            Dialect.objects.filter(pk=current)
            .values_list("parent_id", flat=True)
            .first()
        )
    rules = StationRule.objects.filter(
        profile_id=getattr(request, "station_key", "general"),
        dialect_id__in=ancestors,
        platform=platform,
    ).values_list("action", "enabled")
    allowed, denied = set(), set()
    for key, enabled in rules:
        (allowed if enabled else denied).add(key)
    if platform in ("mp-weixin", "mp-xhs"):
        # Missing configuration preserves the original read-only mini program.
        # An explicit grant can cover one subtree without enabling its siblings.
        denied.update({"comment_write", "article_write"} - allowed)
    for key in denied:
        result[key] = False
    for kind in ("article", "comment"):
        if not result[kind + "_read"]:
            result[kind + "_write"] = False
    return result


def require_action(request, action, dialect_id=None):
    scope = getattr(request, "station_scope_ids", None)
    if scope is not None and dialect_id is not None and dialect_id not in scope:
        raise PermissionDenied("超出本站地区范围")
    if not effective_actions(request, dialect_id).get(action, False):
        raise PermissionDenied("当前地区或客户端暂未开放该操作")


class StationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host().lower().split(":")[0].rstrip(".")
        wechat = settings.BOX_MINI_API_HOSTS
        xhs = settings.BOX_XHS_API_HOSTS
        origins = product_profile_origins(settings.BOX_PRODUCT_PROFILE_ORIGINS)
        # A deployment can pin a gateway host. Caller-supplied hints only
        # narrow the public site, and never give the caller an admin role.
        pinned = (
            wechat.get(host) or xhs.get(host) or settings.BOX_STATION_HOSTS.get(host)
        )
        key = (
            pinned
            or origins.get(f"{request.scheme}://{request.get_host().lower()}")
            or origins.get(request.headers.get("Origin", ""))
            or request.headers.get("X-Box-Station")
            or "general"
        )
        requested_platform = request.headers.get("X-Box-Platform")
        if host in wechat:
            platform = "mp-weixin"
        elif host in xhs:
            platform = "mp-xhs"
        elif requested_platform in ("mp-xhs", "mp-weixin"):
            platform = requested_platform
        else:
            platform = "h5"
        request.station_platform = platform
        request.station_key = key
        request.pinned_station_key = pinned
        try:
            root = root_for(key)
        except LookupError:
            return JsonResponse({"message": "地区资料暂不可用"}, status=503)
        request.station_root_id = root.pk if root else None
        request.station_scope_ids = frozenset(root.descendant_ids()) if root else None
        with station_query_scope(request.station_scope_ids):
            from lexicon.credits import public_credits

            with public_credits(request.station_scope_ids):
                response = self.get_response(request)
            patch_vary_headers(response, ("Origin", "X-Box-Station", "X-Box-Platform"))
            return response


def check_submission(serializer, action):
    """Validate submitted relations after DRF has resolved foreign keys."""
    data = serializer.validated_data
    req = serializer.context["request"]
    bounds = getattr(req, "station_scope_ids", None)
    targets = set()
    for key in ("entry", "recording", "primary_entry", "usage_dialect", "dialect"):
        row = data.get(key)
        if row is not None:
            targets.add(row.pk if isinstance(row, Dialect) else row.usage_dialect_id)
    current = serializer.instance
    if current is not None:
        # A partial correction can omit the parent or move to a different one.
        # Keep the original entry in scope even when the request supplies a new one.
        if getattr(current, "entry_id", None) is not None:
            targets.add(current.entry.usage_dialect_id)
        for name in ("usage_dialect_id", "dialect_id"):
            if hasattr(current, name):
                targets.add(getattr(current, name))
    if bounds is not None and (not targets or not targets.issubset(bounds)):
        raise PermissionDenied("超出本站地区范围")
    for pk in targets or [None]:
        require_action(req, action, pk)
