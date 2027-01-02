"""Opt-in short-sound lookup. Cache lexical pointers only, never waveforms or requests."""

from collections import defaultdict
from functools import lru_cache
from heapq import nsmallest
from itertools import islice
from struct import Struct
import re

from django.conf import settings
from django.core.files.uploadhandler import MemoryFileUploadHandler
from django.db.models import Exists, OuterRef, Prefetch, Value
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from files.views import validate_audio_format
from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    PronunciationVariant,
    RecordingEntryLink,
)
from guantou.reading_scope import reading_subtree
from guantou.v2_serializers import EntryCardSerializer
from guantou.v2_views import public_concept_links
from guantou.orthography import public_books
from guantou.reading_scheme import display_plan_note
from lexicon.atlas import public_audio
from lexicon.credits import public_note
from lexicon.accents import CHARACTER_SITES, visible_points
from guantou.search_profiles.bm25_index import reviewed
from guantou.search_profiles.revision import revision
from utils.exceptions.types.bad_request import BadRequestException

from . import phone_search as audio
from .models import Reading
from .phone_engine import LIMIT_SECONDS, NoSignal, phones, source_segments

_MAX_ITEMS = 48
_MAX_ROWS = 256
_MEMBER = Struct("<qq")  # dialect and signed reading ID, including BigAutoField
_WORD = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]{1,6}")


class GuestVoiceThrottle(SimpleRateThrottle):
    rate = "6/minute"
    scope = "pxm-guest-phone"

    def get_cache_key(self, request, view):
        # Apply both limits independently. Rotating visitor IDs cannot reset
        # the peer budget. Do not trust arbitrary X-Forwarded-For headers.
        if view == "peer":
            key = request.META.get("REMOTE_ADDR") or "unknown"
        else:
            key = getattr(request, "_visitor_id", None)
            if not key:
                return None
        return f"{self.scope}:{view}:{key}"


def _scope(request, ids):
    value = request.query_params.get("dialect_id")
    mode = request.query_params.get("dialect_scope", "subtree")
    if mode not in {"exact", "subtree"}:
        return set()
    if not value:
        return ids if request.station_key == "pxm" and value is None else set()
    if not re.fullmatch("[0-9]{1,19}", value) or int(value) not in ids:
        return set()
    if mode == "exact":
        return {int(value)}
    node = Dialect.objects.filter(pk=int(value)).first()
    return set(reading_subtree(node, ids)) if node else set()


def _variants(ids, scope):
    return (
        PronunciationVariant.objects.filter(
            Exists(
                reviewed(ids).filter(
                    pk=OuterRef("entry_id"), status=Entry.Status.REVIEWED
                )
            ),
            entry__entry_writings__is_current=True,
            entry__entry_writings__relation_type=EntryWriting.RelationType.PRIMARY,
            entry__entry_writings__status=EntryWriting.Status.REVIEWED,
            status=PronunciationVariant.Status.REVIEWED,
            dialect_id__in=scope,
        )
        .exclude(ipa="")
        .order_by()
    )


def _localities(scope):
    points = visible_points(scope)
    return {
        key: points[code] for key, code in CHARACTER_SITES.items() if code in points
    }


def _revision():
    # The random SQLite token changes even on bulk edits that skip auto_now.
    # Without verified triggers, don't reuse a previous projection.
    return revision() or object()


