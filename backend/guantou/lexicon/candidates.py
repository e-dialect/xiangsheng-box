"""Generate read-only, minimal-evidence review packets."""

from collections import defaultdict, deque
from hashlib import sha256
from itertools import combinations
import sqlite3
import unicodedata

from django.db.models import Count, Q

from guantou.models import EntrySenseConcept

from .models import ConceptRelation, ExpressionSource, SenseRelation, SourceRecord
from .queries import (
    public_concepts,
    public_edges,
    public_expression_links,
    public_records,
    public_senses,
    public_topics,
)
from .sources import LEGACY, checksum

RECORD_FIELDS = (
    "entry_id",
    "headword",
    "edition__source",
    "edition__edition",
    "source_key",
)
REVIEW_LABELS = (
    "related",
    "near_synonym",
    "same_concept",
    "homograph",
    "unrelated",
    "insufficient_evidence",
)
RELATED_LABELS = ("related", "unrelated", "insufficient_evidence")


def address(row):
    return {
        "source": row["edition__source"],
        "edition": row["edition__edition"],
        "key": row["source_key"],
    }


def anchor(row, *, sense_number=None, concept=None):
    item = {"writing": row["headword"], "record": address(row)}
    if sense_number is not None:
        item["sense_number"] = sense_number
    if concept is not None:
        item["concept"] = concept
    return item


def review_item(level, endpoints, signal, *, labels=REVIEW_LABELS, proposal=None):
    # Include direction for assertions, use a stable canonical order for
    # symmetric hypothesis signals at their respective generation sites.
    keys = [
        (
            *point["record"].values(),
            str(point.get("sense_number", "")),
            point.get("concept", {}).get("code", ""),
        )
        for point in endpoints
    ]
    raw = repr((level, signal, keys, proposal))
    result = {
        "key": "review-" + sha256(raw.encode()).hexdigest()[:32],
        "level": level,
        "endpoints": endpoints,
        "signal": signal,
        "labels": labels,
    }
    if proposal is not None:
        result["proposal"] = proposal
    return result


def allowed_text(text):
    compact = unicodedata.normalize("NFKC", text)
    return (
        "@" not in compact
        and "://" not in compact
        and "\n" not in compact
        and "\r" not in compact
        and sum(character.isdecimal() for character in compact) < 6
    )


def legacy_pairs(path, maximum):
    # Read only the original public flag and relation endpoints. Names,
    # recordings, notes, comments, and even the historical spellings stay out.
    with sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
    ) as connection:
        return connection.execute(
            """
            SELECT DISTINCT min(r.from_word_id, r.to_word_id), max(r.from_word_id, r.to_word_id)
            FROM word_word_related_words r
            JOIN word_word l ON l.id = r.from_word_id AND l.visibility = 1
            JOIN word_word h ON h.id = r.to_word_id AND h.visibility = 1
            WHERE r.from_word_id <> r.to_word_id
            ORDER BY 1, 2 LIMIT ?
            """,
            (maximum,),
        ).fetchall()


