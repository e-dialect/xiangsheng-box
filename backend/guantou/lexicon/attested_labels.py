"""Index single, source-attested short labels without joining different words."""

from collections import Counter, defaultdict
from functools import lru_cache

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from guantou.legacy_import import SOURCE_SYSTEM
from user.archive_settings import archive_source_ids
from guantou.models import (
    Concept,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceRecord,
    LegacyImportRecord,
)

from .anchors import address, cue_for
from .management.commands.index_puxian_glosses import node_code
from .models import (
    AttestedLabelBatch,
    ConceptAlias,
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    ExpressionSource,
    SemanticTopicMembership,
    SourceRecord,
    SourceSenseAnchor,
    Topic,
)
from .parsing import parse_definition
from .queries import public_concepts, public_entries
from .sources import DICTIONARY, JMCH, LEGACY

VERSION = "pxm-attested-label-v1"
META = "attested_label"
NOTE = "书证简名索引 · "
PREFIXES = (
    "喻",
    "比喻",
    "借喻",
    "泛指",
    "泛称",
    "亦作",
    "亦称",
    "引申",
    "旧称",
    "古称",
    "同上",
    "表示",
    "形容",
    "用于",
    "称呼",
    "特指",
    "指代",
    "多指",
    "旧指",
    "也指",
    "用来",
    "引为",
    "谑称",
    "戏称",
    "讥讽人",
    "或作",
    "义为",
    "简称",
    "通称",
    "也说",
    "也作",
    "也读",
    "另见",
    "参见",
    "参看",
    "见上",
    "义同",
    "相当于",
)
SUFFIXES = (
    "的别称",
    "的总称",
    "的音译",
    "的意思",
    "的俗称",
    "的简称",
    "的代称",
    "的另称",
    "的俗名",
    "的通称",
    "的贬称",
    "的别名",
    "的旧称",
    "的爱称",
    "的谐音",
    "的尊称",
    "的同音字",
    "的说法",
    "的读音",
    "的借字",
    "的异体",
)


def independent_label(cue):
    return (
        2 <= len(cue) <= 10
        and cue_for(cue) == cue
        and not cue.startswith(PREFIXES)
        and not (
            len(cue) > 2
            and cue.startswith("指")
            and not cue.startswith(
                (
                    "指甲",
                    "指头",
                    "指尖",
                    "指节",
                    "指示",
                    "指挥",
                    "指南",
                    "指纹",
                    "指责",
                    "指望",
                    "指引",
                    "指环",
                    "指导",
                )
            )
        )
        and not cue.endswith(SUFFIXES)
    )


@lru_cache(maxsize=1024)
def original_senses(definition, source=None):
    return {
        item.number: item.gloss
        for item in parse_definition(definition, source=source).senses
    }


def anchor_rows(scope, editions, *, require_cue=True):
    current = EntryWriting.objects.filter(
        entry_id=OuterRef("record__entry_id"),
        writing__text=OuterRef("record__headword"),
        is_current=True,
        relation_type=EntryWriting.RelationType.PRIMARY,
    ).exclude(status__in=[EntryWriting.Status.REJECTED, EntryWriting.Status.DISPUTED])
    rows = (
        SourceSenseAnchor.objects.filter(
            record__edition__in=editions,
            record__kind=SourceRecord.Kind.ENTRY,
            record__entry__in=public_entries(scope),
        )
        .annotate(current_writing=Exists(current))
        .select_related("record__edition", "record__evidence", "record__entry", "sense")
        .defer("record__raw", "record__notes")
    )
    return rows.exclude(cue="") if require_cue else rows


def original_anchor(row):
    record = row.record
    definition = record.evidence.original_gloss
    return (
        row.current_writing
        and row.sense_id is not None
        and row.sense.entry_id == record.entry_id
        and row.sense.sense_number == row.number
        and record.evidence.original_writing == record.headword
        and original_senses(definition, record.edition.source).get(row.number)
        == row.gloss
        and cue_for(row.gloss) == row.cue
        and address(record, row.number, row.gloss) == row.code
    )


