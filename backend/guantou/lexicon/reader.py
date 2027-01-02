"""Prepare plain-text reading blocks and their public dictionary links."""

from collections import defaultdict
from dataclasses import dataclass, replace
import json
import re

from django.db import connection
from django.db.models import Case, Exists, F, OuterRef, Q, Value, When, Window
from django.db.models.expressions import RawSQL
from django.db.models.functions import RowNumber
from django.http import JsonResponse
from django.views.decorators.http import require_safe

from guantou.models import Entry, EntrySense, EntrySenseConcept, EntryWriting

from .credits import public_note
from .models import ConceptAlias, LegacyBookCredit, SourceRecord, SourceSenseAnchor
from .example_index import SUPPORTED
from .literary_example_lists import examples_before_note
from .example_queries import attach_examples
from .parsing import parse_source_definition, reviewed_sections
from .example_parsing import (
    covered_projections,
    documented_examples,
    example_fragments,
    inline_example_field,
    printed_parts,
    restore_headword,
    split_translation,
)
from .presentation import (
    book_body,
    has_book_apparatus,
    public_book_gloss,
    public_evidenced_gloss,
)
from .queries import (
    public_concepts,
    public_entries,
    public_expression_links,
    public_records,
)
from .sources import LEGACY, LITERARY, SOURCES
from .views import citation, public_object, station_scope

SENSES_PER_PAGE = 20
MAX_EXAMPLES = 12
MAX_SOURCES = 8
MAX_PHRASE = 24
MAX_TEXT = 6000
MAX_LOOKUP_CHARS = 12000
MATCHES_PER_FORM = 16
SHOWN_MATCHES = 6
STOP_SINGLE = frozenset(
    "的地得了着著之其而於于在与與又亦就都乃也吧吗嗎呢是把被给給从從向和"
)
SCRIPT = re.compile(
    r"(?P<han>[\u3400-\u9fff\uf900-\ufaff\ue000-\uf8ff"
    r"\U00020000-\U000323af]+)|(?P<latin>[A-Za-zÀ-žɑ-ʯ][A-Za-zÀ-žɑ-ʯ0-9'’\-]*)"
)


def as_text(value):
    return value if isinstance(value, str) else ""


def reader_entries(scope):
    owned = SourceRecord.objects.filter(entry_id=OuterRef("pk"), owns_entry=True)
    visible = owned.filter(edition__public=True)
    if scope is not None:
        visible = visible.filter(edition__scope_id__in=scope)
    return public_entries(scope).filter(~Exists(owned) | Exists(visible))


def current_writings():
    return EntryWriting.objects.filter(is_current=True).exclude(
        Q(status=EntryWriting.Status.REJECTED)
        | Q(relation_type=EntryWriting.RelationType.DISPUTED)
    )


def simple_region(region):
    return {"id": region.pk, "name": region.name} if region else None


def reader_gloss(text, passages, *, unsplit=False, edition_source=None):
    """Only elide a book example when its full content is served separately."""
    stem, marker, tail = text.partition("△")
    inline = inline_example_field(text, edition_source)
    if inline:
        stem, tail = inline
        marker = True
    elif unsplit and (separator := re.search("[:：]", text)):
        stem, marker, tail = text.partition(separator.group())
    if not marker or not stem.strip() or not tail.strip():
        return text
    printed = defaultdict(set)
    for fields, _, _ in passages:
        if fields.get("source") and fields.get("original_text"):
            key = fields["source"]["id"], fields.get("source_sense_number")
            printed[key].add(fields["original_text"])
    fragments = set(printed_parts(tail, edition_source))
    if fragments and any(fragments <= shown for shown in printed.values()):
        return stem.rstrip()
    return text


@dataclass
class Passage:
    text: str
    excluded: frozenset = frozenset()
    headings: frozenset = frozenset()
    editions: frozenset = frozenset()
    concepts: frozenset = frozenset()
    region_id: int | None = None
    restored: tuple = ()
    current_concept: int | None = None


def packet(passage, index):
    return {"text": passage.text, "tokens": index.tokens(passage)}


def browser_ranges(passage):
    def utf16_offset(offset):
        return len(passage.text[:offset].encode("utf-16-le")) // 2

    return [
        {"start": utf16_offset(start), "end": utf16_offset(end)}
        for start, end in passage.restored
    ]


