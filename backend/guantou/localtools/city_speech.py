"""Short-lived public previews for the Putian city voice.

Only the private synthesis service receives the submitted text. The player
gets an opaque handle, never a reversible URL containing the text. Seeking
and replay use the same MP3 and cannot start another encoder.
"""

from hashlib import sha256
import re
import unicodedata
from uuid import uuid4

import requests
from django.conf import settings
from django.core.cache import caches
from django.core.cache.backends.locmem import LocMemCache
from django.http import HttpResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from files.asset_views import parse_range
from .accent_formants import normalize as normalize_ipa
from .connected_speech import (
    SourceConflict,
    city_mapping,
    city_transcription,
    dictionary_options,
)
from .synthesis_plan import ReadingPlanError, automatic_reading, city_inventory_word

LIFETIME = 900
MAX_AUDIO = 512 * 1024  # Service limit is 48 seconds of mono MP3 at 64 kbps.
VERSION = re.compile("[0-9a-f]{64}")
CITATION = re.compile(r"[a-z]+ⁿ?[1-7](?: [a-z]+ⁿ?[1-7])*")
OBSERVED = re.compile(r"[a-zæøœŋĩỹãũẽɐ-ʯʰ-ˤⁿ\u0300-\u036f]+[1-5]{1,3}")
SUPPORT_CACHE = LocMemCache(
    "city-speech-citation-support", {"TIMEOUT": 60, "OPTIONS": {"MAX_ENTRIES": 512}}
)
CITATION_MISMATCH = "城里音库的读音与词条本调不一致。"
PREVIEW_INPUT_ERROR = "请输入 1 至 256 个字符，并选择逐字或连读。"
UNAVAILABLE = "莆田城里语音合成暂不可用，请稍后再试。"
CITY_DIALECT = "闽.莆仙.莆田.城里"


class PreviewThrottle(AnonRateThrottle):
    scope = "city-speech"
    rate = "24/minute"


class SupportThrottle(AnonRateThrottle):
    scope = "city-speech-support"
    rate = "60/minute"


class WrongCitySite(ValueError):
    def response(self):
        return Response(
            {
                "detail": "城里音库仅支持莆田城里，请选择与材料相符的点位试音。",
                "reason": "site_mismatch",
                "missing": [],
            },
            status=422,
        )


def enabled(request):
    return (
        getattr(request, "station_key", None) == "pxm"
        and settings.CITY_TTS_INTERNAL_URL
        and settings.CITY_TTS_SHARED_KEY
    )


def call_provider(action, payload):
    # The origin and credentials are configured only on the server.
    return requests.post(
        settings.CITY_TTS_INTERNAL_URL.rstrip("/") + "/" + action,
        json=payload,
        headers={"Authorization": "Bearer " + settings.CITY_TTS_SHARED_KEY},
        timeout=(2, 10),
        allow_redirects=False,
    )


def failure(response):
    if response.status_code in (400, 409, 422):
        problem = response.json()
        if isinstance(problem, dict):
            missing = problem.get("missing", [])
            if not isinstance(missing, list):
                missing = []
            detail = problem.get("message")
            return Response(
                {
                    "detail": (
                        detail[:160]
                        if isinstance(detail, str)
                        else "请检查输入的读音。"
                    ),
                    "missing": [s[:80] for s in missing[:256] if isinstance(s, str)],
                },
                status=response.status_code,
            )
    return Response({"detail": UNAVAILABLE}, status=503)


def preview_payload(data, *, check=False):
    body = data if isinstance(data, dict) else {}
    # Old clients omitted the site. Explicit regional requests must never be
    # forwarded to the city provider, even for an apparently identical IPA.
    if (
        body.get("site", "putian-city") != "putian-city"
        or body.get("dialect_code", CITY_DIALECT) != CITY_DIALECT
    ):
        raise WrongCitySite
    notation = body.get("notation", "text")
    style = body.get("style", "connected" if notation == "text" else "citation")
    raw = body.get("text")
    exact = body.get("exact_citation", False)
    observed = body.get("exact_ipa", False)
    expected = body.get("expected_ipa", "")
    if (
        notation not in ("text", "ipa", "pinyin")
        or style not in ("connected", "citation")
        or not isinstance(raw, str)
        or not raw.strip()
        or len(raw) > 256
        or type(exact) is not bool
        or type(observed) is not bool
        or (observed and exact)
        or not isinstance(expected, str)
        or len(expected) > 256
        or (expected and not (check or exact or observed))
    ):
        raise ValueError
    text = unicodedata.normalize("NFC", raw.strip())
    if observed:
        # These contours are already the recorded connected form. The provider
        # must pronounce each supplied IPA token verbatim, without applying
        # sandhi a second time. Do not resolve a written word to a new reading.
        text = normalize_ipa(text)
        if (
            notation != "ipa"
            or style != "citation"
            or normalize_ipa(expected) != text
            or not all(OBSERVED.fullmatch(token) for token in text.split())
        ):
            raise ValueError
    elif check or exact:
        text = " ".join(text.lower().split())
        if notation != "pinyin" or style != "citation" or not CITATION.fullmatch(text):
            raise ValueError
    return (
        {
            "notation": notation,
            "style": style,
            "text": text,
        },
        normalize_ipa(expected),
        exact or observed,
    )