def book_anchor(row):
    return (
        original_anchor(row)
        and row.record.entry.status == Entry.Status.REVIEWED
        and row.sense.status == EntrySense.Status.REVIEWED
        and row.sense.gloss == row.gloss
    )


def collect_labels(scope, editions):
    groups = defaultdict(list)
    stats = Counter()
    for row in anchor_rows(
        scope, editions.filter(source__in=[DICTIONARY, JMCH])
    ).iterator(chunk_size=500):
        if independent_label(row.cue):
            groups[row.cue].append(row)
        else:
            stats["non_independent"] += 1

    labels = {
        value.strip().casefold()
        for values in (
            Concept.objects.values_list("label", flat=True),
            ConceptAlias.objects.values_list("label", flat=True),
        )
        for value in values.iterator(chunk_size=1000)
    }
    codes = set(Concept.objects.values_list("code", flat=True))
    occupied = set(
        EntrySenseConcept.objects.filter(
            relation_type=EntrySenseConcept.RelationType.EXACT
        )
        .values_list("sense_id", flat=True)
        .iterator(chunk_size=1000)
    )
    selected = {}
    for cue, rows in groups.items():
        if cue.casefold() in labels or node_code(cue) in codes:
            stats["existing_label"] += 1
        elif len({row.record.headword for row in rows}) != 1 or len(
            {row.record.edition.source for row in rows}
        ) != len(rows):
            stats["ambiguous"] += 1
        elif any(not book_anchor(row) for row in rows):
            stats["changed_source_or_sense"] += 1
        elif any(row.sense_id in occupied for row in rows):
            stats["already_linked"] += 1
        else:
            selected[cue] = rows
    return selected, occupied, stats


def historical_signature(record, raw, *, book):
    fields = (
        ("zi", "zou", "py", "ipa")
        if book
        else ("word", "definition", "standard_pinyin", "standard_ipa")
    )
    values = tuple(raw.get(field) for field in fields)
    if (
        all(isinstance(value, str) and value for value in values)
        and values[0] == record.headword
        and values[1] == record.evidence.original_gloss
    ):
        return values
    return None


def legacy_preserved(row):
    definition = row.record.evidence.original_gloss
    # Retain the import-era fingerprint of an existing proof. New transfers
    # must also pass the source-aware single-sense check below.
    return (
        original_anchor(row)
        and not row.record.owns_entry
        and len(original_senses(definition)) == 1
        and row.number == 1
        and row.sense.status == EntrySense.Status.DRAFT
        and row.sense.gloss == row.record.entry.summary == definition
    )


def legacy_links(scope, editions, selected, occupied):
    targets = {
        row.record_id: label
        for label, rows in selected.items()
        for row in rows
        if row.record.edition.source == JMCH
    }
    if not targets or not editions.filter(source=LEGACY).exists():
        return {}
    # Read the original fingerprints, not the site's converted or edited pronunciation.
    jmch_rows = (
        SourceRecord.objects.filter(pk__in=targets)
        .select_related("evidence")
        .defer("notes")
    )
    wanted, conflicted = {}, set()
    for row in jmch_rows:
        if len(original_senses(row.evidence.original_gloss, JMCH)) != 1:
            continue
        signature = historical_signature(row, row.raw, book=True)
        if signature in wanted:
            conflicted.add(signature)
        elif signature:
            wanted[signature] = targets[row.pk]
    for signature in conflicted:
        wanted.pop(signature, None)
    if not wanted:
        return {}

    candidates = list(
        anchor_rows(scope, editions.filter(source=LEGACY))
        .filter(record__headword__in={signature[0] for signature in wanted})
        .defer(None)
    )
    found = defaultdict(list)
    for row, signature in verified_legacy_rows(candidates):
        label = wanted.get(signature)
        if label and row.cue == label and row.sense_id not in occupied:
            found[label].append(row)
    return {label: matches[0] for label, matches in found.items() if len(matches) == 1}


