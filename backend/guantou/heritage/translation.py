"""Station-scoped reference readings and opt-in local speech adapters."""

import json
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.db.models import Exists, OuterRef
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from files.views import (
    MAX_AUDIO_SIZE_BYTES,
    validate_audio_format,
)
from guantou.character_readings import single_character_evidence
from guantou.dialect_codes import resolve_dialect
from guantou.models import (
    Entry,
    EntryWriting,
    PronunciationVariant,
    RecordingEntryLink,
)
from guantou.reading_scheme import display_plan_note
from lexicon.atlas import public_audio
from lexicon.credits import public_note
from lexicon.models import SourceRecord
from lexicon.queries import public_entries
from siteconfig.stations import root_for
from utils.exceptions.types.bad_request import BadRequestException
from . import phone_search
from .phone_engine import PXM_VERSION

MAX_TEXT = 64
MAX_WORD = 8
MAX_ADAPTER_OUTPUT = 4096
ADAPTER_TIMEOUT = 8
MODES = ("mandarin", "puxian")
HAN = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\U00020000-\U000323AF]+")


def dialect_ids(request):
    try:
        root = root_for("pxm")
    except LookupError:
        return set()
    if root is None:
        return set()
    ids = set(root.descendant_ids())
    station_scope = getattr(request, "station_scope_ids", None)
    return ids if station_scope is None else ids.intersection(station_scope)


def adapter_settings():
    configured = getattr(settings, "HINGHWA_TRANSLATION_LOCAL_ASR", None)
    if configured is None:
        configured = os.environ.get("HINGHWA_TRANSLATION_LOCAL_ASR", "")
    if isinstance(configured, str):
        try:
            configured = json.loads(configured)
        except ValueError:
            return {}
    return configured if isinstance(configured, dict) else {}


def local_command(commands, station, mode):
    station_commands = commands.get(station)
    if not isinstance(station_commands, dict):
        return None
    argv = station_commands.get(mode)
    if (
        not isinstance(argv, list)
        or not argv
        or len(argv) > 20
        or any(not isinstance(arg, str) or not arg or "\x00" in arg for arg in argv)
    ):
        return None
    executable = Path(argv[0])
    if (
        not executable.is_absolute()
        or not executable.is_file()
        or not os.access(executable, os.X_OK)
    ):
        return None
    return argv


def available_commands(request, ids):
    if not ids:
        return {}
    adapters = adapter_settings()
    station = getattr(request, "station_key", "general")
    return {mode: local_command(adapters, station, mode) for mode in MODES}


def normalized_query(value):
    if (
        not isinstance(value, str)
        or len(value) > MAX_TEXT * 2
        or any(
            unicodedata.category(char) == "Cc" and not char.isspace() for char in value
        )
    ):
        return None
    value = " ".join(unicodedata.normalize("NFC", value).split())
    return value if 0 < len(value) <= MAX_TEXT and HAN.search(value) else None


def region_label(code):
    if code.startswith("闽.莆仙."):
        return " · ".join(code.split(".")[2:])
    return "莆仙话" if code == "闽.莆仙" else code


