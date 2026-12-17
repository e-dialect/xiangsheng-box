"""Media operations use model-wide permissions or explicitly granted regions."""

from siteconfig.stations import role_ids


def media_scope(request, model_name, *, write=False, allow_regional=True):
    user = request.user
    if not user.is_authenticated or not user.is_active or not user.is_staff:
        return frozenset()
    station_scope = getattr(request, "station_scope_ids", None)
    has_global_permission = (
        user.is_superuser
        or user.has_perm(f"files.change_{model_name}")
        or (not write and user.has_perm(f"files.view_{model_name}"))
    )
    if has_global_permission:
        return None if station_scope is None else frozenset(station_scope)
    if not allow_regional:
        return frozenset()
    regional = getattr(request, "_files_media_role_scope", None)
    if regional is None:
        regional = frozenset(role_ids(user, "media"))
        request._files_media_role_scope = regional
    return regional if station_scope is None else regional.intersection(station_scope)


def allows_dialect(scope, dialect_id):
    return scope is None or dialect_id in scope
