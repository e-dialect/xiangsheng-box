"""Read-only availability of public material in a user-selected dialect."""

import os
from pathlib import Path
import shutil

from django.conf import settings
from django.db.models import Exists, F, OuterRef
from django.db.models.functions import Length
from django.http import Http404, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from exams.models import Question
from guantou.models import Entry, EntryWriting, PronunciationVariant
from heritage.models import Reading
from heritage.views import region
from localtools.accent_speech import CITY_WORD, SITES
from localtools.city_speech import enabled as city_enabled
from localtools.models import MaterialPack
from localtools.pinyin_coverage import shared_pinyin_code
from siteconfig.stations import effective_actions

from .accents import CHARACTER_SITES, visible_points
from .atlas import places_in_scope
from .queries import public_entries
from .views import requested_dialect, station_scope


def material_kinds(node, station):
    if not node:
        return set()
    # Mirror LocalToolPacks' explicit inheritance rules without serializing
    # guide contents, quiz questions or kinship graphs on every initial load.
    ancestors = set()
    parent = node.parent
    while parent and parent.pk not in ancestors:
        ancestors.add(parent.pk)
        parent = parent.parent
    packs = MaterialPack.objects.filter(
        active_revision__available=True,
        active_revision__published_at__isnull=False,
        active_revision__pack_id=F("pk"),
    )
    kinds = set(packs.filter(dialect=node).values_list("kind", flat=True))
    # Never inspect an ancestor quiz payload. Only these two material types
    # can be inherited by a child.
    missing = {MaterialPack.Kind.PINYIN, MaterialPack.Kind.KINSHIP} - kinds
    candidates = packs.filter(dialect_id__in=ancestors, kind__in=missing)
    for pk, kind, coverage, reference in candidates.values_list(
        "dialect_id",
        "kind",
        "active_revision__payload__also_for",
        "active_revision__payload__allow_as_reference",
    ):
        if (
            kind == MaterialPack.Kind.PINYIN
            and shared_pinyin_code(node, coverage, pk, station) is not None
        ) or (
            kind == MaterialPack.Kind.KINSHIP
            and reference is True
            and (station is None or pk in station)
        ):
            kinds.add(kind)
    return kinds


def dictionary_characters(scope):
    statuses = (Entry.Status.REVIEWED, Entry.Status.DISPUTED)
    forms = (
        EntryWriting.objects.filter(
            is_current=True,
            status__in=statuses,
        )
        .annotate(size=Length("writing__text"))
        .filter(size=1)
    )
    # This is an existence probe, not a character inventory. Check each
    # candidate by entry ID until the first visible character is found.
    entries = public_entries(scope).filter(status__in=statuses)
    readings = PronunciationVariant.objects.filter(
        Exists(entries.filter(pk=OuterRef("entry_id"))),
        Exists(forms.filter(entry_id=OuterRef("entry_id"))),
        status__in=statuses,
    ).exclude(
        ipa="", plan_romanization="", base_romanization="", surface_romanization=""
    )
    if scope is not None:
        readings = readings.filter(dialect_id__in=scope)
    return readings.exists()


def community_features(request, node, scope):
    try:
        root = region(request)
    except (LookupError, Http404):
        return {}
    if (
        scope is not None
        and root.pk not in scope
        and (not node or not node.qualified_code.startswith(root.qualified_code + "."))
    ):
        return {}
    actions = effective_actions(request, root.pk)
    correction = actions["correction"]
    if node and node.pk != root.pk and root.pk not in scope:
        correction = effective_actions(request, node.pk)["correction"]
    return {
        "hasHeritage": True,
        "hasSelfTest": actions["self_test"]
        and Question.objects.filter(visible=True).order_by()[19:20].exists(),
        "hasRewards": True,  # points() uses the region gate and authentication.
        "hasCorrections": correction,
        "hasEntryCreate": actions["entry_create"],
        "hasArticleRead": actions["article_read"],
        "hasArticleWrite": actions["article_write"],
        "hasCommentRead": actions["comment_read"],
        "hasCommentWrite": actions["comment_write"],
    }


def voice_files_present(request):
    # The translation endpoint loads and validates the acoustic model on use.
    # Check prerequisites here without importing the runtime or decoding audio.
    from heritage.phone_engine import PXM_FILES

    if getattr(request, "station_key", "") != "pxm":
        return False
    folder = getattr(settings, "HINGHWA_PHONE_MODEL_DIR", None)
    if folder is None:
        folder = os.environ.get("HINGHWA_PHONE_MODEL_DIR", "")
    return bool(
        folder
        and isinstance(PXM_FILES, dict)
        and PXM_FILES.keys() == {"puxian-ctc.onnx", "tokens.txt"}
        and Path(folder).is_absolute()
        and shutil.which("ffmpeg")
        and all((Path(folder) / file).is_file() for file in PXM_FILES)
    )


@never_cache
@require_safe
def capabilities(request):
    node, scope = requested_dialect(request)
    station = station_scope(request)
    kinds = material_kinds(node, station)
    places = places_in_scope(station).filter(
        longitude__isnull=False,
        latitude__isnull=False,
    )
    if scope is None:
        places = places.filter(dialects__isnull=False)
    else:
        places = places.filter(dialects__pk__in=scope)
    points = visible_points(scope)
    locales = [locality for locality, code in CHARACTER_SITES.items() if code in points]
    characters = Reading.objects.filter(locality__in=locales).exclude(ipa="", pinyin="")
    city = bool(CITY_WORD.dialect_code in points and city_enabled(request))
    # Match the public accent-speech endpoint's deployment gate, including
    # installations with parameter synthesis but no external city provider.
    accents = getattr(request, "station_key", None) == "pxm" and any(
        site.dialect_code in points for site in (*SITES.values(), CITY_WORD)
    )
    probe_voice = request.GET.get("voice") == "1"
    lookup_ready = bool(locales) and voice_files_present(request)
    has_ipa = (probe_voice or lookup_ready) and characters.exclude(ipa="").exists()
    voice = False
    if probe_voice and has_ipa:
        from heritage.phone_search import runtime

        voice = bool(runtime(request))
    return JsonResponse(
        {
            "dialect": (
                {
                    "id": node.pk,
                    "name": node.name,
                    "qualified_code": node.qualified_code,
                }
                if node
                else None
            ),
            "hasAtlas": places.exists(),
            "hasAccents": len(points) >= 2,
            "hasReadingScheme": MaterialPack.Kind.PINYIN in kinds,
            "hasKinship": MaterialPack.Kind.KINSHIP in kinds,
            "hasQuiz": MaterialPack.Kind.QUIZ in kinds,
            "hasCharacterReadings": has_ipa
            or characters.exists()
            or dictionary_characters(scope),
            "hasVoiceModel": voice,
            "hasVoiceLookup": voice or (lookup_ready and has_ipa),
            "hasTtsVoices": city or accents,
            "hasCityTts": city,
            "hasAccentTts": accents,
            "hasHeritage": False,
            "hasSelfTest": False,
            "hasRewards": False,
            "hasCorrections": False,
            "hasEntryCreate": False,
            "hasArticleRead": False,
            "hasArticleWrite": False,
            "hasCommentRead": False,
            "hasCommentWrite": False,
            **community_features(request, node, scope),
        }
    )
