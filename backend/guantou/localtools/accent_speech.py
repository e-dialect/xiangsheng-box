"""Offline previews of attested readings and separately configured projections."""

from uuid import uuid4
import unicodedata

from django.conf import settings
from django.core.cache import caches
from django.db.models import Q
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

from config.public_materials import read_material
from guantou.character_register import reading_register_fields
from heritage.models import Reading
from .accent_examples import SITES, TONES, Site, legacy
from .accent_formants import normalize, parse, synthesize
from .city_speech import (
    LIFETIME,
    PreviewThrottle,
    SupportThrottle,
    audio_response,
    support_result,
)
from .connected_speech import city_transcription, dictionary_options
from .synthesis_plan import (
    ReadingPlanError,
    automatic_reading,
    fixed_headword,
    marked_literary,
)

CITY_WORD = Site(
    "莆田 · 城里",
    "闽.莆仙.莆田.城里",
    "仅供词条按原连读记音试音",
    (),
    styles=("connected",),
)
# Public, operator-approved previews stay out of the attested voice catalog.
_profile = read_material("citation-projections.json", {})
PROJECTIONS = _profile.get("citationProjections") if isinstance(_profile, dict) else {}
NOTICE = "参数合成近似试音。没有使用真人录音，尚待本地点听者核验。"


def error(reason, detail, missing=(), choices=(), status=422):
    return Response(
        dict(
            reason=reason, detail=detail, missing=list(missing), choices=list(choices)
        ),
        status=status,
    )


def catalog():
    # Expose a connected example only when it can be resolved by this
    # installation's public dictionary and the same checks as synthesis.
    words = [
        row
        for term in ("阿爸", "天光", "山顶")
        for row in attested_options(dictionary_options(term))
        if row["supported"]
    ]
    return {
        "notice": NOTICE,
        "sites": [
            dict(
                id=key,
                label=site.label,
                dialect_code=site.dialect_code,
                detail=site.detail,
                styles=site.styles,
                notations=(
                    ["text", "ipa", "pinyin"] if site.legacy_places else ["text", "ipa"]
                ),
                examples=[
                    *site.examples,
                    *(words if "connected" in site.styles else []),
                ],
            )
            for key, site in SITES.items()
        ],
    }


def citation_options(site, text, notation):
    lookup = normalize(text)
    key = "ipa" if notation == "ipa" else "text"
    if notation != "pinyin":
        yield from (r for r in site.examples if r[key] == lookup)
    if not site.legacy_places:
        return
    rows = Reading.objects.filter(locality__in=site.legacy_places)
    if notation == "ipa":
        # The importer preserves original unicode (combining nasalization and
        # superscript tones). Query both source conventions without changing it.
        forms = {unicodedata.normalize(form, lookup) for form in ("NFC", "NFD")}
        superscript = {ord(str(i)): v for i, v in enumerate("⁰¹²³⁴⁵")}
        rows = rows.filter(
            ipa__in=forms | {ipa.translate(superscript) for ipa in forms}
        )
    elif notation == "pinyin":
        # Only the source-native spelling. Never romanize a regional IPA with
        # the city rules or resolve via the same word in another place.
        rows = rows.filter(pinyin=text.lower())
    else:
        rows = rows.filter(Q(character=text) | Q(traditional=text))
    for row in rows.order_by("source_id"):
        if len(row.character) == 1 and row.ipa:
            yield {
                **legacy(
                    row.character,
                    row.ipa,
                    TONES.get(row.tone, ""),
                    row.source_id,
                    row.pinyin,
                ),
                "literary": marked_literary(
                    reading_register_fields(row)["reading_type"]
                ),
            }