def playable_readings(surfaces, ids, points=None):
    # An entry can be attributed to a broad region even when the recording
    # belongs to a single town. Filter the evidence, not just the entry.
    points = ids if points is None else points
    source = SourceRecord.objects.filter(entry_id=OuterRef("entry_id"))
    writings = (
        EntryWriting.objects.filter(
            writing__text__in=surfaces,
            is_current=True,
            status=EntryWriting.Status.REVIEWED,
            entry_id__in=public_entries(ids),
            entry__status=Entry.Status.REVIEWED,
        )
        .filter(~Exists(source) | Exists(source.filter(edition__public=True)))
        .exclude(relation_type=EntryWriting.RelationType.DISPUTED)
        .values(
            "entry_id",
            "writing__text",
            "entry__summary",
        )
        .order_by("writing__text", "entry_id")
        .distinct()
    )
    selected = defaultdict(list)
    entries = set()
    for writing in writings.iterator(chunk_size=200):
        candidates = selected[writing["writing__text"]]
        candidates.append(writing)
        entries.add(writing["entry_id"])
    variants = defaultdict(list)
    for variant in (
        PronunciationVariant.objects.filter(
            entry_id__in=entries,
            dialect_id__in=points,
            status=PronunciationVariant.Status.REVIEWED,
        )
        .select_related("dialect__parent__parent__parent__parent")
        .order_by("id")
    ):
        data = variants[variant.entry_id]
        if len(data) < 8:
            data.append(
                {
                    "dialect": region_label(variant.dialect.qualified_code),
                    "dialect_code": variant.dialect.qualified_code,
                    "ipa": variant.ipa,
                    "romanization": (
                        variant.plan_romanization
                        if variant.plan_version
                        else (variant.surface_romanization or variant.base_romanization)
                    ),
                    "plan_version": variant.plan_version,
                    "plan_romanization": variant.plan_romanization,
                    "plan_note": public_note(display_plan_note(variant)),
                    "ipa_context": variant.ipa_context,
                    "base_romanization": variant.base_romanization,
                    "surface_romanization": variant.surface_romanization,
                    "reading_type": variant.get_reading_type_display(),
                }
            )
    recordings = defaultdict(list)
    for link in (
        RecordingEntryLink.objects.filter(
            entry_id__in=entries,
            is_current=True,
            status=RecordingEntryLink.Status.ACCEPTED,
            role=RecordingEntryLink.Role.PRIMARY,
            recording_id__in=public_audio(points),
        )
        .select_related("recording__usage_dialect__parent__parent__parent__parent")
        .defer("recording__metadata")
        .order_by("recording_id")
    ):
        data = recordings[link.entry_id]
        recording = link.recording
        if len(data) < 3:
            data.append(
                {
                    "id": recording.pk,
                    "recording_type": recording.recording_type,
                    "local_media_id": recording.media_id,
                    "dialect": region_label(recording.usage_dialect.qualified_code),
                    "dialect_code": recording.usage_dialect.qualified_code,
                }
            )
    result = {
        surface: [
            {
                "id": row["entry_id"],
                "summary": public_note(row["entry__summary"])[:200],
                "readings": variants[row["entry_id"]],
                "recordings": recordings[row["entry_id"]],
            }
            for row in rows
            if variants[row["entry_id"]] or recordings[row["entry_id"]]
        ][:5]
        for surface, rows in selected.items()
    }
    characters = {text for text in surfaces if len(text) == 1 and HAN.fullmatch(text)}
    for char, citations in single_character_evidence(characters, points).items():
        readings = []
        for row in citations:
            code = row["dialect"]["qualified_code"]
            readings.append(
                {
                    **row,
                    "dialect": region_label(code),
                    "dialect_code": code,
                    "romanization": row["plan_romanization"],
                }
            )
        result.setdefault(char, []).append(
            {
                "id": None,
                "kind": "citation",
                "summary": "单字本调",
                "readings": readings,
                "recordings": [],
            }
        )
    return result


def lookup(text, ids, points=None):
    candidates = {text}
    runs = list(HAN.finditer(text))
    for match in runs:
        run = match.group()
        for start in range(len(run)):
            candidates.update(
                run[start:end]
                for end in range(start + 1, min(start + MAX_WORD, len(run)) + 1)
            )
    matches = playable_readings(candidates, ids, points) if ids else {}
    if matches.get(text):
        return {
            "status": "exact",
            "segments": [{"text": text, "matches": matches[text]}],
        }
    segments = []
    cursor = 0
    for match in runs:
        if cursor < match.start():
            segments.append({"text": text[cursor : match.start()], "matches": []})
        run = match.group()
        position = 0
        while position < len(run):
            end = min(position + MAX_WORD, len(run))
            while end > position + 1 and not matches.get(run[position:end]):
                end -= 1
            surface = run[position:end]
            segments.append({"text": surface, "matches": matches.get(surface, [])})
            position = end
        cursor = match.end()
    if cursor < len(text):
        segments.append({"text": text[cursor:], "matches": []})
    if not any(segment["matches"] for segment in segments):
        return {"status": "no_match", "segments": []}
    merged = []
    for segment in segments:
        if merged and not segment["matches"] and not merged[-1]["matches"]:
            merged[-1]["text"] += segment["text"]
        else:
            merged.append(segment)
    return {"status": "partial", "segments": merged}


