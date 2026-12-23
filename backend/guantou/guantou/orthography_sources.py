"""Select dated dictionary attestations from a local SQLite snapshot."""

from collections import Counter, defaultdict

from django.db import connections
from django.db.models import Exists, OuterRef, Prefetch
from django.db.models.expressions import RawSQL

from heritage.models import Reading
from lexicon.models import SourceRecord
from lexicon.sources import LEGACY
from .models import EntrySense, EntrySenseConcept, EntryWriting, PronunciationVariant
from .orthography_mining import Observation, han_units, ipa_units, quoted_alternates


def _source_clauses(text):
    # Punctuation inside a quoted example cannot start an editorial note.
    pairs = {"“": "”", "「": "」", "【": "】", "‘": "’", "『": "』"}
    stack = []
    start = 0
    for index, char in enumerate(text):
        if char in pairs:
            stack.append(pairs[char])
        elif stack and char == stack[-1]:
            stack.pop()
            if not stack and text[index - 1] == "。":
                # A new note can immediately follow the end of a citation.
                start = index + 1
        elif not stack and char in "。；;‖\n":
            yield text[start:index].strip()
            start = index + 1
    if not stack:
        yield text[start:].strip()


def _orthography_quotes(evidence):
    for quote in _source_clauses(evidence.original_text or evidence.original_gloss):
        if targets := quoted_alternates(quote):
            yield quote, targets


def _source_links(objects, evidence_id):
    for obj in objects:
        relations = {
            link.relation_type
            for link in obj.evidence_links.all()
            if link.evidence_id == evidence_id
        }
        if "disputes" not in relations and relations & {"submitted", "supports"}:
            yield obj


def _snapshot_senses(alias):
    # The snapshot and the running checkout can be on opposite sides of the
    # optional sense/reading binding. Inspect the snapshot without migrating it.
    senses = EntrySense.objects.filter(status="reviewed").only(
        "entry_id", "gloss", "usage_note"
    )
    with connections[alias].cursor() as cursor:
        cursor.execute("SELECT * FROM guantou_entrysense LIMIT 0")
        columns = {field[0] for field in cursor.description}
    if "bound_pronunciation_id" in columns:
        senses = senses.annotate(
            snapshot_reading_id=RawSQL("guantou_entrysense.bound_pronunciation_id", ())
        )
    return senses.prefetch_related(
        "evidence_links",
        Prefetch(
            "concept_links",
            queryset=EntrySenseConcept.objects.filter(relation_type="exact"),
        ),
    )


