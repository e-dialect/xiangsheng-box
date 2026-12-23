"""A public lookup by exact written character, independent of the viewer."""

import re
import unicodedata
from collections import defaultdict

from django.db.models import Prefetch, Q
from rest_framework.exceptions import ValidationError

from siteconfig.stations import scoped
from lexicon.sources import public_evidence_citation
from lexicon.credits import public_note
from .character_register import reading_register_fields
from .pronunciation_register import reading_register_annotations
from .shared_serializers import DialectRefSerializer
from .reading_scheme import display_plan_note, has_shared_contour

from .models import (
    Entry,
    EntryWriting,
    EvidenceLink,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)


def character_kind(char):
    if char == "〇" or unicodedata.name(char, "").startswith(
        ("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH")
    ):
        return "han"
    return (
        "separator"
        if char.isspace() or unicodedata.category(char).startswith("P")
        else "other"
    )


def single_character_evidence(characters, scope):
    """Keep the original point's citation readings apart from lexical claims."""
    from heritage.models import Reading
    from lexicon.accents import CHARACTER_SITES, visible_points
    from .models import Dialect

    found = defaultdict(list)
    rows = list(
        Reading.objects.filter(
            Q(character__in=characters) | Q(traditional__in=characters),
            locality__in=CHARACTER_SITES,
        ).order_by("source_id")
    )
    if not rows:
        return found
    points = visible_points(scope)
    used = {points.get(CHARACTER_SITES[row.locality]) for row in rows}
    dialects = {
        row.pk: dict(DialectRefSerializer(row).data)
        for row in Dialect.objects.filter(pk__in=used).select_related(
            "parent__parent__parent"
        )
    }
    for row in rows:
        point_id = points.get(CHARACTER_SITES[row.locality])
        if point_id not in dialects:
            continue
        item = {
            "id": row.pk,
            "dialect": dialects[point_id],
            "ipa": row.ipa,
            "ipa_context": "citation",
            **reading_register_fields(row),
            "plan_romanization": (
                row.pinyin if re.fullmatch(r"[a-zA-Z]+ⁿ?[1-7]", row.pinyin) else ""
            ),
        }
        for char in characters.intersection({row.character, row.traditional}):
            found[char].append(item)
    return found


def lookup_characters(text, public_entries, scope=None):
    if not text.strip() or len(text) > 32:
        raise ValidationError({"text": "请输入 1 至 32 个字符"})

    characters = {char for char in text if character_kind(char) == "han"}
    single = single_character_evidence(characters, scope)
    public_statuses = (Entry.Status.REVIEWED, Entry.Status.DISPUTED)
    writings = EntryWriting.objects.filter(
        is_current=True, status__in=public_statuses
    ).select_related("writing")
    variants = (
        scoped(
            PronunciationVariant.objects.filter(status__in=public_statuses),
            "dialect_id",
        )
        .select_related("dialect__parent__parent__parent")
        .prefetch_related(
            Prefetch(
                "evidence_links",
                queryset=EvidenceLink.objects.select_related("evidence").exclude(
                    evidence__claim_links__recording__visibility=False
                ),
            )
        )
    )
    recordings = (
        scoped(RecordingEntryLink.objects.all(), "recording__usage_dialect_id")
        .filter(
            is_current=True,
            status=RecordingEntryLink.Status.ACCEPTED,
            recording__visibility=True,
            recording__status=Recording.Status.PUBLISHED,
            recording__publication_consent="public-display-v1",
        )
        .filter(Q(recording__media__isnull=False) | ~Q(recording__audio_url=""))
        .select_related("recording__usage_dialect__parent__parent__parent__parent")
    )
    entries = (
        public_entries.filter(
            status__in=public_statuses,
            pk__in=writings.filter(writing__text__in=characters).values("entry_id"),
        )
        .prefetch_related(
            Prefetch("entry_writings", queryset=writings),
            Prefetch("pronunciation_variants", queryset=variants),
            Prefetch("recording_links", queryset=recordings),
        )
        .order_by("id")
    )

    from lexicon.literary_revision import entry_revisions

    revisions = entry_revisions(scope, {entry.id for entry in entries})
    registers = reading_register_annotations(
        value for entry in entries for value in entry.pronunciation_variants.all()
    )
    by_character = defaultdict(list)
    for entry in entries:
        spellings = list(
            dict.fromkeys(link.writing.text for link in entry.entry_writings.all())
        )
        # Accepted roles are unique per recording/entry/role, not per pair.
        # Keep the public clip once but never guess a primary link on conflict.
        recordings_by_id = {}
        roles = {}
        for link in entry.recording_links.all():
            recordings_by_id[link.recording_id] = link.recording
            roles[link.recording_id] = (
                link.role if link.recording_id not in roles else ""
            )
        item = {
            "id": entry.id,
            "summary": public_note(entry.summary),
            "writings": spellings,
            "revision": revisions.get(entry.id),
            "status": entry.status,
            "readings": [
                {
                    "id": variant.id,
                    "district": variant.dialect.name,
                    "dialect": dict(DialectRefSerializer(variant.dialect).data),
                    "ipa": variant.ipa,
                    "ipa_context": variant.ipa_context,
                    "plan_romanization": variant.plan_romanization,
                    "plan_note": public_note(display_plan_note(variant)),
                    "plan_version": variant.plan_version,
                    "base_romanization": variant.base_romanization,
                    "surface_romanization": variant.surface_romanization,
                    "shared_contour": has_shared_contour(variant),
                    "reading_type": variant.reading_type,
                    "register_annotation": registers.get(variant.pk),
                    "usage_note": public_note(variant.display_note),
                    "status": variant.status,
                    "sources": [
                        {
                            "id": link.evidence_id,
                            "relation": link.get_relation_type_display(),
                            "citation": public_evidence_citation(link.evidence)
                            or f"{link.evidence.get_source_type_display()}（出处待补）",
                        }
                        for link in variant.evidence_links.all()
                    ],
                }
                for variant in entry.pronunciation_variants.all()
            ],
            "recordings": [
                {
                    "id": recording.id,
                    "district": recording.usage_dialect.name,
                    "dialect": dict(DialectRefSerializer(recording.usage_dialect).data),
                    "recording_type": recording.recording_type,
                    "link_role": roles[recording.id],
                    "reading_type": recording.reading_type,
                    "reading_type_label": recording.reading_type_label,
                }
                for recording in recordings_by_id.values()
            ],
        }
        for char in characters.intersection(spellings):
            by_character[char].append(item)
    return [
        {
            "character": char,
            "kind": character_kind(char),
            "entries": by_character[char],
            **({"character_readings": single[char]} if single.get(char) else {}),
        }
        for char in text
    ]
