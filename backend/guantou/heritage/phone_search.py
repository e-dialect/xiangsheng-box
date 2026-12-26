"""Search a single Puxian point's public vocabulary by an opt-in short utterance."""

from collections import defaultdict
import os
from pathlib import Path
import re
import shutil
from threading import BoundedSemaphore

from django.conf import settings
from django.db.models import Exists, F, OuterRef, Q
from django.db.models.fields.json import KeyTextTransform
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from files.views import MAX_AUDIO_SIZE_BYTES
from guantou.models import Entry, EntryWriting, EvidenceLink, PronunciationVariant
from lexicon.accents import CHARACTER_SITES, visible_points
from lexicon.models import SourceRecord
from lexicon.queries import public_entries
from lexicon.sources import DICTIONARY, JMCH, LEGACY
from .models import Reading
from .phone_engine import (
    PXM_FILES,
    LIMIT_SECONDS,
    NoSignal,
    ctc_ranking,
    decode,
    engine,
    phone_runs,
    phones,
    source_segments,
)

_ONE_REQUEST = BoundedSemaphore(1)
_WORD = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]{2,6}")
PROBES = {"pig": "猪", "day": "日", "four": "四"}


class VoiceThrottle(UserRateThrottle):
    rate = "12/minute"
    scope = "pxm-phone-lookup"


def runtime(request):
    if getattr(request, "station_key", "") != "pxm":
        return None
    return local_runtime()


def local_runtime():
    """Called directly only after validating an explicit Puxian lookup scope."""
    if not PXM_FILES:
        return None
    path = getattr(settings, "HINGHWA_PHONE_MODEL_DIR", None)
    if path is None:
        path = os.environ.get("HINGHWA_PHONE_MODEL_DIR", "")
    if not path or not Path(path).is_absolute():
        return None
    if not all((Path(path) / name).is_file() for name in PXM_FILES):
        return None
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        ready = engine(str(path)).adapted
    except (ImportError, OSError, ValueError, RuntimeError):
        return None
    return (str(path), ffmpeg) if ready else None


# Only these preserved columns identify an exact geographic reading.
_WORD_COLUMNS = {
    "闽.莆仙.莆田.城里": {DICTIONARY: "莆田IPA", JMCH: "ipa", LEGACY: "standard_ipa"},
    "闽.莆仙.仙游.城关": {DICTIONARY: "仙游IPA"},
}
_CONTRACTION = re.compile(
    r"^(莆田、仙游|莆田|仙游)(?:大部分地区)?(?:均|都)?念合音[，。]"
)
_MAX_GROUP_WEIGHT = 80000
_NO_MATCH = "没有足够相近的候选。请核对口音和字词类型，或重新录音。"


def word_rows(site, ids, *, variant_ids=None):
    columns = _WORD_COLUMNS.get(site["code"], {})
    if not columns:
        return
    visible = public_entries(ids).filter(pk=OuterRef("pronunciation_variant__entry_id"))
    links = (
        EvidenceLink.objects.filter(
            Exists(visible),
            Q(
                evidence__sourcerecord__edition__scope_id=F(
                    "pronunciation_variant__dialect_id"
                )
            )
            | Q(
                evidence__sourcerecord__edition__scope_id=F(
                    "pronunciation_variant__dialect__parent_id"
                )
            )
            | Q(
                evidence__sourcerecord__edition__scope_id=F(
                    "pronunciation_variant__dialect__parent__parent_id"
                )
            ),
            evidence__sourcerecord__kind=SourceRecord.Kind.ENTRY,
            evidence__sourcerecord__edition__public=True,
            evidence__sourcerecord__edition__source__in=columns,
            pronunciation_variant__entry_id=F("evidence__sourcerecord__entry_id"),
            pronunciation_variant__dialect_id=site["id"],
            pronunciation_variant__status=PronunciationVariant.Status.REVIEWED,
            pronunciation_variant__ipa_context__in=("connected", "original"),
            pronunciation_variant__entry__status=Entry.Status.REVIEWED,
            pronunciation_variant__entry__entry_writings__is_current=True,
            pronunciation_variant__entry__entry_writings__relation_type=EntryWriting.RelationType.PRIMARY,
            pronunciation_variant__entry__entry_writings__status=EntryWriting.Status.REVIEWED,
            pronunciation_variant__entry__entry_writings__writing__text=F(
                "evidence__sourcerecord__headword"
            ),
        )
        .exclude(relation_type=EvidenceLink.RelationType.DISPUTES)
        .order_by()
    )
    if variant_ids is not None:
        links = links.filter(pronunciation_variant_id__in=variant_ids)
    # Select only the fields needed here. Keep private snapshots out of responses.
    raw = "evidence__sourcerecord__raw"
    fields = list(dict.fromkeys(columns.values()))
    readings = links.values_list(
        "evidence__sourcerecord__headword",
        "pronunciation_variant__ipa",
        "pronunciation_variant__plan_romanization",
        "pronunciation_variant__entry_id",
        "evidence__sourcerecord__edition__source",
        "evidence__sourcerecord__notes",
        *(KeyTextTransform(field, raw) for field in fields),
    )
    for word, ipa, spelling, entry, source, note, *values in readings.iterator(
        chunk_size=256
    ):
        if not _WORD.fullmatch(word) or not ipa or not ipa.strip():
            continue
        original = values[fields.index(columns[source])]
        if not isinstance(original, str) or original.strip() != ipa.strip():
            continue
        syllables = source_segments(ipa)
        if not syllables:
            continue
        if len(syllables) != len(word):
            # A shorter reading may be a documented contraction. A generic
            # note about a different possible pronunciation is insufficient.
            note_match = _CONTRACTION.match(note or "")
            if (
                len(syllables) != 1
                or len(word) != 2
                or not note_match
                or site["code"].split(".")[2] not in note_match[1]
            ):
                continue
        yield word, ipa, spelling, entry


