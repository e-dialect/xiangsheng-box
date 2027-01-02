from collections import defaultdict

from django.db.models import F

from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import (
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    LegacyImportRecord,
    PronunciationVariant,
)
from guantou.shared_serializers import DialectRefSerializer
from guantou.v2_views import visible_entries_for_user, visible_recordings_for_user
from lexicon.queries import public_concepts, public_entries, public_expression_links

from .kinship_review import visible_payload
from .models import MaterialPack
from .presentations import official_topic


def fields(data, *names):
    return {name: data[name] for name in names if name in data}


def project_content(kind, payload):
    """Build the visible payload from the documented fields."""
    if kind == MaterialPack.Kind.PINYIN:
        return {
            "sections": [
                {
                    **fields(section, "title", "text"),
                    "rows": [
                        fields(
                            row,
                            "form",
                            "ipa",
                            "example",
                            "entry_id",
                            "recording_id",
                            "hinghwa_word_id",
                        )
                        for row in section.get("rows", [])
                    ],
                }
                for section in payload["sections"]
            ],
            "sound_rows": [
                fields(
                    row,
                    "character",
                    "form",
                    "initial",
                    "final",
                    "tone",
                    "entry_id",
                    "recording_id",
                    "hinghwa_word_id",
                )
                for row in payload.get("sound_rows", [])
            ],
        }
    if kind == MaterialPack.Kind.QUIZ:
        return {
            "questions": [
                fields(question, "prompt", "options", "answer", "explanation")
                for question in payload["questions"]
            ]
        }
    return {
        "selfId": payload["selfId"],
        "nodes": [
            {
                **fields(
                    node,
                    "id",
                    "label",
                    "sex",
                    "kind",
                    "relations",
                    "concept_code",
                    "note",
                ),
                "terms": [
                    fields(
                        term,
                        "text",
                        "usage",
                        "status",
                        "displayDefinition",
                        "legacy_mapping_pending",
                        "entry_id",
                        "recording_id",
                        "sense_id",
                        "sense_entry_id",
                    )
                    for term in node.get("terms", [])
                ],
            }
            for node in payload["nodes"]
        ],
    }


def filter_kinship_concepts(nodes, scope):
    proposed_codes = {
        node["concept_code"] for node in nodes if node.get("concept_code")
    }
    codes = set(
        public_concepts(scope)
        .filter(code__in=proposed_codes)
        .values_list("code", flat=True)
    )
    sense_ids = {
        term["sense_id"]
        for node in nodes
        for term in node["terms"]
        if term.get("sense_id")
    }
    allowed = set(
        public_expression_links(scope)
        .filter(
            relation_type=EntrySenseConcept.RelationType.EXACT,
            concept__code__in=codes,
            sense_id__in=sense_ids,
        )
        .values_list("concept__code", "sense_id", "sense__entry_id")
    )
    for node in nodes:
        code = node.get("concept_code")
        if code not in codes:
            node.pop("concept_code", None)
        for term in node["terms"]:
            if not term.get("sense_id"):
                term.pop("sense_entry_id", None)
                continue
            if (code, term["sense_id"], term.get("sense_entry_id")) not in allowed:
                term.pop("sense_id", None)
                term.pop("sense_entry_id", None)
                if not term.get("entry_id"):
                    term["status"] = "missingWord"


