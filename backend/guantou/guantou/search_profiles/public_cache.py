"""Short, revision-bound cache for repeated anonymous keyword lookups only."""

from collections import OrderedDict
from functools import wraps
from hashlib import sha256
import json
from threading import Lock
from time import monotonic
import zlib

from django.db import connection
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response


from .revision import revision

_lock = Lock()
_pages = OrderedDict()
_ALLOWED = {
    "q",
    "search",
    "raw_q",
    "mode",
    "page",
    "page_size",
    "dialect_id",
    "dialect_scope",
    "infer_dialect",
    "implicit_station_root",
    "sound_scope",
    "include_concepts",
    "include_writing_index",
    "include_sound_options",
    "sound_region",
    "sound_initial",
    "sound_final",
    "sound_tone",
}


def _key(request):
    params = request.query_params
    if (
        connection.in_atomic_block
        or request.method != "GET"
        or request.user.is_authenticated
        or not (params.get("q") or params.get("search"))
        or params.get("page", "1") != "1"
        or not set(params).issubset(_ALLOWED)
    ):
        return None
    token = revision()
    if token is None:
        return None
    # Separate origins, language and exact station bounds. No request object,
    # credentials, visitor ID or raw URL in the worker's key space.
    variant = (
        request.build_absolute_uri(),
        getattr(request, "station_key", None),
        getattr(request, "station_scope_ids", None),
        getattr(request, "LANGUAGE_CODE", None),
    )
    return token, sha256(repr(variant).encode()).digest()


def public_page(view):
    @wraps(view)
    def wrapped(self, request, *args, **kwargs):
        key = _key(request)
        if key is None:
            return view(self, request, *args, **kwargs)
        with _lock:
            cached = _pages.get(key)
        if cached and monotonic() < cached[0]:
            return Response(json.loads(zlib.decompress(cached[1])))
        response = view(self, request, *args, **kwargs)
        if response.status_code != 200:
            return response
        data = response.data
        rows = data if isinstance(data, list) else data.get("results", [])
        # A recording or editor may have a separate access lifecycle.
        if any(
            r.get("recording_count")
            or r.get("public_recordings")
            or any(v.get("created_by") for v in r.get("pronunciation_variants", ()))
            for r in rows
        ):
            return response
        payload = zlib.compress(JSONRenderer().render(data), 1)
        if len(payload) <= 8192 and revision() == key[0]:
            with _lock:
                _pages[key] = (monotonic() + 60, payload)
                if len(_pages) > 64:
                    _pages.popitem(last=False)
        return response

    return wrapped