def verified_legacy_rows(candidates):
    """Verify the original institutional contributor and the untouched ledger."""
    try:
        book_source, _ = archive_source_ids()
    except ValueError:
        # An unconfigured installation cannot attest the archive byline.
        return
    ledger = {
        row.source_id: row
        for row in LegacyImportRecord.objects.filter(
            source_system=SOURCE_SYSTEM,
            source_table="word_word",
            source_id__in={a.record.source_key for a in candidates},
            target_model=Entry._meta.label,
        )
    }
    evidence_ids = {
        item.metadata.get("evidence_record_id")
        for item in ledger.values()
        if isinstance(item.metadata, dict)
        and type(item.metadata.get("evidence_record_id")) is int
    }
    proofs = EvidenceRecord.objects.filter(
        pk__in=evidence_ids,
        source_type=EvidenceRecord.SourceType.LEGACY,
        source_metadata__contributor_id=book_source,
    ).in_bulk()
    for row in candidates:
        if not legacy_preserved(row):
            continue
        record = row.record
        signature = historical_signature(record, record.raw, book=False)
        identity = ledger.get(record.source_key)
        if not signature or identity is None or not isinstance(identity.metadata, dict):
            continue
        if (
            identity.target_id != record.entry_id
            or identity.metadata.get("sense_id") != row.sense_id
        ):
            continue
        proof = proofs.get(identity.metadata.get("evidence_record_id"))
        if (
            proof
            and proof.citation == f"{SOURCE_SYSTEM}:word_word:{record.source_key}"
            and proof.original_writing == signature[0]
            and proof.original_gloss == signature[1]
            and proof.source_metadata.get("visibility") is True
            and proof.source_metadata.get("standard_pinyin") == signature[2]
            and proof.source_metadata.get("standard_ipa") == signature[3]
        ):
            yield row, signature


def anchor_metadata(row):
    return {
        "anchor": row.code,
        "source": row.record.edition.source,
        "record_key": row.record.source_key,
        "record_id": row.record_id,
        "sense_id": row.sense_id,
    }


def group_by_sense(items):
    grouped = defaultdict(list)
    for item in items:
        grouped[item["sense_id"]].append(item)
    return grouped


def publish(batch, scope, editions):
    selected, occupied, stats = collect_labels(scope, editions)
    legacy = legacy_links(scope, editions, selected, occupied)
    for label, anchor in legacy.items():
        selected[label].append(anchor)
    concepts = Concept.objects.bulk_create(
        [
            Concept(
                label=label,
                code=node_code(label),
                external_refs={
                    META: {
                        "batch_id": batch.pk,
                        "version": batch.version,
                        "edition": batch.edition,
                        "label": label,
                        "headword": rows[0].record.headword,
                        "anchors": [anchor_metadata(row) for row in rows],
                    }
                },
            )
            for label, rows in sorted(selected.items())
        ],
        batch_size=500,
    )
    ConceptProfile.objects.bulk_create(
        [
            ConceptProfile(concept=concept, scope=batch.scope, public=True)
            for concept in concepts
        ],
        batch_size=500,
    )
    claims = []
    for concept in concepts:
        for sense, anchors in group_by_sense(
            concept.external_refs[META]["anchors"]
        ).items():
            claims.append(
                (
                    EntrySenseConcept(
                        sense_id=sense,
                        concept=concept,
                        relation_type=EntrySenseConcept.RelationType.EXACT,
                        note=NOTE + anchors[0]["anchor"],
                    ),
                    anchors,
                )
            )
    EntrySenseConcept.objects.bulk_create([link for link, _ in claims], batch_size=1000)
    ExpressionSource.objects.bulk_create(
        [
            ExpressionSource(link=link, record_id=item["record_id"])
            for link, anchors in claims
            for item in anchors
        ],
        batch_size=1000,
    )
    batch.summary = {
        **stats,
        "created": len(concepts),
        "links": len(claims),
        "legacy_links": len(legacy),
    }
    batch.save(update_fields=["summary"])