def read_plan(response):
    info = response.json()
    version, ipa, count = info["version"], info["ipa"], info["count"]
    if (
        not VERSION.fullmatch(version)
        or not isinstance(ipa, str)
        or not ipa.strip()
        or type(count) is not int
        or not 1 <= count <= 256
    ):
        raise ValueError
    return version, ipa, count


def citation_matches(ipa, count, text, expected):
    return count == len(text.split()) and (
        not expected or normalize_ipa(ipa) == expected
    )


def support_result(result):
    # A missing or ambiguous reading is an ordinary negative capability check.
    # Keep malformed requests and service outages distinct from these misses.
    if result.status_code == 422:
        return Response(
            {"supported": False, "reason": result.data.get("reason", "missing")}
        )
    return result


def native_word_plan(word, style):
    plan = call_provider("plan", {"notation": "text", "style": style, "text": word})
    if plan.status_code in (400, 422):
        return ""
    if plan.status_code != 200:
        raise ValueError
    _, ipa, count = read_plan(plan)
    return ipa if count == len(word) else ""


def book_plans(request, payload, expected):
    """Re-authorize before consulting cached inventory or creating audio."""
    target = city_mapping(
        request.data.get("reference"), expected, payload["notation"], payload["text"]
    )
    if target is None:
        yield payload, expected, {}
        # The generator advances only on an inventory miss. Never replace
        # a native word or read a connected transcription as citation forms.
        if payload["notation"] != "text" or expected:
            return
        reading = city_inventory_word(payload["text"], payload["style"])
        if not reading:
            return
        expected, target = reading
    # A connected unit may exist under the exact source contour. Only use
    # the attested city correspondences when it is absent from the inventory.
    if (
        payload["notation"] == "ipa"
        and target != expected
        and len(expected.split()) > 1
    ):
        yield payload, expected, {"source_ipa": expected, "city_ipa": expected}
    yield (
        {"text": target, "style": "citation", "notation": "ipa"},
        target,
        {"source_ipa": expected, "city_ipa": target},
    )


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([SupportThrottle])
def city_speech_check(request):
    if not enabled(request):
        return Response({"detail": UNAVAILABLE}, status=503)
    # Legacy citation checks accept expected_ipa without exact_citation and
    # return only a verdict. Opt in to the full synthesis request contract to
    # check free text, including the same dictionary and literary fallbacks.
    if isinstance(request.data, dict) and request.data.get("include_plan") is True:
        return support_result(_city_preview(request, check_only=True))
    try:
        payload, expected, _ = preview_payload(request.data, check=True)
    except WrongCitySite as mismatch:
        return mismatch.response()
    except ValueError:
        return Response(
            {"detail": "请提供带调号的城里本调拼音或逐音节连读音标。"}, status=400
        )
    try:
        for candidate, target, book in book_plans(request, payload, expected):
            # Cache only inventory results, never the reading or its authorization.
            key = sha256(
                f"{settings.CITY_TTS_INTERNAL_URL}\0{candidate['notation']}\0{candidate['text']}".encode()
            ).hexdigest()
            found = SUPPORT_CACHE.get(key)
            if found is None:
                plan = call_provider("plan", candidate)
                if plan.status_code == 422:
                    found = False
                elif plan.status_code == 200:
                    found = read_plan(plan)
                else:
                    return failure(plan)
                SUPPORT_CACHE.set(key, found)
            if found is not False:
                _, ipa, count = found
                if citation_matches(ipa, count, candidate["text"], target):
                    return Response({"supported": True, **book})
        missing = {
            "supported": False,
            "reason": "missing" if found is False else "mismatch",
        }
        # Never send a public-book reference to the provider or cache this
        # authorisation with a phonetic lookup shared by multiple entries.
        if payload["notation"] == "ipa" and city_transcription(
            request.data.get("reference"), expected
        ):
            missing["approximation"] = "putian-city-transcription"
        return Response(missing)
    except SourceConflict:
        return Response({"supported": False, "reason": "source_conflict"})
    except (KeyError, TypeError, ValueError, OSError, requests.RequestException):
        return Response({"detail": UNAVAILABLE}, status=503)


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PreviewThrottle])
def city_speech(request):
    if not enabled(request):
        return Response({"detail": UNAVAILABLE}, status=503)
    return _city_preview(request, check_only=False)