def attested_options(rows):
    results = {}
    for row in rows:
        sound = row["ipa"]
        if sound in results:
            # With IPA input there can be hundreds of homophones. A single
            # independently attested example suffices; keep sources of the same word.
            existing = results[sound]
            if row.get("literary"):
                existing["literary"] = True
            if existing["text"] == row["text"]:
                existing["sources"] = list(
                    dict.fromkeys(existing["sources"] + row["sources"])
                )
                source_forms = existing.get(
                    "source_spellings", [existing.get("source_spelling")]
                )
                source_forms = list(
                    dict.fromkeys(
                        filter(None, [*source_forms, row.get("source_spelling")])
                    )
                )
                if len(source_forms) > 1:
                    existing.update(source_spelling="", source_spellings=source_forms)
                if row.get("spelling") and not existing.get("spelling_conflict"):
                    if (
                        existing.get("spelling")
                        and existing["spelling"] != row["spelling"]
                    ):
                        existing.update(
                            spelling="",
                            spelling_basis="",
                            spelling_note="同音有异拼，待核。",
                            spelling_conflict=True,
                        )
                    elif not existing.get("spelling"):
                        for key in ("spelling", "spelling_basis", "spelling_note"):
                            existing[key] = row[key]
            continue
        try:
            units = parse(sound)
            supported = len(units) == (
                len(row["text"]) if row["style"] == "connected" else 1
            )
        except ValueError:
            supported = False
        results[sound] = {**row, "supported": supported}
    return list(results.values())


@never_cache
@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([PreviewThrottle])
def accent_speech(request):
    return _accent_preview(request, check_only=False)


@never_cache
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([SupportThrottle])
def accent_speech_check(request):
    return support_result(_accent_preview(request, check_only=True))