def database_observations(alias, dialect_ids, counts: Counter):
    variants = PronunciationVariant.objects.filter(status="reviewed").exclude(ipa="")
    if dialect_ids:
        variants = variants.filter(dialect_id__in=dialect_ids)
    senses = _snapshot_senses(alias)
    primary = (
        EntryWriting.objects.select_related("writing")
        .only("entry_id", "writing__text")
        .filter(is_current=True, status="reviewed", relation_type="primary")
    )
    records = (
        SourceRecord.objects.using(alias)
        .filter(
            kind=SourceRecord.Kind.ENTRY,
            edition__public=True,
            entry__visibility=True,
            entry__status="reviewed",
            entry__canonical_entry__isnull=True,
        )
        .exclude(edition__source=LEGACY)
        .exclude(literary_revision__questionable=True)
        .filter(Exists(variants.filter(entry_id=OuterRef("entry_id"))))
        .select_related("entry", "evidence", "edition")
        .prefetch_related(
            Prefetch("entry__senses", queryset=senses, to_attr="mining_senses"),
            Prefetch(
                "entry__pronunciation_variants",
                queryset=variants.prefetch_related("evidence_links"),
                to_attr="mining_variants",
            ),
            Prefetch(
                "entry__entry_writings", queryset=primary, to_attr="mining_primary"
            ),
        )
        .order_by("pk")
    )
    for record in records.iterator(chunk_size=200):
        counts["source_records_considered"] += 1
        entry, evidence = record.entry, record.evidence
        if (
            len(entry.mining_primary) != 1
            or entry.mining_primary[0].writing.text != evidence.original_writing
        ):
            counts["source_records_without_matching_primary"] += 1
            continue
        linked_senses = list(_source_links(entry.mining_senses, evidence.pk))
        if len(linked_senses) != 1 or linked_senses[0].usage_note:
            counts["source_records_without_unambiguous_sense"] += 1
            continue
        (sense,) = linked_senses
        bound = getattr(sense, "snapshot_reading_id", None)
        source_variants = defaultdict(list)
        for variant in _source_links(entry.mining_variants, evidence.pk):
            if bound is not None and variant.pk != bound:
                counts["readings_outside_sense_binding"] += 1
                continue
            source_variants[variant.dialect_id].append(variant)
        if not source_variants:
            counts["source_records_without_linked_ipa"] += 1
            continue
        quotes = tuple(_orthography_quotes(evidence)) or (("", ()),)
        for same_point in source_variants.values():
            if (
                len(
                    {
                        (v.ipa_context, v.reading_type, ipa_units(v.ipa))
                        for v in same_point
                    }
                )
                != 1
            ):
                counts["source_points_with_multiple_readings"] += 1
                continue
            variant = min(same_point, key=lambda v: v.pk)
            for quote, targets in quotes:
                yield Observation(
                    entry_id=entry.pk,
                    dialect_id=variant.dialect_id,
                    writing=evidence.original_writing,
                    ipa=variant.ipa,
                    ipa_context=variant.ipa_context,
                    gloss=sense.gloss,
                    source_work=record.edition.source,
                    citation=evidence.citation or record.locator,
                    original_writing=evidence.original_writing,
                    original_gloss=evidence.original_gloss,
                    source_key=f"{record.edition.edition}:{record.source_key}",
                    evidence_id=evidence.pk,
                    sense_id=sense.pk,
                    reading_id=variant.pk,
                    reading_type=variant.reading_type,
                    concept_ids=tuple(
                        sorted(link.concept_id for link in sense.concept_links.all())
                    ),
                    explicit_alternates=targets,
                    quote=quote,
                )


def register_signals(alias, report):
    requests = defaultdict(set)
    entries = set()
    cases = [
        (cluster["phonology"], case["members"])
        for cluster in report["clusters"]
        for case in cluster["cases"]
    ] + [(pair["phonology"], pair["members"]) for pair in report["weak_pairs"]]
    for phonology, members in cases:
        for member in members:
            entries.add(member["entry_id"])
            for glyph, sound in zip(han_units(member["writing"]), phonology[3]):
                if glyph != "□":
                    requests[glyph].add(sound)

    matches = defaultdict(list)
    if requests:
        for pk, char, ipa, locality in (
            Reading.objects.using(alias)
            .order_by("pk")
            .values_list("source_id", "character", "ipa", "locality")
            .iterator(chunk_size=2000)
        ):
            if char in requests and len(matches[char]) < 10:
                matches[char].append(
                    {
                        "source_id": pk,
                        "character": char,
                        "ipa": ipa,
                        "locality": locality,
                        "same_toned_ipa": ipa_units(ipa)
                        in {(sound,) for sound in requests[char]},
                    }
                )
    known = defaultdict(list)
    ids = sorted(entries)
    for offset in range(0, len(ids), 500):
        reviewed = (
            EntryWriting.objects.using(alias)
            .filter(
                entry_id__in=ids[offset : offset + 500],
                is_current=True,
                status="reviewed",
                relation_type="alternate",
            )
            .order_by("entry_id", "writing__text", "pk")
            .values_list("entry_id", "writing__text")
        )
        for entry_id, writing in reviewed:
            known[entry_id].append(writing)
    return {
        "single_character_register": {
            glyph: matches[glyph] for glyph in sorted(requests)
        },
        "existing_reviewed_alternates": dict(known),
    }
