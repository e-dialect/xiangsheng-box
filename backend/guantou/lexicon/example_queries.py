"""Always select a visible, current witness before consulting the shared text."""

from collections import defaultdict

from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import Trim

from guantou.models import Entry, EntrySense, EntryWriting
from .credits import public_note
from .example_index import VERSION, example_text, intact, problems, source_digest
from .example_parsing import documented_examples, printed_parts
from .reading_examples import examples_for_record
from .models import SourceExample, SourceRecord, SourceSenseAnchor
from .queries import public_records
from .sources import LITERARY


def attach_examples(records):
    """Page-local only. Never traverse from a text to all of its other witnesses."""
    rows = {item.pk: item for item in records}
    if not rows:
        return
    expected = {pk: source_digest(record) for pk, record in rows.items()}
    groups = defaultdict(lambda: defaultdict(list))
    stale = set()
    for item in (
        SourceExample.objects.filter(record_id__in=rows)
        .select_related("example")
        .order_by("record_id", "source_sense_number", "position")
    ):
        if (
            item.parser_version != VERSION
            or item.input_digest != expected[item.record_id]
            or item.example.headword != rows[item.record_id].headword
            or not intact(item.example)
        ):
            stale.add(item.record_id)
            continue
        groups[item.record_id][item.source_sense_number].append(item)
    for pk, numbers in groups.items():
        if pk not in stale:
            rows[pk].indexed_examples = numbers


def published_examples(scope):
    """The archive may contain an unsplit draft. It cannot create a new public hit."""
    allowed = public_records(scope).filter(
        entry__status=Entry.Status.REVIEWED, pk=OuterRef("record_id")
    )
    current = EntryWriting.objects.filter(
        entry_id=OuterRef("record__entry_id"),
        is_current=True,
        writing__text=OuterRef("record__headword"),
        status=EntryWriting.Status.REVIEWED,
        relation_type=EntryWriting.RelationType.PRIMARY,
    )
    anchor = SourceSenseAnchor.objects.filter(
        record_id=OuterRef("record_id"),
        number=OuterRef("source_sense_number"),
        sense_id=OuterRef("sense_id"),
    ).filter(
        Q(gloss=OuterRef("sense__gloss"), number=OuterRef("sense__sense_number"))
        | Q(
            reviewed_proof__link__sense_id=OuterRef("sense_id"),
            reviewed_proof__record_id=OuterRef("record_id"),
        )
    )
    reading = Q(
        record__kind=SourceRecord.Kind.READING,
        record__edition__source=LITERARY,
        sense__sense_number=1,
        sense__gloss=Trim(F("record__evidence__original_gloss")),
    )
    return SourceExample.objects.filter(
        Exists(allowed),
        Exists(current),
        reading | Q(Exists(anchor)),
        parser_version__in=(1, VERSION),
        sense__status=EntrySense.Status.REVIEWED,
        sense__entry_id=F("record__entry_id"),
        example__headword=F("record__headword"),
    )


def search_projections(row):
    """Use a v1 witness as a candidate, never as a combined search result."""
    if row.input_digest != source_digest(row.record) or not intact(row.example):
        return
    if row.parser_version == VERSION:
        yield row.example
        return
    record = row.record
    source = record.edition.source
    if source == LITERARY:
        slots = [item.fragment for item in examples_for_record(record)]
    else:
        slots = documented_examples(record, legacy_slots=True).get(
            row.source_sense_number, ()
        )
    if (
        row.position >= len(slots)
        or slots[row.position] != row.fragment
        or example_text(row.fragment, record.headword, row.example.kind).key
        != row.example_id
    ):
        return
    if source == LITERARY:
        yield row.example
        return
    parts = printed_parts(row.fragment, source)
    if parts == [row.fragment]:
        # The original slot has already passed its own review checks.
        yield row.example
        return
    for fragment in parts:
        projected = example_text(fragment, record.headword, row.example.kind)
        if not any(problems(projected, fragment)):
            yield projected


def matching_examples(query, scope):
    """Literal matches precede permission checks only as a bounded SQL subquery."""
    # Avoid compiling the publication graph on installations without examples.
    # Never probe a private text for the user's keyword outside that graph.
    if not SourceExample.objects.exists():
        return set()
    candidates = (
        published_examples(scope)
        .filter(
            Q(example__text__icontains=query)
            | Q(example__translation__icontains=query),
            review_flags=[],
        )
        .select_related("record__edition", "record__evidence", "example")
        .defer("record__notes")
    )
    # Filter after live byline substitution too. Hidden titles and stale source
    # material must not produce a hit, even when directly queried.
    term = query.casefold()
    return {
        row.sense_id
        for row in candidates.iterator(chunk_size=500)
        if any(
            term in public_note(value).casefold()
            for projected in search_projections(row)
            for value in (projected.text, projected.translation)
        )
    }