def _accent_preview(request, *, check_only):
    if getattr(request, "station_key", None) != "pxm":
        return error("station", "此工具只在兴化语记提供。", status=404)
    if request.method == "GET":
        return Response(catalog())
    data = request.data
    if not isinstance(data, dict):
        return error("invalid", "请选择点位并输入要试读的字词。", status=400)
    raw_site, text = data.get("site"), data.get("text")
    notation, style = data.get("notation", "text"), data.get("style", "citation")
    expected = data.get("expected_ipa", "")
    if (
        not isinstance(raw_site, str)
        or not 0 < len(raw_site) <= 80
        or not isinstance(text, str)
        or not 0 < len(text.strip()) <= 256
        or not isinstance(expected, str)
        or len(expected) > 256
        or style not in ("citation", "connected")
        or notation not in ("text", "ipa", "pinyin")
    ):
        return error("invalid", "请选择点位、输入类型和读音语境。", status=400)
    city_word = raw_site == "putian-city-transcription"
    site = CITY_WORD if city_word else SITES.get(raw_site)
    projection = (
        PROJECTIONS.get(raw_site)
        if not site
        and isinstance(PROJECTIONS, dict)
        and raw_site.startswith("projection-")
        else None
    )
    if isinstance(projection, dict):
        target = projection.get("target")
        basis = projection.get("basis")
        if (
            projection.get("station") != request.station_key
            or not isinstance(target, str)
            or not target.strip()
            or data.get("dialect_code") != target
            or not isinstance(basis, str)
            or not basis.strip()
            or notation != "ipa"
            or style != "citation"
            or text != projection.get("ipa")
            or expected != text
        ):
            return error("mismatch", "推读仅支持已核对的本调对应。")
        site = Site(f"{target.split('.')[-1]} · 规则推导", target, basis, ())
    if not site:
        return error("missing_site", "该点位暂无有据可合成的字音。")
    if data.get("dialect_code", site.dialect_code) != site.dialect_code:
        return error("site_mismatch", "所选材料点位与口音不一致。")
    if style not in site.styles:
        return error("missing_context", "该点位缺可试读的整词连读记音。")
    if notation == "pinyin" and not site.legacy_places:
        return error(
            "missing_notation", "此点位支持本地点汉字或有出处的 IPA，暂未接入拼音。"
        )
    text = text.strip()
    automatic = None
    if projection:
        rows = (
            {
                "text": text,
                "ipa": text,
                "style": style,
                "sources": [site.detail],
                "evidence_type": "rule_projection",
            },
        )
    elif style == "connected":
        if notation != "text" or not 2 <= len(text) <= 24:
            return error(
                "missing_context", "请输入整词汉字，以便核对本点的实际连读记音。"
            )
        if city_word:
            row = city_transcription(data.get("reference"), normalize(expected))
            if (
                not row
                or row["text"] != text
                or data.get("dialect_code") != site.dialect_code
            ):
                return error("mismatch", "未核实本词的莆田城里连读记音。")
            rows = (row,)
        else:
            rows = dictionary_options(text)
    else:
        if notation == "text" and len(text) != 1:
            if expected or len(text) > 24:
                return error(
                    "missing_context", "逐字试音限 24 字。指定音标可直接试读。"
                )
            rows = ()
        else:
            rows = citation_options(site, text, notation)
    choices = attested_options(rows)
    if (
        not choices
        and not city_word
        and notation == "text"
        and not expected
        and len(text) > 1
    ):
        try:
            automatic = automatic_reading(
                text,
                site.dialect_code,
                site.legacy_places,
                style,
                connected_word=dictionary_options if style == "connected" else None,
            )
        except ReadingPlanError as exc:
            return error(
                exc.reason,
                (
                    "该处本点读音有多种，请指定音标或拼音。"
                    if exc.reason == "ambiguous"
                    else "该处缺已核实的本点读音，请指定音标或拼音。"
                ),
                [exc.text],
            )
        if automatic:
            try:
                parse(automatic.ipa)
                choices = [
                    {
                        "text": text,
                        "ipa": automatic.ipa,
                        "style": style,
                        "supported": True,
                        "reading_strategy": "dictionary_fallback",
                        "literary_fallback": automatic.literary,
                    }
                ]
            except ValueError:
                return error(
                    "unsupported_ipa", "已有同点记音，其中有暂未建模的音段或调值。"
                )
        elif style == "citation":
            return error("missing_context", "暂无这段文字的本点逐字试音资料。")
    if not choices:
        return error(
            "missing",
            f"{site.label}暂无这项{('连读' if style == 'connected' else '本调')}记音。",
            [text],
        )
    if expected:
        choices = [choice for choice in choices if normalize(expected) == choice["ipa"]]
        if not choices:
            return error("mismatch", "指定的音标与本点原词记音不一致。", [text])
    elif notation == "text" and style == "citation" and len(text) == 1:
        literary = [choice for choice in choices if choice.get("literary")]
        if (
            literary
            and len(literary) < len(choices)
            and not fixed_headword(text, site.dialect_code)
        ):
            choices = literary
    if len(choices) > 1:
        return error(
            "ambiguous", "此字词有多个已收读音，请选择要听的音标。", choices=choices
        )
    selected = choices[0]
    if not selected["supported"]:
        return error(
            "unsupported_ipa",
            "已有本点记音，其中有暂未建模的音段、调值或分节。",
            [selected["ipa"]],
        )
    units = parse(selected["ipa"])
    if check_only:
        return Response(
            {"supported": True, "ipa": selected["ipa"], "count": len(units)}
        )
    audio = synthesize(units, connected=style == "connected" and not automatic)
    ticket = uuid4()
    cache = caches["city_speech"]
    key = f"accent-{ticket.hex}"
    try:
        cache.set(key, audio, timeout=LIFETIME)
        if not cache.has_key(key):
            raise OSError
    except OSError:
        return error("unavailable", "试音暂存服务不可用。", status=503)
    path = reverse("accent-speech-audio", args=[ticket])
    return Response(
        dict(
            **selected,
            site=raw_site,
            label=site.label,
            dialect_code=site.dialect_code,
            audio_type="parametric_approximation",
            notice=NOTICE,
            human_verified=False,
            count=len(units),
            url=settings.PUBLIC_BACKEND_URL.rstrip("/") + path,
            expires_in=LIFETIME,
        )
    )


@never_cache
@require_safe
def playback(request, ticket):
    if getattr(request, "station_key", None) != "pxm":
        return HttpResponse(status=404)
    data = caches["city_speech"].get(f"accent-{ticket.hex}")
    return audio_response(request, data, "audio/wav")