class CandidateExport:
    def __init__(self, edition, scope, limit, legacy=None):
        self.edition = edition
        self.scope = scope
        self.limit = limit
        self.scan_limit = limit * 2
        self.legacy = legacy
        self.records = public_records(scope).filter(
            edition__edition=edition, kind=SourceRecord.Kind.ENTRY
        )
        self.concepts = public_concepts(scope).filter(
            lexicon_profile__scope_id__in=scope
        )
        self.by_concept, self.by_entry = self.concept_anchors()

    def concept_anchors(self):
        exact = public_expression_links(self.scope).filter(
            concept__in=self.concepts,
            relation_type=EntrySenseConcept.RelationType.EXACT,
        )
        rows = (
            ExpressionSource.objects.filter(link__in=exact, record__in=self.records)
            .values(
                "record__entry_id",
                "record__headword",
                "record__edition__source",
                "record__edition__edition",
                "record__source_key",
                "link__sense__sense_number",
                "link__concept_id",
                "link__concept__code",
                "link__concept__label",
            )
            .order_by("link__concept_id", "id")[: self.scan_limit]
        )
        by_concept = defaultdict(list)
        by_entry = defaultdict(list)
        for row in rows:
            entry_id = row["record__entry_id"]
            point = anchor(
                {key: row[f"record__{key}"] for key in RECORD_FIELDS},
                sense_number=row["link__sense__sense_number"],
                concept={
                    "code": row["link__concept__code"],
                    "label": row["link__concept__label"],
                },
            )
            expressions = by_concept[row["link__concept_id"]]
            if len(expressions) < 3 and all(
                existing != point for existing in expressions
            ):
                expressions.append(point)
            by_entry[entry_id].append(point)
        return by_concept, by_entry

    def legacy_candidates(self):
        legacy_records = self.records.filter(edition__source=LEGACY)
        if not self.legacy:
            return
        source = legacy_records.values_list("edition__checksum", flat=True).first()
        if not source or checksum(self.legacy) != source:
            raise ValueError("旧库的校验和须与当前公开版次一致")
        pairs = legacy_pairs(self.legacy, self.scan_limit)
        ids = {str(value) for pair in pairs for value in pair}
        by_key = {
            row["source_key"]: row
            for row in legacy_records.filter(source_key__in=ids).values(*RECORD_FIELDS)
        }
        for source_id, target_id in pairs:
            left, right = by_key.get(str(source_id)), by_key.get(str(target_id))
            if left and right and left["entry_id"] != right["entry_id"]:
                yield review_item(
                    "entry",
                    [anchor(left), anchor(right)],
                    {"type": "legacy_related_words", "status": "hypothesis"},
                    labels=RELATED_LABELS,
                )

    def sense_candidates(self):
        senses = public_senses(self.scope)
        proof = self.records.order_by()
        rows = list(
            SenseRelation.objects.filter(
                status=SenseRelation.Status.PUBLISHED,
                source__in=senses,
                target__in=senses,
                evidence__in=proof,
                batch__isnull=True,
            )
            .filter(Q(region_id__in=self.scope) | Q(region__isnull=True))
            .values(
                "id",
                "source__entry_id",
                "target__entry_id",
                "source__sense_number",
                "target__sense_number",
                "kind",
            )
            .order_by("id")
            .distinct()[: self.scan_limit]
        )
        addresses = defaultdict(dict)
        through = (
            SenseRelation.evidence.through.objects.filter(
                senserelation_id__in=[row["id"] for row in rows], sourcerecord__in=proof
            )
            .values(
                "senserelation_id",
                *(f"sourcerecord__{field}" for field in RECORD_FIELDS),
            )
            .order_by("id")
        )
        for row in through.iterator():
            record = {field: row[f"sourcerecord__{field}"] for field in RECORD_FIELDS}
            addresses[row["senserelation_id"]].setdefault(record["entry_id"], record)
        for row in rows:
            records = addresses[row["id"]]
            sides = ("source", "target")
            if any(row[f"{side}__entry_id"] not in records for side in sides):
                continue
            points = [
                anchor(
                    records[row[f"{side}__entry_id"]],
                    sense_number=row[f"{side}__sense_number"],
                )
                for side in sides
            ]
            yield review_item(
                "sense",
                points,
                {
                    "type": "dictionary_sense_relation",
                    "kind": row["kind"],
                    "status": "observed",
                },
            )

    def known_concepts(self):
        for expressions in self.by_concept.values():
            for left, right in combinations(expressions, 2):
                yield review_item(
                    "sense",
                    [left, right],
                    {"type": "exact_concept_links", "status": "observed"},
                    labels=("same_concept", "insufficient_evidence"),
                )

    def concept_relation(self, source_id, target_id, signal, kind, region=None):
        left, right = self.by_concept[source_id][0], self.by_concept[target_id][0]
        proposal = {
            "source": left["concept"]["code"],
            "target": right["concept"]["code"],
            "kind": kind,
            "evidence": [left["record"], right["record"]],
        }
        if region is not None:
            proposal["region_id"] = region
        return review_item(
            "concept",
            [left, right],
            signal,
            labels=("near_synonym", *RELATED_LABELS),
            proposal=proposal,
        )

    def concept_relations(self):
        anchored = set(self.by_concept)
        rows = (
            public_edges(ConceptRelation, self.scope)
            .filter(
                source_id__in=anchored,
                target_id__in=anchored,
                evidence__in=self.records.order_by(),
            )
            .values("source_id", "target_id", "kind", "region_id", "id")
            .order_by("id")[: self.scan_limit]
        )
        for row in rows:
            yield self.concept_relation(
                row["source_id"],
                row["target_id"],
                {
                    "type": "published_concept_relation",
                    "kind": row["kind"],
                    "status": "observed",
                },
                row["kind"],
                row["region_id"],
            )

    def topic_candidates(self):
        for topic in public_topics(self.scope).order_by("id")[: self.scan_limit]:
            ids = (
                topic.concepts.filter(pk__in=self.by_concept)
                .order_by("code")
                .values_list("id", flat=True)[:6]
            )
            for source_id, target_id in combinations(ids, 2):
                yield self.concept_relation(
                    source_id,
                    target_id,
                    {
                        "type": "shared_topic",
                        "slug": topic.slug,
                        "status": "hypothesis",
                    },
                    ConceptRelation.Kind.RELATED,
                )

    def homographs(self):
        forms = (
            self.records.values("headword")
            .annotate(entries=Count("entry_id", distinct=True))
            .filter(entries__gt=1)
            .order_by("headword")[: self.scan_limit]
        )
        for form in forms:
            rows = (
                self.records.filter(headword=form["headword"])
                .values(*RECORD_FIELDS)
                .order_by("entry_id", "id")[:8]
            )
            points = {}
            for row in rows:
                # Known sense addresses clarify examples like 双孩儿; when
                # no concept is known, leave the record as an entry hypothesis.
                entry_id = row["entry_id"]
                matches = self.by_entry.get(entry_id, ())
                known = next(
                    (point for point in matches if point["record"] == address(row)),
                    None,
                )
                points.setdefault(entry_id, known or anchor(row))
            for left, right in combinations(points.values(), 2):
                if left.get("concept") and left.get("concept") == right.get("concept"):
                    continue  # Covered by the exact concept-link stream.
                yield review_item(
                    "entry",
                    [left, right],
                    {"type": "shared_writing", "status": "hypothesis"},
                )

    def rows(self):
        # Cycle through input types so a long source corpus cannot starve
        # homographs, reviewed relations, topics, or the legacy associations.
        streams = deque(
            map(
                iter,
                (
                    self.legacy_candidates(),
                    self.sense_candidates(),
                    self.known_concepts(),
                    self.concept_relations(),
                    self.topic_candidates(),
                    self.homographs(),
                ),
            )
        )
        seen = set()
        while streams and len(seen) < self.limit:
            iterator = streams.popleft()
            try:
                row = next(iterator)
            except StopIteration:
                continue
            streams.append(iterator)
            if row["key"] not in seen and all(
                allowed_text(point["writing"])
                and allowed_text(point.get("concept", {}).get("label", ""))
                for point in row["endpoints"]
            ):
                seen.add(row["key"])
                yield row