def occurrence_forms(value):
    for match in SCRIPT.finditer(value):
        text = match.group()
        if match.lastgroup == "latin":
            yield text
        else:
            for start in range(len(text)):
                for end in range(start + 1, min(start + MAX_PHRASE, len(text)) + 1):
                    yield text[start:end]


class ReaderIndex:
    def __init__(self, passages, scope):
        self.summaries = {}
        self.indexed = set()
        self.names = defaultdict(dict)
        self.example_terms = set()
        forms = set()
        indexed_chars = 0
        for passage in passages:
            snippet = passage.text[: MAX_LOOKUP_CHARS - indexed_chars]
            forms.update(occurrence_forms(snippet))
            indexed_chars += len(snippet)
            if indexed_chars == MAX_LOOKUP_CHARS:
                break
        self.matches, self.records, self.concepts = self.load(forms, scope)

    def load(self, forms, scope):
        hits = defaultdict(dict)
        records_by_entry = defaultdict(list)
        concepts_by_entry = defaultdict(dict)
        if not forms:
            return hits, records_by_entry, concepts_by_entry

        # One parameter for the whole request on the repository's SQLite
        # backend. Values come from exact substrings, without SQL interpolation.
        if connection.vendor == "sqlite":
            filters = [
                RawSQL(
                    "SELECT value FROM json_each(%s)",
                    (json.dumps(sorted(forms), ensure_ascii=False),),
                )
            ]
        else:
            sorted_forms = sorted(forms)
            filters = [
                sorted_forms[start : start + 4000]
                for start in range(0, len(sorted_forms), 4000)
            ]

        from .written_forms import public_form_senses
        from .reading_examples import public_examples

        eligible = public_form_senses(
            scope, OuterRef(OuterRef("writing__text"))
        ).filter(entry_id=OuterRef("entry_id"))
        concepts = public_concepts(scope).order_by()
        for batch in filters:
            # A normal-language compound such as 月亮 may have only dialect
            # expressions, with no matching written headword of its own.
            labels = concepts.filter(label__in=batch).values_list("label", "id", "code")
            aliases = (
                ConceptAlias.objects.filter(
                    Exists(concepts.filter(pk=OuterRef("concept_id"))),
                    public=True,
                    label__in=batch,
                )
                .order_by()
                .values_list("label", "concept_id", "concept__code")
            )
            for label, pk, code in labels.union(aliases):
                if len(label) > 1:
                    self.names[label][pk] = {"kind": "concept", "id": pk, "code": code}
            self.example_terms.update(
                public_examples(scope)
                .filter(writing__in=batch)
                .order_by()
                .values_list("writing", flat=True)
            )
            rank = [
                Case(
                    When(entry__status=Entry.Status.REVIEWED, then=Value(0)),
                    default=Value(1),
                ),
                Case(
                    When(
                        relation_type=EntryWriting.RelationType.PRIMARY, then=Value(0)
                    ),
                    default=Value(1),
                ),
                F("entry_id").asc(),
                F("pk").asc(),
            ]
            rows = (
                current_writings()
                # Start with exact, indexed spellings. A large IN subquery on
                # entry_id makes SQLite walk every visible entry for each page.
                .filter(
                    Exists(reader_entries(scope).filter(pk=OuterRef("entry_id"))),
                    writing__text__in=batch,
                )
                .annotate(
                    in_index=Exists(eligible),
                    match_rank=Window(
                        expression=RowNumber(),
                        partition_by=F("writing__text"),
                        order_by=rank,
                    ),
                )
                .filter(match_rank__lte=MATCHES_PER_FORM)
                .select_related("entry__usage_dialect", "writing")
                .only(
                    "entry_id",
                    "relation_type",
                    "entry__summary",
                    "entry__status",
                    "entry__usage_dialect",
                    "entry__usage_dialect__name",
                    "writing__text",
                )
                .order_by()
            )
            for row in rows:
                hits[row.writing.text][row.entry_id] = row.entry
                if (
                    row.in_index
                    and row.relation_type == EntryWriting.RelationType.PRIMARY
                ):
                    self.indexed.add((row.writing.text, row.entry_id))

        ids = {pk for options in hits.values() for pk in options}
        large_id_set = (
            RawSQL(
                "SELECT CAST(value AS INTEGER) FROM json_each(%s)",
                (json.dumps(sorted(ids)),),
            )
            if connection.vendor == "sqlite"
            else ids
        )
        records = (
            public_records(scope, with_credit=True)
            .select_related(None)
            .select_related("edition")
            .filter(entry_id__in=large_id_set)
            .only(
                "entry_id",
                "headword",
                "locator",
                "kind",
                "edition__source",
                "edition__edition",
                "edition__title",
                "edition__scope",
            )
        )
        for row in records:
            if len(records_by_entry[row.entry_id]) < 3:
                records_by_entry[row.entry_id].append(row)
        archival_summaries = {
            pk: entry.summary
            for options in hits.values()
            for pk, entry in options.items()
            if has_book_apparatus(entry.summary)
        }
        if archival_summaries:
            proofs = (
                public_records(scope)
                .filter(entry_id__in=archival_summaries, edition__source__in=SOURCES)
                .select_related(None)
                .select_related("edition", "evidence")
                .only(
                    "entry_id",
                    "edition__source",
                    "evidence__original_gloss",
                    "evidence__original_text",
                )
            )
            for record in proofs:
                original = archival_summaries[record.entry_id]
                display = public_evidenced_gloss(original, (record,))
                if display != original:
                    self.summaries[record.entry_id] = display
        links = (
            public_expression_links(scope)
            .filter(
                sense__entry_id__in=large_id_set,
                relation_type=EntrySenseConcept.RelationType.EXACT,
            )
            .exclude(concept__lexicon_profile__public=False)
            .order_by("sense__entry_id", "concept_id")
            .values("sense__entry_id", "concept_id", "concept__label", "concept__code")
        )
        for row in links:
            items = concepts_by_entry[row["sense__entry_id"]]
            if len(items) < 4:
                items[row["concept_id"]] = {
                    "id": row["concept_id"],
                    "label": row["concept__label"],
                    "code": row["concept__code"],
                }
        return hits, records_by_entry, concepts_by_entry

    def targets(self, writing, passage):
        if writing in passage.headings:
            return []
        options = self.matches.get(writing, {})
        entries = [entry for pk, entry in options.items() if pk not in passage.excluded]

        def ordering(entry):
            proofs = self.records.get(entry.pk, [])
            concepts = self.concepts.get(entry.pk, {})
            return (
                not any(row.edition_id in passage.editions for row in proofs),
                not any(pk in passage.concepts for pk in concepts),
                not (passage.region_id and entry.usage_dialect_id == passage.region_id),
                bool(proofs)
                and all(record.kind == SourceRecord.Kind.READING for record in proofs),
                entry.status != Entry.Status.REVIEWED,
                entry.pk,
            )

        entries.sort(key=ordering)
        return [
            {
                "id": entry.pk,
                "writing": writing,
                "summary": public_note(self.summaries.get(entry.pk, entry.summary))[
                    :160
                ],
                "region": simple_region(entry.usage_dialect),
                "sources": [
                    citation(record) for record in self.records.get(entry.pk, ())
                ],
                "concepts": list(self.concepts.get(entry.pk, {}).values()),
            }
            for entry in entries[:SHOWN_MATCHES]
        ]

    def destination(self, phrase, passage):
        # Exclude the current *spelling* even when another book contributed
        # another entry ID. Continue searching its shorter components.
        if phrase in passage.headings:
            return None
        entries = self.targets(phrase, passage)
        primary = next(
            (item for item in entries if (phrase, item["id"]) in self.indexed), None
        )
        if primary:
            return {"entries": entries, "target": {"kind": "word", "id": primary["id"]}}
        if entries:
            return {"entries": entries}
        candidates = self.names.get(phrase, {})
        if len(candidates) == 1:
            target = next(iter(candidates.values()))
            if target["id"] != passage.current_concept:
                return {"entries": [], "target": target}
        if phrase in self.example_terms:
            return {"entries": [], "target": {"kind": "example", "writing": phrase}}
        return None

    def tokens(self, passage):
        # Rank complete public compounds before single characters. Overlapping
        # phrases of the same length prefer the leftmost one. A restored ～
        # affects highlighting, never the recognition of a longer expression.
        value = passage.text
        positions = defaultdict(list)
        for match in SCRIPT.finditer(value):
            text = match.group()
            if match.lastgroup == "latin":
                positions[len(text)].append(match.start())
                continue
            for offset in range(len(text)):
                start = match.start() + offset
                for size in range(1, min(len(text) - offset, MAX_PHRASE) + 1):
                    phrase = value[start : start + size]
                    if phrase in passage.headings:
                        continue
                    if phrase in STOP_SINGLE and not (
                        start and value[start - 1] in "“【「‘"
                    ):
                        continue
                    if (
                        phrase in self.matches
                        or phrase in self.names
                        or phrase in self.example_terms
                    ):
                        positions[size].append(start)
        selected = {}
        used = bytearray(len(value))
        cache = {}
        for size in sorted(positions, reverse=True):
            if len(selected) >= 40:
                break
            for start in positions[size]:
                if len(selected) >= 40:
                    break
                end = start + size
                if any(used[start:end]):
                    continue
                phrase = value[start:end]
                if phrase not in cache:
                    cache[phrase] = self.destination(phrase, passage)
                if not cache[phrase]:
                    continue
                selected[start] = {"text": phrase, **cache[phrase]}
                used[start:end] = b"\x01" * size

        tokens = []
        restored = iter(passage.restored)
        span = next(restored, None)
        pos = 0
        while pos < len(value):
            while span and span[1] <= pos:
                span = next(restored, None)
            if pos in selected:
                item = selected[pos]
                end = pos + len(item["text"])
            else:
                end = pos + 1
                while (
                    end < len(value)
                    and end not in selected
                    and (not span or end not in span)
                ):
                    end += 1
                item = {"text": value[pos:end], "entries": []}
            if span and span[0] <= pos and end <= span[1]:
                item["headword"] = True
            tokens.append(item)
            pos = end
        return tokens