def attach_term_readings(terms, scope):
    """Only project in-scope citations that still match the current headword."""
    targets = defaultdict(list)
    for term in terms:
        entry_id = term.get("sense_entry_id") or term.get("entry_id")
        if entry_id and term.get("status") == "bound" and term.get("text"):
            targets[entry_id, term["text"]].append(term)
    if not targets:
        return
    ids = {key[0] for key in targets}
    readings = (
        PronunciationVariant.objects.filter(
            entry_id__in=public_entries(scope).filter(pk__in=ids),
            entry__entry_writings__is_current=True,
            entry__entry_writings__relation_type=EntryWriting.RelationType.PRIMARY,
            entry__entry_writings__status__in=[
                EntryWriting.Status.REVIEWED,
                EntryWriting.Status.DRAFT,
            ],
            status__in=[
                PronunciationVariant.Status.REVIEWED,
                PronunciationVariant.Status.DRAFT,
            ],
        )
        .exclude(plan_version="")
        .exclude(plan_romanization="")
    )
    if scope is not None:
        readings = readings.filter(dialect_id__in=scope)
    regions = {}
    for row in (
        readings.select_related("dialect__parent__parent__parent")
        .annotate(writing_text=F("entry__entry_writings__writing__text"))
        .order_by("entry_id", "dialect_id", "id")
    ):
        if row.dialect_id not in regions:
            regions[row.dialect_id] = DialectRefSerializer(row.dialect).data
        for term in targets.get((row.entry_id, row.writing_text), ()):
            term.setdefault("pronunciation_variants", []).append(
                {
                    "id": row.pk,
                    "dialect": regions[row.dialect_id],
                    "plan_romanization": row.plan_romanization,
                    "status": row.status,
                }
            )


def restrict_mapping_readings(raw, projected, point):
    # A newly reviewed sense may be restricted to one pronunciation.
    # A spelling match must not expose a different sense or neighbouring point.
    terms = [
        term
        for source, node in zip(raw["nodes"], projected["nodes"])
        for original, term in zip(source.get("terms", []), node["terms"])
        if "_reviewed_gloss" in original
    ]
    if not terms:
        return
    approved = dict(
        EntrySense.objects.filter(
            pk__in=[term.get("sense_id") for term in terms],
            bound_pronunciation__dialect_id=point,
            bound_pronunciation__entry_id=F("entry_id"),
            bound_pronunciation__status=PronunciationVariant.Status.REVIEWED,
        ).values_list("id", "bound_pronunciation_id")
    )
    for term in terms:
        sounds = term.pop("pronunciation_variants", [])
        selected = [
            sound
            for sound in sounds
            if sound["id"] == approved.get(term.get("sense_id"))
        ]
        if selected:
            term["pronunciation_variants"] = selected


def public_material(revision, scope=None):
    kind = revision.pack.kind
    raw = (
        visible_payload(revision, scope)
        if kind == MaterialPack.Kind.KINSHIP
        else revision.payload
    )
    payload = project_content(kind, raw)
    references = []
    if kind == MaterialPack.Kind.PINYIN:
        references = [row for section in payload["sections"] for row in section["rows"]]
        references.extend(payload["sound_rows"])
        legacy_ids = {
            str(row["hinghwa_word_id"])
            for row in references
            if type(row.get("hinghwa_word_id")) is int
        }
        entries = dict(
            LegacyImportRecord.objects.filter(
                source_system=SOURCE_SYSTEM,
                source_table="word_word",
                target_model=Entry._meta.label,
                source_id__in=legacy_ids,
            ).values_list("source_id", "target_id")
        )
        for row in references:
            legacy_id = row.pop("hinghwa_word_id", None)
            if (
                type(legacy_id) is int
                and not row.get("entry_id")
                and str(legacy_id) in entries
            ):
                row["entry_id"] = entries[str(legacy_id)]
    elif kind == MaterialPack.Kind.KINSHIP:
        references = [term for node in payload["nodes"] for term in node["terms"]]

    for key, visible in (
        ("entry_id", visible_entries_for_user),
        ("recording_id", visible_recordings_for_user),
    ):
        requested = {item[key] for item in references if item.get(key)}
        rows = (
            public_entries(scope)
            if kind == MaterialPack.Kind.KINSHIP and key == "entry_id"
            else visible(None)
        )
        public_ids = set(rows.filter(id__in=requested).values_list("pk", flat=True))
        for item in references:
            if item.get(key) not in public_ids:
                item.pop(key, None)
    if kind == MaterialPack.Kind.KINSHIP:
        filter_kinship_concepts(payload["nodes"], scope)
        attach_term_readings(references, scope)
        restrict_mapping_readings(raw, payload, revision.pack.dialect_id)

    return {
        "version": revision.version,
        "title": revision.title,
        "accent": revision.accent,
        "source": revision.source,
        "source_url": revision.source_url,
        "content": payload,
        "official_topic": official_topic(revision, scope),
    }