class CompiledPhoneLexicon:
    """Positive IDs are V2 variants, negative IDs are supplementary readings."""

    def __init__(self, ids, symbols):
        self.buckets = defaultdict(lambda: defaultdict(bytearray))
        rows = _variants(ids, ids).values_list("pk", "dialect_id", "ipa")
        for pk, dialect, ipa in rows.iterator():
            if seq := phones(ipa, symbols):
                self.buckets[seq[0]][bytes(seq)].extend(_MEMBER.pack(dialect, pk))
        sites = _localities(ids)
        rows = (
            Reading.objects.filter(locality__in=sites)
            .order_by()
            .values_list("pk", "locality", "ipa", "character")
        )
        for pk, site, ipa, char in rows.iterator():
            if (
                len(char) == 1
                and len(source_segments(ipa)) == 1
                and (seq := phones(ipa, symbols))
            ):
                self.buckets[seq[0]][bytes(seq)].extend(_MEMBER.pack(sites[site], -pk))

    def rank(self, probs, rough, scope):
        path, accept = audio.acoustic_gate(probs)
        peaks = probs.max(axis=0)

        def candidates():
            for token, bucket in self.buckets.items():
                if peaks[token] < 0.12:
                    continue
                for key, members in bucket.items():
                    if accept(key) and any(
                        point in scope for point, _ in _MEMBER.iter_unpack(members)
                    ):
                        yield tuple(key)

        # Apply scope before either cap. A noisy clip or large homophone set
        # must not require materializing every candidate just to take 256.
        choices = nsmallest(
            _MAX_ROWS,
            candidates(),
            key=lambda seq: (seq != path, abs(len(seq) - len(path)), seq),
        )
        for seq in audio.accepted_sequences(probs, rough, path, choices):
            members = self.buckets[seq[0]][bytes(seq)]
            ids = (pk for point, pk in _MEMBER.iter_unpack(members) if point in scope)
            yield seq, list(islice(ids, _MAX_ROWS))


@lru_cache(maxsize=1)
def _compiled(ids, inventory, revision):
    return CompiledPhoneLexicon(ids, dict(inventory))


def _attested(rows, ids):
    """Only an explicit source note can authorize a two-character contraction."""
    mismatches = defaultdict(list)
    for pk, dialect, word, ipa, *_ in rows:
        if len(word) == 2 and len(source_segments(ipa)) == 1:
            mismatches[dialect].append(pk)
    proofs = set()
    if mismatches:
        for code, point in visible_points(ids).items():
            if point in mismatches:
                for word, ipa, _, entry in audio.word_rows(
                    {"id": point, "code": code}, ids, variant_ids=mismatches[point]
                ):
                    proofs.add((point, entry, word, ipa))
    return proofs


def _matches(ranked, model, ids, scope):
    """Do not trust cached IDs for authorization, content or geography."""
    targets = {pk: seq for seq, members in ranked for pk in members}
    rows = list(
        _variants(ids, scope)
        .filter(pk__in=[i for i in targets if i > 0])
        .values_list(
            "pk",
            "dialect_id",
            "entry__entry_writings__writing__text",
            "ipa",
            "plan_romanization",
            "entry_id",
        )
    )
    proofs = _attested(rows, ids)
    for pk, dialect, word, ipa, spelling, entry in rows:
        if not _WORD.fullmatch(word) or phones(ipa, model.symbols) != targets[pk]:
            continue
        contraction = (dialect, entry, word, ipa) in proofs
        if not contraction and len(source_segments(ipa)) != len(word):
            continue
        yield targets[pk], dialect, word, ipa, spelling, entry, pk, contraction
    legacy = [-i for i in targets if i < 0]
    if legacy:
        sites = _localities(scope)
        for row in Reading.objects.filter(pk__in=legacy, locality__in=sites):
            if (
                len(row.character) == 1
                and _WORD.fullmatch(row.character)
                and len(source_segments(row.ipa)) == 1
                and phones(row.ipa, model.symbols) == targets[-row.pk]
            ):
                yield targets[-row.pk], sites[
                    row.locality
                ], row.character, row.ipa, row.pinyin, None, None, False


class VoiceEntryCardSerializer(EntryCardSerializer):
    # A result needs only the matched public readings. Do not expose nested
    # editor identities, or fetch per-card annotations for every homophone.
    pronunciation_variants = serializers.SerializerMethodField()

    class Meta(EntryCardSerializer.Meta):
        fields = (
            "id",
            "summary",
            "identity_note",
            "display_writing",
            "display_writings",
            "pronunciation_variants",
            "book_sources",
            "concepts",
            "public_recordings",
        )

    def get_pronunciation_variants(self, obj):
        return [
            {
                "id": row.pk,
                "ipa": row.ipa,
                "ipa_context": row.ipa_context,
                "dialect": {
                    "id": row.dialect_id,
                    "qualified_code": row.dialect.qualified_code,
                },
                "reading_type": row.reading_type,
                "status": row.status,
                "plan_romanization": row.plan_romanization,
                "plan_version": row.plan_version,
                "plan_note": public_note(display_plan_note(row)),
            }
            for row in obj.pronunciation_variants.all()
            if row.pk in self.context["variants"] and row.status == "reviewed"
        ]