def sites(ids, requested=None):
    available = visible_points(ids)
    locales = set(
        Reading.objects.filter(locality__in=CHARACTER_SITES)
        .exclude(ipa="")
        .values_list("locality", flat=True)
        .order_by()
        .distinct()
    )
    codes = dict.fromkeys(
        code
        for locality, code in CHARACTER_SITES.items()
        if locality in locales and code in available
    )
    results = []
    for code in codes:
        if requested is not None and code != requested:
            continue
        site = {
            "code": code,
            "label": " · ".join(code.split(".")[2:]),
            "id": available[code],
        }
        site["words"] = next(word_rows(site, ids), None) is not None
        results.append(site)
    return results


def lexemes(site, kind, ids):
    if kind == "word":
        yield from word_rows(site, ids)
    else:
        localities = [
            name for name, code in CHARACTER_SITES.items() if code == site["code"]
        ]
        readings = (
            Reading.objects.filter(locality__in=localities)
            .exclude(ipa="")
            .order_by("source_id")
        )
        for word, ipa, spelling in readings.values_list(
            "character", "ipa", "pinyin"
        ).iterator():
            if (
                len(word) == 1
                and _WORD.fullmatch(word * 2)
                and len(source_segments(ipa)) == 1
            ):
                yield word, ipa, spelling, None


def acoustic_gate(probs):
    runs = phone_runs(probs)
    path = tuple(token for token, _ in runs)
    if not path or len(path) > 30 or max(peak for _, peak in runs) < 0.55:
        raise NoSignal(_NO_MATCH)
    anchors = tuple(token for token, peak in runs if peak >= 0.75)
    # An inserted phone must have acoustic support somewhere in the clip.
    # Otherwise a frequent local affricate can win against an OOV fricative.
    supported = {i for i, peak in enumerate(probs.max(axis=0)) if peak >= 0.12}

    def accepts(seq):
        remaining = iter(seq)
        return (
            seq
            and len(seq) <= len(probs)
            and supported.issuperset(seq)
            and all(t in remaining for t in anchors)
        )

    return path, accepts


def accepted_sequences(probs, rough, path, groups):
    if not groups:
        raise NoSignal(_NO_MATCH)
    ranked = ctc_ranking(probs, sorted(groups, key=len))
    if not ranked:
        raise NoSignal(_NO_MATCH)
    ceiling, best = ranked[0]
    # Compare like with like: both sides marginalize CTC alignments. This
    # rejects markedly better out-of-vocabulary readings without guessing tone.
    reference = ctc_ranking(probs, [path])[0][0]
    if (
        reference - ceiling > max(4.5, 1.4 * len(best))
        or len(rough) > len(best) * 2 + 2
    ):
        raise NoSignal(_NO_MATCH)
    for score, seq in ranked[:4]:
        if score < ceiling - 6 or reference - score > max(4.5, 1.4 * len(seq)):
            continue
        yield seq


