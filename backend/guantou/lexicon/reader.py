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
from .models import SourceRecord, SourceSenseAnchor
from .parsing import (
    HAN_EXAMPLE,
    RELATION,
    SCOPE,
    definition_sections,
    parse_definition,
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
from .sources import DICTIONARY, JMCH, LEGACY, SOURCES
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
FINAL_PARENS = re.compile(r"^(.*?)(?:（([^（）]+)）|\(([^()]+)\))([。！？.!?；;]*)$")
NON_TRANSLATION = ("喻", "音", "读作", "字", "又读", "按", "参见", "《")


def as_text(value):
    return value if isinstance(value, str) else ""


def reader_entries(scope):
    owned = SourceRecord.objects.filter(entry_id=OuterRef("pk"), owns_entry=True)
    return public_entries(scope).filter(
        Q(~Exists(owned)) | Q(Exists(owned.filter(edition__public=True)))
    )


def current_writings():
    return EntryWriting.objects.filter(is_current=True).exclude(
        Q(status=EntryWriting.Status.REJECTED)
        | Q(relation_type=EntryWriting.RelationType.DISPUTED)
    )


def simple_region(region):
    return {"id": region.pk, "name": region.name} if region else None


def example_fragments(value):
    """The vertical bar and triangle delimit examples outside parentheses."""
    stack = []
    start = 0
    for index, char in enumerate(value):
        if char in "（(":
            stack.append("）" if char == "（" else ")")
        elif stack and char == stack[-1]:
            stack.pop()
        elif not stack and char in "|｜△":
            if value[start:index].strip():
                yield value[start:index].strip()
            start = index + 1
    if value[start:].strip():
        yield value[start:].strip()


def split_translation(raw):
    match = FINAL_PARENS.fullmatch(raw)
    if match is None or not match[1].strip():
        return raw, None, None
    translation = match[2] or match[3]
    if translation.startswith(NON_TRANSLATION):
        return match[1].strip() + match[4], None, translation
    return match[1].strip() + match[4], translation, None


def reader_gloss(text, passages):
    """Only elide a book example when its full content is served separately."""
    stem, marker, tail = text.partition("△")
    if not marker or not stem.strip() or not tail.strip():
        return text
    printed = {
        fields["original_text"]
        for fields, _, _ in passages
        if fields.get("source") and fields.get("original_text")
    }
    fragments = set(example_fragments(tail))
    return stem.rstrip() if fragments and fragments <= printed else text


def documented_examples(record):
    original = record.evidence.original_gloss or record.evidence.original_text
    if record.edition.source not in {DICTIONARY, JMCH, LEGACY}:
        return {}
    body = book_body(original)
    output = {}
    for number, section in definition_sections(body.strip())[0]:
        location = SCOPE.match(section)
        if location:
            section = section[location.end() :].strip()
        if RELATION.match(section):
            continue
        fields = HAN_EXAMPLE.split(section, maxsplit=1)
        if len(fields) > 1:
            examples = fields[1]
        elif "△" in section:
            examples = section.partition("△")[2]
        else:
            continue
        output[number] = list(example_fragments(examples))
    return output


@dataclass
class Passage:
    text: str
    excluded: frozenset = frozenset()
    headings: frozenset = frozenset()
    editions: frozenset = frozenset()
    concepts: frozenset = frozenset()
    region_id: int | None = None
    restored: tuple = ()


def packet(passage, index):
    return {"text": passage.text, "tokens": index.tokens(passage)}


def restore_headword(text, writing):
    if not writing:
        return text, ()
    pieces = []
    ranges = []
    previous = offset = 0
    for match in re.finditer(r"[～~]", text):
        prefix = text[previous : match.start()]
        pieces.extend((prefix, writing))
        offset += len(prefix)
        ranges.append((offset, offset + len(writing)))
        offset += len(writing)
        previous = match.end()
    pieces.append(text[previous:])
    return "".join(pieces), tuple(ranges)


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

        for batch in filters:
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
                .filter(writing__text__in=batch, entry__in=reader_entries(scope))
                .annotate(
                    match_rank=Window(
                        expression=RowNumber(),
                        partition_by=F("writing__text"),
                        order_by=rank,
                    )
                )
                .filter(match_rank__lte=MATCHES_PER_FORM)
                .select_related("entry__usage_dialect", "writing")
                .only(
                    "entry_id",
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

    def tokens(self, passage):
        if not passage.restored:
            return self.plain_tokens(passage)
        tokens = []
        previous = 0
        for start, end in passage.restored:
            tokens.extend(
                self.plain_tokens(replace(passage, text=passage.text[previous:start]))
            )
            tokens.append(
                {"text": passage.text[start:end], "entries": [], "headword": True}
            )
            previous = end
        tokens.extend(self.plain_tokens(replace(passage, text=passage.text[previous:])))
        return tokens

    def plain_tokens(self, passage):
        value = passage.text
        found = []
        offset = 0
        linked = 0

        def append_text(text):
            if not text:
                return
            if found and not found[-1]["entries"]:
                found[-1]["text"] += text
            else:
                found.append({"text": text, "entries": []})

        for match in SCRIPT.finditer(value):
            append_text(value[offset : match.start()])
            offset = match.end()
            text = match.group()
            if match.lastgroup == "latin":
                entries = self.targets(text, passage) if linked < 40 else []
                if entries:
                    found.append({"text": text, "entries": entries})
                    linked += 1
                else:
                    append_text(text)
                continue
            cursor = 0
            while cursor < len(text) and linked < 40:
                start = match.start() + cursor
                for end in range(min(cursor + MAX_PHRASE, len(text)), cursor, -1):
                    phrase = text[cursor:end]
                    if phrase in passage.headings:
                        append_text(phrase)
                        cursor = end
                        break
                    quoted = start > 0 and value[start - 1] in "“【「‘"
                    if phrase in STOP_SINGLE and not quoted:
                        continue
                    entries = self.targets(phrase, passage)
                    if entries:
                        found.append({"text": phrase, "entries": entries})
                        linked += 1
                        cursor = end
                        break
                else:
                    append_text(text[cursor])
                    cursor += 1
            append_text(text[cursor:])
        append_text(value[offset:])
        return found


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
        self.concepts = defaultdict(set)

    def collect_senses(self):
        start = (self.page - 1) * self.page_size
        stop = start + self.page_size
        if self.kind == "concept":
            concept = public_object(public_concepts(self.scope), pk=self.pk)
            self.definition = concept.definition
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
                reviewed_proof__isnull=False,
            ).values_list("record_id", "sense_id", "number")
        )

        definition = Passage(
            public_note(
                public_evidenced_gloss(self.definition, by_entry[self.entry_id])
            )[:MAX_TEXT],
            excluded=frozenset(entry_ids),
            headings=frozenset(filter(None, (headings.get(self.entry_id, ""),))),
            concepts=frozenset([self.concept_id]) if self.concept_id else frozenset(),
        )
        payload_senses = [
            self.sense_data(
                row, by_entry[row.entry_id], headings.get(row.entry_id, ""), alignments
            )
            for row in senses
        ]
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
        seen = set()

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
            raw, source=None, source_number=None, translation=None, kind=None
        ):
            if not raw or len(passages) == MAX_EXAMPLES:
                return
            from_book = bool(source) or any(
                raw in (record.evidence.original_gloss or record.evidence.original_text)
                for record in records
                if record.edition.source in SOURCES
            )
            published = public_note(raw)
            display = book_body(published) if from_book else published
            if translation:
                body, note = display, None
            else:
                body, translation, note = split_translation(display)
            body = public_book_gloss(body, archived=from_book)
            if translation:
                translation = public_note(
                    public_book_gloss(translation, archived=from_book)
                )
            if note:
                note = public_book_gloss(note, archived=from_book)
            written = source.headword if source else heading
            expanded, restored = restore_headword(body, written)
            key = expanded.rstrip("。！？.!?；;")
            if not key.strip() or key in seen:
                return
            seen.add(key)
            passages.append(
                (
                    {
                        "original_text": published[:MAX_TEXT],
                        "translation": translation,
                        "note": note,
                        "source": citation(source) if source else None,
                        "source_sense_number": source_number,
                        "type": kind or "例句",
                    },
                    context(expanded, source, restored),
                    context(translation or "", source),
                )
            )

        for record in records:
            original = record.evidence.original_gloss or record.evidence.original_text
            parsed = parse_definition(original)
            source_examples = documented_examples(record)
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
                    for example in source_examples.get(item.number, ()):
                        add_example(example, record, item.number)
        if isinstance(sense.examples, list):
            for example in sense.examples:
                if isinstance(example, str):
                    add_example(example)
                elif isinstance(example, dict):
                    add_example(
                        as_text(example.get("content")) or as_text(example.get("text")),
                        translation=as_text(example.get("translation"))
                        or as_text(example.get("explain"))
                        or None,
                        kind=as_text(example.get("type")),
                    )
        return (
            {
                "id": sense.pk,
                "entry_id": sense.entry_id,
                "sense_number": sense.sense_number,
                "sources": source_rows,
            },
            context(
                reader_gloss(
                    public_note(
                        public_evidenced_gloss(
                            sense.gloss, records, sense_number=sense.sense_number
                        )
                    ),
                    passages,
                )
            ),
            passages,
        )

    def data(self, request):
        count, definition, sense_rows, source_rows = self.collect()
        passages = [definition]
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
            public_note(concept.definition)[:MAX_TEXT], concepts=frozenset([concept.pk])
        )
        return JsonResponse(
            {
                "subject": {"kind": "concept", "id": concept.pk},
                "definition": packet(definition, ReaderIndex([definition], scope)),
                "senses": [],
                "sources": [],
                "count": 0,
                "next": None,
            }
        )
    return ReaderPage(
        station_scope(request), kind, int(subject_id), page, page_size, sense_ids
    ).response(request)