def recognize(command, uploaded):
    data = uploaded.read(MAX_AUDIO_SIZE_BYTES + 1)
    if not data or len(data) > MAX_AUDIO_SIZE_BYTES:
        return None
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                command,
                input=data,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=ADAPTER_TIMEOUT,
                check=False,
                env={"PATH": os.defpath, "LANG": "C.UTF-8"},
            )
            if result.returncode:
                return None
            output.seek(0)
            body = output.read(MAX_ADAPTER_OUTPUT + 1)
        if len(body) > MAX_ADAPTER_OUTPUT:
            return None
        response = json.loads(body)
        return (
            normalized_query(response.get("text"))
            if isinstance(response, dict)
            else None
        )
    except (OSError, UnicodeError, ValueError, subprocess.TimeoutExpired):
        return None


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def translate(request):
    if request.query_params.get("lookup") == "1":
        # Never route an opt-in search sample to configured transcription adapters.
        from .smart_voice import lookup

        # The station middleware has already resolved this physical subtree.
        scope = getattr(request, "station_scope_ids", None)
        ids = (
            scope
            if request.station_key == "pxm" and scope is not None
            else dialect_ids(request)
        )
        return lookup(request, ids, PXM_VERSION)
    ids = dialect_ids(request)
    commands = available_commands(request, ids)
    authenticated = request.user.is_authenticated and request.user.is_active
    if request.method == "GET":
        voice = phone_search.runtime(request) if ids else None
        search = {}
        if voice and (choices := phone_search.sites(ids)):
            search = {
                "phone_search": {
                    "sites": choices,
                    "max_seconds": phone_search.LIMIT_SECONDS,
                    "prompts": phone_search.PROBES,
                    "model": PXM_VERSION,
                    "attribution": "兴化语记莆仙短音识别 · 基于 AnySpeech ZIPA Small 改训 · CC BY 4.0",
                    "model_source": "https://huggingface.co/anyspeech/zipa-small-crctc-300k",
                    "license": "https://creativecommons.org/licenses/by/4.0/",
                }
            }
        return Response(
            {
                **search,
                "text_lookup": bool(ids),
                "max_characters": MAX_TEXT,
                "voice": {
                    mode: (
                        "unavailable"
                        if not commands.get(mode) and not (mode == "puxian" and search)
                        else "available" if authenticated else "login_required"
                    )
                    for mode in MODES
                },
            }
        )
    if not ids:
        return Response({"message": "当前站点没有可用的莆仙读音资料"}, status=503)
    if request.content_type.partition(";")[0].strip().lower() != "multipart/form-data":
        value = (
            normalized_query(request.data.get("text"))
            if isinstance(request.data, dict)
            else None
        )
        if value is None:
            return Response(
                {"message": f"请输入 1–{MAX_TEXT} 个字符，至少包含一个汉字"}, status=400
            )
        code = request.data.get("accent", "")
        if not isinstance(code, str) or len(code) > 120 or code.count(".") > 8:
            return Response({"message": "请选择有效的莆仙口音"}, status=400)
        if not code:
            return Response({"text": value, **lookup(value, ids)})
        point = resolve_dialect(code)
        if not point or point.pk not in ids:
            return Response({"message": "本站没有这个口音，请重新选择"}, status=400)
        return Response(
            {
                "text": value,
                "accent": point.qualified_code,
                "label": region_label(point.qualified_code),
                **lookup(value, ids, ids.intersection(point.descendant_ids())),
            }
        )
    mode = request.query_params.get("mode", "puxian")
    if mode not in MODES:
        return Response({"message": "语音识别模式无效"}, status=400)
    command = commands.get(mode)
    voice = phone_search.runtime(request) if mode == "puxian" else None
    is_phone_search = voice is not None
    if not command and not is_phone_search:
        return Response({"message": "本站暂未启用本地语音识别"}, status=503)
    if not authenticated:
        return Response({"message": "请登录后使用语音识别"}, status=401)
    uploaded = request.FILES.get("file")
    if not uploaded:
        return Response({"message": "请选择支持的录音文件"}, status=400)
    try:
        validate_audio_format(uploaded)
    except BadRequestException as exc:
        return Response({"message": exc.msg}, status=400)
    if is_phone_search:
        return phone_search.identify(request, voice, uploaded, ids)
    text = recognize(command, uploaded)
    if text is None:
        return Response(
            {"message": "本地识别暂未返回可核对的文字，请尝试输入汉字"}, status=422
        )
    if mode == "mandarin":
        return Response({"text": text, "transcribed": True, **lookup(text, ids)})
    return Response(
        {"text": text, "transcribed": True, "status": "transcribed", "segments": []}
    )