def share_printed_evidence(rows, records):
    """Coalesce only already-visible, identical witnesses of a verified transcription."""
    ids = {row.pk for row in records}
    if not any(
        getattr(row, "credit_match", None) == LegacyBookCredit.Match.EXACT
        for row in records
    ):
        return
    originals = dict(
        LegacyBookCredit.objects.filter(
            match=LegacyBookCredit.Match.EXACT, record_id__in=ids, original_id__in=ids
        ).values_list("record_id", "original_id")
    )
    citations = defaultdict(list)
    by_key = defaultdict(list)
    for _, _, passages in rows:
        for fields, body, _ in passages:
            if not fields["source"]:
                continue
            record_id = fields["source"]["id"]
            key = (
                originals.get(record_id, record_id),
                fields["source_sense_number"],
                fields["original_text"],
                body.text,
                body.restored,
                fields["translation"],
                fields["note"],
                fields["kind"],
            )
            by_key[key].append(fields)
            for proof in fields["sources"]:
                if proof not in citations[key]:
                    citations[key].append(proof)
    for key, items in by_key.items():
        if len(items) > 1:
            for fields in items:
                fields["sources"] = citations[key]


class ReaderPage:
    include_source_excerpts = True

    def __init__(self, scope, kind, pk, page, page_size, sense_ids):
        self.scope = scope
        self.kind = kind
        self.pk = pk
        self.page = page
        self.page_size = page_size
        self.sense_ids = sense_ids
        self.entries = reader_entries(scope)
        self.definition = ""
        self.record = None
        self.concept_id = None
        self.entry_id = None
        self.heading = ""
        self.concepts = defaultdict(set)

    def collect_senses(self):
        start = (self.page - 1) * self.page_size
        stop = start + self.page_size
        if self.kind == "concept":
            concept = public_object(public_concepts(self.scope), pk=self.pk)
            self.definition = concept.definition
            self.heading = concept.label
            self.concept_id = concept.pk
            links = public_expression_links(self.scope).filter(
                concept=concept, sense__entry__in=self.entries
            )
            if self.sense_ids:
                links = links.filter(sense_id__in=self.sense_ids)
            # Use the expressions endpoint's ordering and slice before
            # coalescing a sense linked through more than one relation type.
            links = links.select_related("sense__entry__usage_dialect").order_by(
                "sense__entry__usage_dialect_id",
                "sense__entry_id",
                "sense__sense_number",
                "id",
            )
            count = links.count()
            senses = {link.sense_id: link.sense for link in links[start:stop]}
            return count, list(senses.values())

        if self.kind == "source_record":
            self.record = public_object(
                public_records(self.scope)
                .filter(entry__in=self.entries)
                .select_related("evidence"),
                pk=self.pk,
            )
            entry = self.record.entry
        else:
            entry = public_object(self.entries, pk=self.pk)
        self.entry_id = entry.pk
        self.definition = entry.summary
        senses = EntrySense.objects.filter(entry_id=self.entry_id)
        if self.sense_ids:
            senses = senses.filter(pk__in=self.sense_ids)
        return senses.count(), list(
            senses.select_related("entry__usage_dialect").order_by(
                "sense_number", "id"
            )[start:stop]
        )

    def collect(self):
        count, senses = self.collect_senses()
        entry_ids = {row.entry_id for row in senses}
        if self.entry_id:
            entry_ids.add(self.entry_id)
        source_rows = (
            public_records(self.scope, with_credit=True)
            .filter(entry_id__in=entry_ids)
            .select_related("evidence")
            .defer("raw", "notes")
        )
        if self.record:
            source_rows = source_rows.filter(pk=self.record.pk)
        records = list(source_rows[: MAX_SOURCES * max(1, len(entry_ids))])
        attach_examples(records)
        # Page filters can select only one sense. Check the full numbered
        # run at once, including any other sense that is still a draft.
        split_records = [
            row
            for row in records
            if row.edition.source == LEGACY
            and not row.owns_entry
            and row.entry_id in entry_ids
            and row.evidence.original_gloss == row.entry.summary
            and "②" in row.entry.summary
            and len(parse_source_definition(LEGACY, row.entry.summary).senses) == 1
        ]
        if split_records:
            grouped = defaultdict(dict)
            for item in EntrySense.objects.filter(
                entry_id__in=[r.entry_id for r in split_records]
            ):
                grouped[item.entry_id][item.sense_number] = item
            for row in split_records:
                parts = grouped[row.entry_id]
                if len(parts) > 1:
                    row.checked_split = reviewed_sections(row.entry.summary, parts)
        by_entry = defaultdict(list)
        for record in records:
            by_entry[record.entry_id].append(record)

        writing_rows = (
            current_writings()
            .filter(
                entry_id__in=entry_ids,
                relation_type=EntryWriting.RelationType.PRIMARY,
            )
            .values_list("entry_id", "writing__text")
        )
        headings = dict(writing_rows)
        self.heading = self.heading or headings.get(self.entry_id, "")
        for entry, concept_id in (
            public_expression_links(self.scope)
            .filter(
                sense__entry_id__in=entry_ids,
                relation_type=EntrySenseConcept.RelationType.EXACT,
            )
            .exclude(concept__lexicon_profile__public=False)
            .values_list("sense__entry_id", "concept_id")
        ):
            self.concepts[entry].add(concept_id)
        alignments = set(
            SourceSenseAnchor.objects.filter(
                record__in=records,
                sense__in=senses,
                reviewed_proof__record_id=F("record_id"),
                reviewed_proof__link__sense_id=F("sense_id"),
            ).values_list("record_id", "sense_id", "number")
        )

        definition = Passage(
            public_note(
                public_evidenced_gloss(self.definition, by_entry[self.entry_id])
            )[:MAX_TEXT],
            excluded=frozenset(entry_ids),
            headings=frozenset(filter(None, (self.heading,))),
            current_concept=self.concept_id,
            concepts=frozenset([self.concept_id]) if self.concept_id else frozenset(),
        )
        payload_senses = [
            self.sense_data(
                row, by_entry[row.entry_id], headings.get(row.entry_id, ""), alignments
            )
            for row in senses
        ]
        share_printed_evidence(payload_senses, records)
        if not self.include_source_excerpts:
            return count, definition, payload_senses, []
        payload_sources = [
            (
                citation(record),
                Passage(
                    public_note(
                        record.evidence.original_gloss or record.evidence.original_text
                    )[:MAX_TEXT],
                    excluded=frozenset([record.entry_id]),
                    headings=frozenset([record.headword]),
                    editions=frozenset([record.edition_id]),
                    region_id=record.entry.usage_dialect_id,
                    concepts=frozenset(self.concepts[record.entry_id]),
                ),
            )
            for record in records[:MAX_SOURCES]
        ]
        return count, definition, payload_senses, payload_sources

    def sense_data(self, sense, records, heading, alignments):
        source_rows = []
        passages = []
        seen = {}
        printed_examples = set()
        shown_by_source = defaultdict(set)
        stored_lists = set()
        single_archive = False
        edition_source = None

        def context(text, source=None, restored=()):
            return Passage(
                text[:MAX_TEXT],
                excluded=frozenset([sense.entry_id]),
                headings=frozenset(
                    filter(None, (heading, source.headword if source else ""))
                ),
                editions=frozenset(
                    [source.edition_id]
                    if source
                    else (row.edition_id for row in records)
                ),
                concepts=frozenset(self.concepts[sense.entry_id]),
                region_id=sense.entry.usage_dialect_id,
                restored=tuple(
                    (start, min(end, MAX_TEXT))
                    for start, end in restored
                    if start < MAX_TEXT
                ),
            )

        def add_example(
            raw,
            source=None,
            source_number=None,
            translation=None,
            kind=None,
            indexed=None,
        ):
            if not raw:
                return
            published = public_note(raw)
            written = source.headword if source else heading
            if indexed and published == raw and not has_book_apparatus(raw):
                expanded = indexed.text
                restored = tuple(tuple(pair) for pair in indexed.ranges)
                translation = indexed.translation or None
                note = indexed.note or None
            else:
                from_book = bool(source) or any(
                    raw
                    in (record.evidence.original_gloss or record.evidence.original_text)
                    for record in records
                    if record.edition.source in SUPPORTED
                )
                display = book_body(published) if from_book else published
                if translation:
                    body, note = display, None
                else:
                    body, translation, note = split_translation(
                        display, printed=bool(source)
                    )
                body = public_book_gloss(body, archived=from_book)
                if translation:
                    translation = public_note(
                        public_book_gloss(translation, archived=from_book)
                    )
                if note:
                    note = public_book_gloss(note, archived=from_book)
                expanded, restored = restore_headword(body, written)
            sentence = expanded.rstrip("。！？.!?；;").strip()
            identity = (kind or "例句", translation, note)
            key = (sentence, identity)
            if not sentence:
                return
            byline = citation(source) if source else None
            proof = {**byline, "source_sense_number": source_number} if byline else None
            if key not in seen and len(passages) == MAX_EXAMPLES:
                return
            if source:
                # A shared passage can be attested by several distinct sources.
                shown_by_source[(source.pk, source_number)].add(raw.strip())
            if key in seen:
                if proof and proof not in seen[key]["sources"]:
                    seen[key]["sources"].append(proof)
                return
            if (
                not source
                and sentence.startswith("△")
                and (sentence[1:].lstrip(), identity) in printed_examples
            ):
                return
            if source:
                printed_examples.add(key)
            fields = {
                "original_text": published[:MAX_TEXT],
                "translation": translation,
                "note": note,
                "source": byline,
                "sources": [proof] if proof else [],
                "source_sense_number": source_number,
                "kind": (
                    indexed.kind
                    if indexed
                    else ("reading_example" if kind == "字例" else "usage")
                ),
                "type": indexed.get_kind_display() if indexed else kind or "例句",
            }
            seen[key] = fields
            passages.append(
                (
                    fields,
                    context(expanded, source, restored),
                    context(translation or "", source),
                )
            )

        adapted_gloss = None
        literary_record = None
        for record in records:
            original = record.evidence.original_gloss or record.evidence.original_text
            by_number = getattr(record, "indexed_examples", {})
            if (
                record.edition.source == LITERARY
                and record.kind == SourceRecord.Kind.READING
            ):
                from .reading_examples import examples_for_record

                if original.strip() == sense.gloss.strip():
                    source_rows.append(
                        {"source_sense_number": sense.sense_number, **citation(record)}
                    )
                    literary_record = record
                    fragments = by_number.get(1) or examples_for_record(record)
                    if fragments and len(fragments) <= MAX_EXAMPLES:
                        for sample in fragments:
                            add_example(
                                sample.fragment,
                                record,
                                sense.sense_number,
                                kind="字例",
                                indexed=getattr(sample, "example", None),
                            )
                        # Remove only the exact examples that have their own line.
                        # Explanations, place notes and quotations survive verbatim.
                        # In a form-led gloss, the note may describe the
                        # compound. Keep its subject in the visible sentence.
                        if not examples_before_note(original, record.headword):
                            remaining = original
                            for sample in fragments:
                                remaining = remaining.replace(sample.fragment, "", 1)
                            adapted_gloss = remaining.strip(" ，,。；;、：:")
                continue
            if hasattr(record, "checked_split"):
                # The old index can span multiple numbered sections. Never
                # copy the whole fragment onto the first reviewed meaning.
                if (
                    sense.entry_id == record.entry_id
                    and sense.sense_number in record.checked_split
                ):
                    source_rows.append(
                        {"source_sense_number": sense.sense_number, **citation(record)}
                    )
                    for example in sense.examples:
                        for fragment in printed_parts(example, record.edition.source):
                            add_example(fragment, record, sense.sense_number)
                    stored_lists.update(
                        covered_projections(
                            sense.examples,
                            record.edition.source,
                            shown_by_source.get((record.pk, sense.sense_number), set()),
                        )
                    )
                continue
            parsed = parse_source_definition(record.edition.source, original)
            source_examples = None
            for item in parsed.senses:
                exact = (
                    item.number == sense.sense_number
                    and item.gloss.strip() == sense.gloss.strip()
                )
                archived_unsplit = (
                    not record.owns_entry
                    and sense.sense_number == 1
                    and original.strip() == sense.gloss.strip()
                )
                if (
                    exact
                    or archived_unsplit
                    or (record.pk, sense.pk, item.number) in alignments
                ):
                    source_rows.append(
                        {"source_sense_number": item.number, **citation(record)}
                    )
                    single_archive |= archived_unsplit and len(parsed.senses) == 1
                    if exact or single_archive:
                        edition_source = record.edition.source
                    printed = by_number.get(item.number, ())
                    if printed and all(
                        x.sense_id == sense.pk or archived_unsplit for x in printed
                    ):
                        for witness in printed:
                            add_example(
                                witness.fragment,
                                record,
                                item.number,
                                indexed=witness.example,
                            )
                    else:
                        if source_examples is None:
                            source_examples = documented_examples(record)
                        for example in source_examples.get(item.number, ()):
                            add_example(example, record, item.number)
                    if item.examples:
                        stored_lists.update(
                            covered_projections(
                                item.examples,
                                record.edition.source,
                                shown_by_source.get((record.pk, item.number), set()),
                            )
                        )
        if isinstance(sense.examples, list):
            printed_fragments = [
                {text.rstrip("。") for text in shown}
                for shown in shown_by_source.values()
            ]
            for example in sense.examples:
                if isinstance(example, str):
                    # Old importers sometimes kept the entire sequence as well.
                    # Never discard a user addition or a partially covered line.
                    if example.strip().rstrip("。") in stored_lists:
                        continue
                    parts = list(example_fragments(example))
                    whole = example.lstrip("△").strip().rstrip("。")
                    if any(
                        whole in fragments
                        or (
                            len(parts) > 1
                            and all(p.rstrip("。") in fragments for p in parts)
                        )
                        for fragments in printed_fragments
                    ):
                        continue
                    add_example(example)
                elif isinstance(example, dict):
                    text = as_text(example.get("content")) or as_text(
                        example.get("text")
                    )
                    # A stored projection can also carry a printed note.
                    # Match all fields before suppressing its duplicate.
                    if (
                        example.get("note")
                        and (
                            text.rstrip("。！？.!?；;").strip(),
                            (
                                as_text(example.get("type")) or "例句",
                                as_text(example.get("translation"))
                                or as_text(example.get("explain"))
                                or None,
                                as_text(example.get("note")),
                            ),
                        )
                        in printed_examples
                    ):
                        continue
                    add_example(
                        text,
                        translation=as_text(example.get("translation"))
                        or as_text(example.get("explain"))
                        or None,
                        kind=as_text(example.get("type")),
                    )
        gloss = reader_gloss(
            public_note(
                public_evidenced_gloss(
                    adapted_gloss if adapted_gloss is not None else sense.gloss,
                    records,
                    sense_number=sense.sense_number,
                )
            ),
            passages,
            unsplit=single_archive,
            edition_source=edition_source,
        )
        # Place notes and quotations can refer to the headword without being
        # standalone words. Resolve the printed placeholder for the reader
        # before linking known compounds, preserving the original evidence.
        restored = ()
        if literary_record is not None:
            gloss, restored = restore_headword(gloss, literary_record.headword)
        return (
            {
                "id": sense.pk,
                "entry_id": sense.entry_id,
                "sense_number": sense.sense_number,
                "sources": source_rows,
                "has_word_examples": adapted_gloss is not None,
            },
            context(gloss, literary_record, restored),
            passages,
        )

    def data(self, request):
        count, definition, sense_rows, source_rows = self.collect()
        title = replace(definition, text=self.heading)
        passages = [title, definition]
        for _, gloss, examples in sense_rows:
            passages.append(gloss)
            for _, written, translated in examples:
                passages.extend((written, translated))
        passages.extend(text for _, text in source_rows)
        index = ReaderIndex(passages, self.scope)

        results = [
            {
                **fields,
                "gloss": packet(gloss, index),
                "examples": [
                    {
                        **example,
                        **packet(body, index),
                        "translation": translated.text or None,
                        "translation_tokens": index.tokens(translated),
                        "headword_ranges": browser_ranges(body),
                    }
                    for example, body, translated in examples
                ],
            }
            for fields, gloss, examples in sense_rows
        ]
        next_page = None
        if self.page * self.page_size < count:
            params = request.GET.copy()
            params["page"] = self.page + 1
            next_page = f"{request.path}?{params.urlencode()}"
        return {
            "subject": {"kind": self.kind, "id": self.pk},
            "heading": packet(title, index),
            "count": count,
            "next": next_page,
            "senses": results,
            "definition": packet(definition, index) if definition.text else None,
            "sources": [
                {**fields, "original_text": text.text, "tokens": index.tokens(text)}
                for fields, text in source_rows
            ],
        }

    def response(self, request):
        return JsonResponse(self.data(request))