def _cards(matches, ids):
    entries = {row[5] for row in matches if row[5]}
    variants = {row[6] for row in matches if row[6]}
    cards = {}
    # Keep the shared card contract and credit redaction, but load only
    # reviewed display facts and avoid per-entry user/evidence annotations.
    clips = (
        RecordingEntryLink.objects.filter(
            recording__in=public_audio(ids),
            sense__bound_pronunciation_id__in=variants,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )
        .select_related("recording", "sense")
        .annotate(public_clip=Value(True))
    )
    senses = EntrySense.objects.filter(
        status=EntrySense.Status.REVIEWED
    ).prefetch_related(Prefetch("concept_links", queryset=public_concept_links()))
    rows = list(
        reviewed(ids)
        .filter(pk__in=entries, status=Entry.Status.REVIEWED)
        .prefetch_related(
            Prefetch(
                "entry_writings",
                queryset=EntryWriting.objects.filter(
                    is_current=True, status=EntryWriting.Status.REVIEWED
                ).select_related("writing"),
            ),
            Prefetch(
                "pronunciation_variants",
                queryset=PronunciationVariant.objects.filter(
                    pk__in=variants, status=PronunciationVariant.Status.REVIEWED
                ).select_related("dialect__parent__parent__parent__parent__parent"),
            ),
            Prefetch("senses", queryset=senses),
            Prefetch(
                "dictionary_records",
                queryset=public_books().filter(edition__scope_id__in=ids),
                to_attr="public_book_sources",
            ),
            Prefetch(
                "recording_links", queryset=clips, to_attr="available_recording_links"
            ),
        )
    )
    serialized = VoiceEntryCardSerializer(
        rows, many=True, context={"variants": variants}
    ).data
    for entry, card in zip(rows, serialized, strict=True):
        bindings = {
            link.recording_id: link.sense.bound_pronunciation_id
            for link in entry.available_recording_links
            if link.sense_id
        }
        cards[entry.pk] = card, bindings
    return cards


def _rank_items(items, preferred):
    # Present one representative per attested plan tone first, without
    # interpreting the query waveform as evidence for any particular tone.
    items.sort(
        key=lambda x: (
            not x["recording_ids"],
            x["dialect_id"] != preferred,
            not (x["entry"] or {}).get("concepts"),
            not x["entry_id"],
            x["entry_id"] or 0,
            x["text"],
        )
    )
    seen = set()
    first, rest = [], []
    for item in items:
        key = item["tone"]
        (first if key not in seen else rest).append(item)
        seen.add(key)
    return (first + rest)[:_MAX_ITEMS]


def candidates(model, probs, rough, ids, scope, preferred):
    index = _compiled(frozenset(ids), tuple(model.symbols.items()), _revision())
    ranked = list(index.rank(probs, rough, scope))
    matches = list(_matches(ranked, model, ids, scope))
    cards = _cards(matches, ids)
    labels = dict(
        Dialect.objects.filter(pk__in={row[1] for row in matches}).values_list(
            "pk", "name"
        )
    )
    items = defaultdict(list)
    covered = set()
    for seq, dialect, word, ipa, spelling, entry, pk, contraction in matches:
        key = (dialect, word, ipa)
        if not entry and key in covered:
            continue
        covered.add(key)
        card, bindings = cards.get(entry, (None, {}))
        recordings = []
        if entry:
            if (
                not card
                or not any(w["text"] == word for w in card["display_writings"])
                or not any(
                    v["id"] == pk and v["ipa"] == ipa and v["dialect"]["id"] == dialect
                    for v in card["pronunciation_variants"]
                )
            ):
                continue
            recordings = [
                clip["id"]
                for clip in card["public_recordings"]
                if clip["usage_dialect"]["id"] == dialect
                and bindings.get(clip["id"]) == pk
            ]
        tone = re.fullmatch(r"[a-zⁿ]+([1-7])", spelling) if entry else None
        items[seq].append(
            {
                "text": word,
                "ipa": ipa,
                "spelling": spelling,
                "tone": tone[1] if tone else "",
                "entry_id": entry,
                "entry": card,
                "variant_id": pk,
                "recording_ids": recordings,
                "dialect_id": dialect,
                "label": labels[dialect],
                "attested_contraction": contraction,
                "match_info": {"kind": "voice_ctc", "label": "近音候选"},
            }
        )
    return [
        {
            "phones": "".join(model.labels[token] for token in seq),
            "homophones": len(items[seq]),
            "items": _rank_items(items[seq], preferred),
        }
        for seq, _ in ranked
        if items[seq]
    ]