def manually_adopted(concept_ids):
    aliases = ConceptAlias.objects.filter(concept_id__in=concept_ids).values_list(
        "concept_id", flat=True
    )
    topics = (
        Topic.concepts.through.objects.filter(concept_id__in=concept_ids)
        .exclude(pk__in=SemanticTopicMembership.objects.values("membership_id"))
        .values_list("concept_id", flat=True)
    )
    review = SourceSenseAnchor.objects.filter(
        reviewed_proof__link__concept_id__in=concept_ids
    ).values_list("reviewed_proof__link__concept_id", flat=True)
    edges = (
        ConceptRelation.objects.filter(
            Q(source_id__in=concept_ids) | Q(target_id__in=concept_ids)
        )
        .filter(Q(origin=ConceptRelation.Origin.EDITOR) | Q(locked=True))
        .values_list("source_id", "target_id")
    )
    return {*aliases, *topics, *review, *(pk for pair in edges for pk in pair)}


def withdrawal_profiles(batch):
    profiles = list(
        ConceptProfile.objects.filter(
            scope=batch.scope,
            public=True,
            concept__external_refs__attested_label__batch_id=batch.pk,
        ).select_related("concept")
    )
    concept_ids = [row.concept_id for row in profiles]
    edited = manually_adopted(concept_ids)
    links = defaultdict(set)
    for concept_id, sense_id, kind, note in EntrySenseConcept.objects.filter(
        concept_id__in=concept_ids
    ).values_list("concept_id", "sense_id", "relation_type", "note"):
        links[concept_id].add((sense_id, kind, note))
    proofs = defaultdict(set)
    for concept_id, sense_id, record_id in ExpressionSource.objects.filter(
        link__concept_id__in=concept_ids
    ).values_list("link__concept_id", "link__sense_id", "record_id"):
        proofs[concept_id].add((sense_id, record_id))

    hide = []
    for row in profiles:
        concept = row.concept
        marker = concept.external_refs[META]
        if (
            row.concept_id in edited
            or concept.definition
            or set(concept.external_refs) != {META}
            or concept.label != marker.get("label")
            or concept.code != node_code(concept.label)
            or marker.get("version") != batch.version
            or marker.get("edition") != batch.edition
            or not isinstance(marker.get("anchors"), list)
            or not marker["anchors"]
        ):
            continue
        try:
            expected = group_by_sense(marker["anchors"])
            expected_links = {
                (sense, EntrySenseConcept.RelationType.EXACT, NOTE + items[0]["anchor"])
                for sense, items in expected.items()
            }
            expected_proofs = {
                (item["sense_id"], item["record_id"]) for item in marker["anchors"]
            }
        except (KeyError, TypeError):
            continue
        if (
            expected_links == links[concept.pk]
            and expected_proofs == proofs[concept.pk]
        ):
            hide.append(row.pk)
    return hide, len(profiles) - len(hide)


def handle_batch(root, edition, *, withdraw):
    scope = root.descendant_ids()
    editions = DictionaryEdition.objects.filter(
        scope=root, edition=edition, public=True
    )
    batch = (
        AttestedLabelBatch.objects.select_for_update()
        .filter(scope=root, edition=edition, version=VERSION)
        .first()
    )
    if batch is None:
        if withdraw:
            raise ValueError("找不到该版次已发布的书证简名索引")
        if not editions.filter(source__in=[DICTIONARY, JMCH]).exists():
            raise ValueError("该版次没有公开的莆仙大词典或精编辞书")
        batch = AttestedLabelBatch.objects.create(
            scope=root, edition=edition, version=VERSION
        )
        publish(batch, scope, editions)
        status = "indexed"
    elif withdraw and batch.withdrawn_at is None:
        hide, preserved = withdrawal_profiles(batch)
        disabled = ConceptProfile.objects.filter(pk__in=hide).update(public=False)
        batch.summary = {
            **batch.summary,
            "withdrawal": {"hidden": disabled, "edited_preserved": preserved},
        }
        batch.withdrawn_at = timezone.now()
        batch.save(update_fields=["summary", "withdrawn_at"])
        status = "withdrawn"
    else:
        status = "withdrawn" if batch.withdrawn_at else "existing"
    return scope, {
        "edition": edition,
        "version": VERSION,
        "status": status,
        "summary": batch.summary,
    }