@require_safe
def read_word_links(request):
    subjects = [
        (name, request.GET.get(f"{name}_id"))
        for name in ("entry", "concept", "source_record")
        if f"{name}_id" in request.GET
    ]
    if len(subjects) != 1 or not re.fullmatch(
        r"[1-9][0-9]{0,17}", subjects[0][1] or ""
    ):
        return JsonResponse({"detail": "请选择一个词条、概念或来源记录"}, status=400)
    try:
        page = int(request.GET.get("page", "1"))
        page_size = int(request.GET.get("page_size", str(SENSES_PER_PAGE)))
        if not 1 <= page <= 1000 or not 1 <= page_size <= SENSES_PER_PAGE:
            raise ValueError
    except ValueError:
        return JsonResponse({"detail": "页码或每页数量无效"}, status=400)
    sense_ids = set()
    if "sense_ids" in request.GET:
        value = request.GET.get("sense_ids", "")
        if len(value) > 380 or not re.fullmatch(
            r"[1-9][0-9]{0,17}(?:,[1-9][0-9]{0,17}){0,19}", value
        ):
            return JsonResponse({"detail": "最多可指定 20 个有效义项编号"}, status=400)
        sense_ids = {int(item) for item in value.split(",")}
    kind, subject_id = subjects[0]
    if request.GET.get("definition_only") == "1":
        if kind != "concept" or page != 1 or sense_ids:
            return JsonResponse({"detail": "只能单独查询概念释义"}, status=400)
        scope = station_scope(request)
        concept = public_object(public_concepts(scope), pk=int(subject_id))
        definition = Passage(
            public_note(concept.definition)[:MAX_TEXT],
            concepts=frozenset([concept.pk]),
            headings=frozenset([concept.label]),
            current_concept=concept.pk,
        )
        title = replace(definition, text=concept.label)
        index = ReaderIndex([title, definition], scope)
        return JsonResponse(
            {
                "subject": {"kind": "concept", "id": concept.pk},
                "heading": packet(title, index),
                "definition": packet(definition, index),
                "senses": [],
                "sources": [],
                "count": 0,
                "next": None,
            }
        )
    return ReaderPage(
        station_scope(request), kind, int(subject_id), page, page_size, sense_ids
    ).response(request)