def lookup(request, ids, version):
    scope = _scope(request, ids)
    runtime = audio.local_runtime() if scope else None
    if request.method in {"GET", "HEAD"}:
        if not runtime or not (
            _variants(ids, scope).exists()
            or Reading.objects.filter(locality__in=_localities(scope))
            .exclude(ipa="")
            .exists()
        ):
            return Response({"voice": {"puxian": "unavailable"}})
        return Response(
            {
                "phone_search": {
                    "lookup": True,
                    "max_seconds": LIMIT_SECONDS,
                    "model": version,
                    "attribution": "兴化语记莆仙短音识别 · 基于 AnySpeech ZIPA Small 改训 · CC BY 4.0",
                    "model_source": "https://huggingface.co/anyspeech/zipa-small-crctc-300k",
                    "license": "https://creativecommons.org/licenses/by/4.0/",
                }
            }
        )
    unavailable = Response(
        {"message": "本站暂未启用听音查词，请输入文字或近音。"}, status=503
    )
    if not runtime:
        return unavailable
    if request.content_type.partition(";")[0].lower() != "multipart/form-data":
        return Response({"message": "请选择支持的录音文件"}, status=400)
    allowed = (
        audio.VoiceThrottle().allow_request(request, None)
        if request.user.is_authenticated and request.user.is_active
        else all(
            GuestVoiceThrottle().allow_request(request, key)
            for key in ("peer", "visitor")
        )
    )
    if not allowed or not audio._ONE_REQUEST.acquire(False):
        return Response({"message": "识别器正在忙，请稍后再试。"}, status=429)
    try:
        # The normal Django fallback spills large uploads to disk. Disable
        # that fallback and reject oversized bodies before multipart parsing.
        size = int(request.META.get("CONTENT_LENGTH") or 0)
        if not 0 < size <= settings.FILE_UPLOAD_MAX_MEMORY_SIZE:
            return Response({"message": "请录一段不超过 5 秒的声音。"}, status=413)
        request._request.upload_handlers = [MemoryFileUploadHandler(request._request)]
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"message": "请选择支持的录音文件"}, status=400)
        validate_audio_format(uploaded)
        primary = request.data.get("preferred_dialect_id", "")
        preferred = int(primary) if re.fullmatch("[0-9]{1,19}", str(primary)) else None
        folder, executable = runtime
        pcm = audio.decode(uploaded.read(), executable)
        model = audio.engine(folder)
        probs, rough = model.infer(pcm)
        groups = candidates(model, probs, rough, ids, scope, preferred)
        if not groups:
            raise NoSignal(audio._NO_MATCH)
        return Response(
            {
                "kind": "lookup",
                "status": "candidates",
                "candidates": groups,
                "transcribed": False,
                "requires_confirmation": True,
            }
        )
    except BadRequestException as error:
        return Response({"message": error.msg}, status=400)
    except NoSignal as error:
        return Response({"message": str(error)}, status=422)
    except (OSError, ValueError, ImportError, RuntimeError):
        return unavailable
    finally:
        audio._ONE_REQUEST.release()