def rank_candidates(probs, rough, model, rows):
    path, accepts = acoustic_gate(probs)
    groups = defaultdict(dict)
    weights = defaultdict(int)
    projections = {}
    for word, ipa, spelling, entry_id in rows:
        if ipa not in projections:
            seq = phones(ipa, model.symbols)
            projections[ipa] = seq if accepts(seq) else ()
        seq = projections[ipa]
        if not seq:
            continue
        group = groups[seq]
        # Bound the work for every group, including a single written form
        # with many entries. Retain the bounded prefix for oversized groups.
        if weights[seq] > _MAX_GROUP_WEIGHT:
            continue
        if word not in group:
            group[word] = {"text": word, "entries": [], "forms": []}
            weights[seq] += len(word) + 30
        row = group[word]
        if entry_id and entry_id not in row["entries"]:
            row["entries"].append(entry_id)
            weights[seq] += 20
        form = {"ipa": ipa, "spelling": spelling}
        if len(word) > 1 and entry_id and len(source_segments(ipa)) < len(word):
            form["attested_contraction"] = True
        if form not in row["forms"]:
            row["forms"].append(form)
            weights[seq] += 50 + len(ipa) + len(spelling or "")
    suggestions = []
    budget = 0
    for seq in accepted_sequences(probs, rough, path, groups):
        group = groups[seq]
        budget += weights[seq]
        if suggestions and budget > _MAX_GROUP_WEIGHT:
            break
        suggestions.append(
            {
                "phones": "".join(model.labels[idx] for idx in seq),
                "homophones": len(group),
                "items": list(group.values()),
            }
        )
    return suggestions


def probe_clue(key, rough, probs, symbols):
    # Each diagnostic option requires an attested whole sequence and strong
    # ordered onset and nucleus. ZIPA often cannot separate these local sounds.
    if key == "pig" and re.fullmatch("t[yiu]", rough):
        options = {"y": "yu", "i": "i", "u": "u"}
        target = rough[1]
    elif key == "four" and re.fullmatch("[ɬθ][io]", rough):
        options = {"ɬ": "lateral", "θ": "dental"}
        target = rough[0]
    elif key == "day" and re.fullmatch("(tiʔ|liʔ?)", rough):
        options = {"t": "t", "l": "l"}
        target = rough[0]
    else:
        return None
    runs = [(i, p) for i, p in phone_runs(probs) if p >= 0.28]
    if [i for i, _ in runs] != [symbols[ch] for ch in rough] or min(
        p for _, p in runs[:2]
    ) < 0.60:
        return None
    strength = {ch: float(probs[:, symbols[ch]].max()) for ch in options}
    if any(
        peak > strength[target] * 0.45 for ch, peak in strength.items() if ch != target
    ):
        return None
    return options[target]


def identify(request, voice, uploaded, ids):
    kind = request.data.get("kind", "")
    code = request.data.get("accent", "")
    probe = request.data.get("prompt", "")
    if kind == "probe" and (not isinstance(probe, str) or probe not in PROBES):
        return Response({"message": "请选择可试听的题目。"}, status=400)
    if kind not in ("probe", "word", "character"):
        return Response({"message": "请选择单字或词语。"}, status=400)
    if not VoiceThrottle().allow_request(request, None) or not _ONE_REQUEST.acquire(
        False
    ):
        return Response({"message": "识别器正在忙，请稍后再试。"}, status=429)
    try:
        # A probe is evaluated blind; do not supply the profile or local lexicon.
        if kind != "probe":
            if not isinstance(code, str) or not code:
                return Response({"message": "请选择要辨听的口音。"}, status=422)
            choice = next(iter(sites(ids, requested=code)), None)
            if not choice or (kind == "word" and not choice["words"]):
                return Response(
                    {"message": "该口音暂无这种资料，请主动选择有资料的口音。"},
                    status=422,
                )
        content = uploaded.read(MAX_AUDIO_SIZE_BYTES + 1)
        if not content or len(content) > MAX_AUDIO_SIZE_BYTES:
            raise NoSignal("请录一段不超过 5 秒的声音。")
        folder, executable = voice
        pcm = decode(content, executable)
        model = engine(folder)
        probs, rough = model.infer(pcm)
        if kind == "probe":
            answer = probe_clue(probe, rough, probs, model.symbols)
            if not answer:
                raise NoSignal("这个音还分不清，请按自己的听感选，或换一个字试试。")
            return Response(
                {
                    "status": "clue",
                    "prompt": probe,
                    "option": answer,
                    "requires_confirmation": True,
                }
            )
        candidates = rank_candidates(probs, rough, model, lexemes(choice, kind, ids))
        return Response(
            {
                "status": "candidates",
                "kind": kind,
                "accent": choice["code"],
                "label": choice["label"],
                "candidates": candidates,
                "requires_confirmation": True,
                "transcribed": False,
                "segments": [],
            }
        )
    except NoSignal as error:
        if kind == "probe":
            return Response({"message": str(error), "manual_choice": True}, status=422)
        return Response({"message": str(error)}, status=422)
    except (OSError, ValueError, ImportError, RuntimeError):
        return Response({"message": "本地识别器暂不可用，可继续输入汉字。"}, status=503)
    finally:
        _ONE_REQUEST.release()
