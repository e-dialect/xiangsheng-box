"""Compact public postings. Tokens and scores never leave the search layer."""

from array import array
from collections import Counter, defaultdict
from functools import cached_property
from math import log1p
import re
from struct import Struct

from django.db.models import Exists, OuterRef, Q
from lexicon.credits import public_note
from lexicon.example_queries import published_examples, search_projections
from lexicon.models import ConceptAlias, SourceRecord, SenseRelation, SemanticNeighbor
from lexicon.queries import (
    public_entries,
    public_expression_links,
    public_concept_profiles,
    public_edges,
    public_records,
    public_topics,
)
from ..models import Entry, EntryWriting, EntrySense, EvidenceLink

WEIGHTS = ((3.5, 0.20), (3.2, 0.25), (1.6, 0.70), (0.7, 0.80))
VARIANTS = str.maketrans(
    "飯驚儂茨鍋燒聽麥說話頭兒親學雞魚風來臺裡個",
    "饭惊侬厝锅烧听麦说话头儿亲学鸡鱼风来台里个",
)
WORDS = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]+|[^\W_]+")
POST = Struct("<IIBBH")  # previous posting, document, field, frequency, length
HEAD = Struct("<II")
TERM = Struct(
    "<QIII"
)  # exact Unicode key, next collision, posting head, document frequency
LIMIT = 256


def normalize(text):
    return text.casefold().translate(VARIANTS)


def tokens(text):
    for word in WORDS.findall(normalize(text)):
        yield from word
        for i in range(1, len(word)):
            yield word[i - 1 : i + 1]


def searchable(scope):
    owned = SourceRecord.objects.filter(entry_id=OuterRef("pk"), owns_entry=True)
    accessible = owned.filter(edition__public=True)
    if scope is not None:
        accessible = accessible.filter(edition__scope_id__in=scope)
    return public_entries(scope).filter(~Exists(owned) | Exists(accessible))


def reviewed(scope):
    return searchable(scope).filter(status=Entry.Status.REVIEWED)


class ShortCoverage:
    """Necessary conditions only. Collisions can require ranking, never exclude hits."""

    def __init__(self):
        self.bits = bytearray(65536)

    def excludes(self, scope, graph, text):
        for name in graph.concepts:
            self.mark(name)
        if self.possible(text):
            return False
        for n, (_, _, fields) in enumerate(BM25Index.documents(scope, {}), 1):
            forms = normalize(fields[0])
            for a, b in zip(forms, forms[1:]):
                self.bits[self.pair(a, b)] |= 2
            self.mark(normalize(fields[2]))
            self.mark(normalize(fields[3]))
            # Stop scanning once a hit is possible. Never reuse a partial mask.
            if n % 128 == 0 and self.possible(text):
                return False
        return not self.possible(text)

    def mark(self, value):
        for c in value:
            self.bits[ord(c) & 65535] |= 1

    @staticmethod
    def pair(a, b):
        return (ord(a) * 257 + ord(b)) & 65535

    def possible(self, text):
        text = normalize(text)
        # A writing contributes only when the entire needle occurs. Otherwise
        # BM25 needs two unigram hits or a bigram from the remaining fields.
        # Count positions so repeated characters also permit a bigram.
        return sum(self.bits[ord(c) & 65535] & 1 for c in text) >= 2 or all(
            self.bits[self.pair(a, b)] & 2 for a, b in zip(text, text[1:])
        )


class Postings:
    """Packed, append-only chains avoid a Python dict/list per rare bigram.

    The hash selects a bucket only. An exact pair of code points is always
    compared, even when two unrelated words land in the same bucket.
    """

    def __init__(self):
        self.terms = bytearray(TERM.size)
        self.rows = bytearray(POST.size)
        self._recent = {}

    @cached_property
    def bins(self):
        # A graph without postings does not need a quarter megabyte of heads.
        return array("I", [0]) * 65536

    def __len__(self):
        return len(self.terms) // TERM.size - 1

    def find(self, term, create=False):
        key = ord(term[0]) + 1
        if len(term) == 2:
            key |= (ord(term[1]) + 1) << 21
        # Mix both code points without Python's process-specific string hash.
        bucket = ((key * 11400714819323198485) >> 48) & 65535
        slot = self.bins[bucket]
        while slot:
            found, nxt, head, count = TERM.unpack_from(self.terms, slot)
            if found == key:
                return slot, head, count
            slot = nxt
        if not create:
            return 0, 0, 0
        slot = len(self.terms)
        self.terms.extend(TERM.pack(key, self.bins[bucket], 0, 0))
        self.bins[bucket] = slot
        return slot, 0, 0

    def append(self, term, doc, field, tf, length):
        # Common characters recur across documents and fields. Keep a small
        # write-through table while building, never a dict for the full corpus.
        previous = self._recent.get(term)
        if previous is None:
            slot, head, count = self.find(term, True)
            last = POST.unpack_from(self.rows, head)[1] if head else None
            if len(self._recent) >= 512:
                self._recent.clear()
        else:
            slot, head, count, last = previous
        if last != doc:
            count += 1
        offset = len(self.rows)
        self.rows.extend(
            POST.pack(
                head,
                doc,
                field,
                tf if tf < 256 else 255,
                length if length < 65536 else 65535,
            )
        )
        HEAD.pack_into(self.terms, slot + TERM.size - HEAD.size, offset, count)
        self._recent[term] = slot, offset, count, doc

    def read(self, head):
        while head:
            head, doc, field, tf, length = POST.unpack_from(self.rows, head)
            yield doc, field, tf, length