def _city_preview(request, *, check_only):
    try:
        payload, expected, exact = preview_payload(request.data)
    except WrongCitySite as mismatch:
        return mismatch.response()
    except ValueError:
        return Response({"detail": PREVIEW_INPUT_ERROR}, status=400)
    automatic = None
    try:
        if payload["notation"] == "text" and not expected:
            automatic = automatic_reading(
                payload["text"],
                CITY_DIALECT,
                ("莆田 城里",),
                payload["style"],
                scope=getattr(request, "station_scope_ids", None),
                native_word=native_word_plan,
                connected_word=lambda word: dictionary_options(word, city_point=True),
            )
            if automatic:
                # The sequence already contains any attested connected contours.
                # Render those tokens verbatim rather than conditioning new turns
                # of sandhi on the queued, previously unmatched segments.
                expected = automatic.ipa
                payload = {
                    "text": expected,
                    "notation": "ipa",
                    "style": (
                        "connected"
                        if automatic.connected_rule
                        or (not automatic.literary and payload["style"] == "connected")
                        else "citation"
                    ),
                }
                exact = True
        for candidate, target, book in book_plans(request, payload, expected):
            plan = call_provider("plan", candidate)
            if plan.status_code == 422:
                continue
            if plan.status_code != 200:
                return failure(plan)
            version, ipa, count = read_plan(plan)
            if not (exact or book) or citation_matches(
                ipa, count, candidate["text"], target
            ):
                payload = candidate
                break
        else:
            if plan.status_code == 422:
                return failure(plan)
            message = (
                "城里音库与词条连读不一致。"
                if payload["notation"] == "ipa"
                else CITATION_MISMATCH
            )
            return Response(
                {"detail": message, "reason": "mismatch", "missing": []},
                status=422,
            )
        if book:
            ipa = normalize_ipa(ipa)
        strategy = (
            {
                "reading_strategy": (
                    "whole_word" if automatic.whole_word else "dictionary_fallback"
                ),
                "literary_fallback": automatic.literary,
                "connected_rule": automatic.connected_rule,
            }
            if automatic
            else {}
        )
        if check_only:
            return Response(
                {"supported": True, "ipa": ipa, "count": count, **book, **strategy}
            )
        sound = call_provider("speak", {**payload, "version": version})
        if sound.status_code != 200:
            return failure(sound)
        if (
            sound.headers.get("X-Hinghwa-TTS-Version") != version
            or sound.headers.get("Content-Type", "").partition(";")[0] != "audio/mpeg"
            or not 0 < len(sound.content) <= MAX_AUDIO
        ):
            raise ValueError
        ticket = uuid4()
        cache = caches["city_speech"]
        cache.set(ticket.hex, sound.content, timeout=LIFETIME)
        if not cache.has_key(ticket.hex):
            raise ValueError
    except SourceConflict:
        return Response(
            {
                "detail": "原注与当前读音不能核实对应。",
                "reason": "source_conflict",
                "missing": [],
            },
            status=422,
        )
    except ReadingPlanError as exc:
        return Response(
            {
                "detail": (
                    "这段文字的本点读音有多种，请明确指定音标或拼音。"
                    if exc.reason == "ambiguous"
                    else "这段文字缺少已核实的本点读音，请明确指定音标或拼音。"
                ),
                "reason": exc.reason,
                "missing": [exc.text],
            },
            status=422,
        )
    except (KeyError, TypeError, ValueError, OSError, requests.RequestException):
        return Response({"detail": UNAVAILABLE}, status=503)

    path = reverse("city-speech-audio", args=[ticket])
    return Response(
        {
            "url": settings.PUBLIC_BACKEND_URL.rstrip("/") + path,
            "ipa": ipa,
            "count": count,
            "expires_in": LIFETIME,
            **book,
            **strategy,
        }
    )


@never_cache
@require_safe
def playback(request, ticket):
    if not enabled(request):
        return HttpResponse(status=404)
    audio = caches["city_speech"].get(ticket.hex)
    return audio_response(request, audio, "audio/mpeg")


def audio_response(request, audio, content_type):
    if not audio:
        return HttpResponse(status=410)
    size = len(audio)
    headers = {"Accept-Ranges": "bytes"}
    status = 200
    if value := request.headers.get("Range"):
        try:
            first, last = parse_range(value, size)
        except ValueError:
            return HttpResponse(
                status=416, headers={"Content-Range": f"bytes */{size}"}
            )
        headers["Content-Range"] = f"bytes {first}-{last}/{size}"
        audio = audio[first : last + 1]
        status = 206
    headers["Content-Length"] = len(audio)
    return HttpResponse(
        audio if request.method == "GET" else b"",
        status=status,
        content_type=content_type,
        headers=headers,
    )
