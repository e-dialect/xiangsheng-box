"""Strictly bound staff logins for the isolated Hinghwa preview."""

import json

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.debug import sensitive_variables

from siteconfig.models import RegionalGrant
from siteconfig.stations import root_for
from user.preview_login_index import routing_enabled
from user.archive_settings import personal_archive_id
from user.preview_wechat import all_imported_bindings, enabled

MARKER = "preview_staff_v1"


def is_managed_staff(user):
    """Keep alternative channels closed on suspension or role withdrawal, too."""
    if not getattr(user, "pk", None) or not enabled():
        return False
    rows = all_imported_bindings().filter(target_id=user.pk)
    if user.is_staff or user.is_superuser:
        return rows.exists()
    return rows.filter(metadata__has_key=MARKER).exists()


def staff_signature(link, user):
    role = "site" if user.is_superuser else "region"
    return salted_hmac(
        "hinghwa-preview.delegation.v1",
        f"{settings.APP_ID}\0{link.source_id}\0{user.pk}\0{user.username}\0{role}",
        algorithm="sha256",
    ).hexdigest()


def verified_source(user, *, lock=False):
    """Validate the exact import, assignment and current scope, never just a name."""
    if not (routing_enabled() and user.is_active and user.is_staff):
        return None
    if (
        user.has_usable_password()
        or user.groups.exists()
        or user.user_permissions.exists()
    ):
        return None
    rows = all_imported_bindings()
    if lock:
        rows = rows.select_for_update()
    matches = list(rows.filter(target_id=user.pk)[:2])
    if len(matches) != 1:
        return None
    link = matches[0]
    meta = link.metadata
    source = link.source_id
    if (
        not source.isascii()
        or not source.isdecimal()
        or not 0 < int(source) < 2**63
        or source != str(int(source))
        or not personal_archive_id(source, user.pk)
        or meta.get("app_id") != settings.APP_ID
        or meta.get("disabled", False) is not False
        or meta.get("locked") is not False
        or link.action != "staff_assigned"
        or not constant_time_compare(meta.get(MARKER, ""), staff_signature(link, user))
        or rows.filter(source_id=source).exclude(pk=link.pk).exists()
    ):
        return None
    if (
        not user.is_superuser
        and not RegionalGrant.objects.filter(
            user=user,
            dialect=root_for("pxm"),
            role=RegionalGrant.Role.MANAGER,
            valid_until__gt=timezone.now(),
            parent__isnull=True,
        ).exists()
    ):
        return None
    return int(source)


@sensitive_variables()
def _allowed(request, username, password):
    from user.view import hinghwa_login as issuer

    if not (
        request is not None
        and request.method == "POST"
        and request.is_secure()
        and getattr(request, "station_key", None) == "pxm"
        and isinstance(password, str)
        and 0 < len(password) <= 4096
        and 0 < len(username) <= 150
        and username.strip() == username
    ):
        return False
    if request.path_info == "/admin/login/":
        host = request.get_host().lower()
        return (
            f"https://{host}" == settings.HINGHWA_PREVIEW_API_ORIGIN
            and settings.BOX_STATION_HOSTS.get(host) == "pxm"
            and request.headers.get("Origin") == settings.HINGHWA_PREVIEW_API_ORIGIN
        )
    if request.path_info != "/login" or not issuer._allowed(request):
        return False
    try:
        return (
            request.content_type == "application/json"
            and not request.META.get("QUERY_STRING")
            and 0 < len(request.body) <= issuer._MAX_BYTES
            and json.loads(
                request.body.decode("utf-8"), object_pairs_hook=issuer._unique
            )
            == {"username": username, "password": password}
        )
    except (ValueError, RecursionError):
        return False


class PreviewBackend(ModelBackend):
    """One backend. A reserved account can never fall through to a local password."""

    @sensitive_variables()
    def authenticate(self, request, username=None, password=None, **kwargs):
        from user.view import hinghwa_login as issuer

        if not isinstance(username, str) or not isinstance(password, str):
            return None
        user = User.objects.filter(username=username).first()
        if not is_managed_staff(user):
            return super().authenticate(request, username, password, **kwargs)
        source = verified_source(user)
        if source is None or not _allowed(request, username, password):
            return None
        if issuer._limited(username) or not issuer._PENDING.acquire(blocking=False):
            return None
        try:
            confirmed = issuer._authenticate(username, password)
        except issuer.UpstreamUnavailable:
            return None
        finally:
            issuer._PENDING.release()
        if type(confirmed) is not int or confirmed != source:
            return None
        with transaction.atomic():
            current = (
                User.objects.select_for_update()
                .filter(pk=user.pk, username=username)
                .first()
            )
            if current and verified_source(current, lock=True) == source:
                return current
        return None

    def get_user(self, user_id):
        user = super().get_user(user_id)
        if is_managed_staff(user) and verified_source(user) is None:
            return None
        return user