class BM25Index:
    def __init__(self):
        self.postings = Postings()
        self.lengths = [0] * 4
        # Keep boundaries between attested alternatives. A bag of characters
        # alone cannot distinguish a whole spelling from a Cartesian product.
        self.forms = bytearray()
        self.offsets = array("I", [0])
        self.ids = array("q")
        self.regions = []
        self.concepts = defaultdict(set)
        self.members = defaultdict(set)
        self.related = defaultdict(set)
        self.same = defaultdict(set)

    def _project(self, pk, region, fields):
        self.forms.extend(normalize(fields[0]).encode())
        self.offsets.append(len(self.forms))
        self.ids.append(pk)
        self.regions.append(region)

    def add(self, pk, region, fields):
        doc = len(self.ids)
        self._project(pk, region, fields)
        for field, text in enumerate(fields):
            if not text:
                continue
            counts = Counter(tokens(text))
            size = sum(counts.values())
            self.lengths[field] += size
            for term, frequency in counts.items():
                self.postings.append(term, doc, field, frequency, size)

    def rank(self, text, scope=None):
        total = len(self.ids)
        scores = defaultdict(float)
        overlap = Counter()
        needle = normalize(text).encode()
        attested = set()
        terms = {t: self.postings.find(t) for t in set(tokens(text))}
        for term in sorted(terms, key=lambda t: (-len(t), terms[t][2], t))[:24]:
            _, head, df = terms[term]
            if not df:
                continue
            frequencies = defaultdict(float)
            for doc, field, tf, length in self.postings.read(head):
                if scope is not None and self.regions[doc] not in scope:
                    continue
                if doc not in scores and len(scores) >= LIMIT:
                    continue
                if field == 0 and len(text) > 1 and doc not in attested:
                    if (
                        b"\0" in needle
                        or self.forms.find(
                            needle, self.offsets[doc], self.offsets[doc + 1]
                        )
                        < 0
                    ):
                        continue
                    attested.add(doc)
                weight, b = WEIGHTS[field]
                frequencies[doc] += (
                    weight * tf / (1 - b + b * length * total / self.lengths[field])
                )
                scores[doc] += 0
            idf = log1p((total - df + 0.5) / (df + 0.5))
            for doc, tf in frequencies.items():
                overlap[doc] += len(term)
                scores[doc] += len(term) * idf * (tf * 2.2) / (tf + 1.2)
        return {
            self.ids[i]: scores[i]
            for i in sorted(scores, key=scores.get, reverse=True)
            if overlap[i] >= min(2, len(text))
        }

    def neighbors(self, term):
        direct = self.concepts.get(normalize(term), ())
        for concept in direct:
            for other in self.related.get(concept, ()):
                yield from self.members.get(other, ())
            for entry in self.members[concept]:
                yield from self.same.get(entry, ())

    @staticmethod
    def _labels(scope):
        links = (
            public_expression_links(scope)
            .filter(
                concept__in=public_concept_profiles(),
                sense__status=EntrySense.Status.REVIEWED,
            )
            .order_by()
        )
        labels = defaultdict(list)
        for concept, label in ConceptAlias.objects.filter(public=True).values_list(
            "concept_id", "label"
        ):
            labels[concept].append(label)
        for pk, concept, label in links.values_list(
            "sense__entry_id", "concept_id", "concept__label"
        ).iterator():
            yield pk, concept, (label, *labels.get(concept, ()))

    @classmethod
    def graph(cls, scope, extra=None):
        index = cls()
        for pk, concept, names in cls._labels(scope):
            index.members[concept].add(pk)
            for name in names:
                index.concepts[normalize(name)].add(concept)
                if extra is not None:
                    extra[pk].append(name)
        if index.members:
            topics = public_topics(scope).filter(pk=OuterRef("topic_id"))
            for a, b in (
                SemanticNeighbor.objects.filter(public=True, rank__lte=5)
                .filter(Q(topic=None) | Exists(topics))
                .values_list("source_id", "target_id")
            ):
                if a in index.members and b in index.members:
                    index.related[a].add(b)
            for a, b in (
                public_edges(SenseRelation, scope)
                .filter(kind=SenseRelation.Kind.SAME_MEANING)
                .values_list("source__entry_id", "target__entry_id")
            ):
                index.same[a].add(b)

        return index

    @classmethod
    def build(cls, scope, *, graph=None, fingerprint=None, replay=False):
        extra = defaultdict(list)
        if graph is None:
            index = cls.graph(scope, extra)
        else:
            # Never populate postings on an object already visible to readers.
            # The public graph is read-only. Its normalized sets cannot reproduce
            # label multiplicity, so stream the original labels for scoring.
            index = cls()
            index.members = graph.members
            index.concepts = graph.concepts
            index.related = graph.related
            index.same = graph.same
            for pk, _, names in cls._labels(scope):
                extra[pk].extend(names)
        for pk, region, fields in cls.documents(scope, extra):
            if fingerprint is not None:
                fingerprint.update(repr((pk, region, fields)).encode())
            if replay:
                index._project(pk, region, fields)
            else:
                index.add(pk, region, fields)
        index.postings._recent.clear()
        return index

    @staticmethod
    def documents(scope, extra):
        notes = defaultdict(list)
        examples = (
            published_examples(scope)
            .filter(review_flags=[])
            .select_related("record__edition", "record__evidence", "example")
            # Legacy literary slots need their original gloss. Read it in
            # small batches rather than lazily reloading each source record.
            .defer("record__notes")
        )
        for row in examples.iterator(chunk_size=128):
            for projected in search_projections(row):
                notes[row.record.entry_id].extend(
                    (public_note(projected.text), public_note(projected.translation))
                )
        from ..v2_views import available_recording_links_for_user

        public_links = available_recording_links_for_user(None).filter(
            recording_id=OuterRef("recording_id")
        )
        withdrawn = EvidenceLink.objects.filter(
            ~Exists(public_links),
            evidence_id=OuterRef("evidence_id"),
            recording_id__isnull=False,
        )
        for pk, gloss in (
            public_records(scope)
            .filter(~Exists(withdrawn))
            .values_list("entry_id", "evidence__original_gloss")
            .iterator()
        ):
            if gloss:
                notes[pk].append(public_note(gloss))

        # Stream ordered relations: no N+1, no cartesian product, no retained source texts.
        from itertools import groupby

        def groups(rows):
            return (
                (pk, list(items))
                for pk, items in groupby(rows.iterator(), lambda x: x[0])
            )

        forms = groups(
            EntryWriting.objects.filter(is_current=True)
            .exclude(status="rejected")
            .order_by("entry_id")
            .values_list("entry_id", "writing__text", "writing__normalized_text")
        )
        senses = groups(
            EntrySense.objects.filter(status="reviewed")
            .order_by("entry_id")
            .values_list("entry_id", "gloss", "usage_note")
        )
        f = next(forms, None)
        s = next(senses, None)
        for pk, region, summary in (
            reviewed(scope)
            .order_by("id")
            .values_list("id", "usage_dialect_id", "summary")
            .iterator()
        ):
            while f and f[0] < pk:
                f = next(forms, None)
            while s and s[0] < pk:
                s = next(senses, None)
            writings = (
                {value for _, a, b in f[1] for value in (a, b) if value}
                if f and f[0] == pk
                else ()
            )
            glosses = {public_note(summary)}
            more = notes.pop(pk, [])
            if s and s[0] == pk:
                for _, gloss, note in s[1]:
                    glosses.add(public_note(gloss))
                    if note:
                        more.append(public_note(note))
            fields = (
                "\0".join(sorted(writings)),
                " ".join(extra.pop(pk, ())),
                " ".join(sorted(glosses)),
                " ".join(more),
            )
            yield pk, region, fields


def benchmark_local_search():
    """Only run on a fresh Django test database. Never seed an operator's DB."""
    from django.core.management import call_command
    from ..benchmark_search import REPORT

    REPORT.clear()
    call_command("test", "guantou.benchmark_search", interactive=False, verbosity=0)
    return REPORT
