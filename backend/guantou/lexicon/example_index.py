"""Build a lossless example index from immutable, separately authorised sources."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import re

from django.db import transaction

from guantou.models import EntrySense
from .anchors import address
from .example_parsing import documented_examples, restore_headword, split_translation
from .models import (
    DictionaryEdition,
    ExampleText,
    SourceExample,
    SourceRecord,
    SourceSenseAnchor,
)
from .parsing import parse_definition
from .reading_examples import examples_for_record
from .sources import DICTIONARY, JMCH, LEGACY, LITERARY

# Version 2 splits printed lists and distinguishes printed notes from translations.
VERSION = 2
SUPPORTED = {DICTIONARY, JMCH, LEGACY, LITERARY}


def digest(value):
    data = json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    return sha256(data.encode()).hexdigest()


def source_digest(record):
    return digest(
        [
            record.edition_id,
            record.edition.checksum,
            record.edition.source,
            record.entry_id,
            record.owns_entry,
            record.source_key,
            record.evidence_id,
            record.kind,
            record.headword,
            record.evidence.original_gloss,
            record.evidence.original_text,
        ]
    )


def example_text(fragment, headword, kind):
    body, translation, note = split_translation(fragment, printed=True)
    text, ranges = restore_headword(body, headword)
    fields = {
        "kind": kind,
        "headword": headword,
        "text": text,
        "translation": translation or "",
        "note": note or "",
        "ranges": [list(pair) for pair in ranges],
    }
    return ExampleText(key=digest(fields), **fields)


def intact(example):
    """Only display a shared row if its stored fields still match the content key."""
    return example.pk == digest(
        {
            field.name: getattr(example, field.name)
            for field in ExampleText._meta.fields
            if not field.primary_key
        }
    )


def problems(example, fragment):
    body = example.text
    if (
        not body.strip()
        or any(c in body for c in "△｜|")
        or (example.note and fragment.count("（") != fragment.count("）"))
        or any(
            body.count(left) != body.count(right)
            for left, right in [("（", "）"), ("(", ")")]
        )
    ):
        yield "punctuation"
    if not example.ranges:
        yield "no_placeholder"
    if "（" in body or "(" in body:
        yield "inline_parentheses"
    if re.search(r"[～~]", example.translation + example.note):
        yield "annotation_placeholder"
    if re.search(r"[①-⑳]", fragment):
        yield "reference"


def prepared(record, anchors, readings):
    """Do not use the single unsplit archive sense as a guessed sub-sense."""
    source = record.edition.source
    original = record.evidence.original_gloss or record.evidence.original_text
    if source == LITERARY:
        parts = {1: [row.fragment for row in examples_for_record(record)]}
        if record.raw.get("释义") != original and parts[1]:
            raise ValueError("字例快照与原文不符，须先复核")
        reading = readings.get(record.entry_id)
        if reading and reading[1].strip() == original.strip():
            sense_ids = {1: reading[0]}
        else:
            sense_ids = {}
        numbering = False
        kind = ExampleText.Kind.READING
    else:
        parts = documented_examples(record)
        if not parts:
            return
        parsed = parse_definition(original, source=source)
        kind = ExampleText.Kind.USAGE
        numbering = any(
            problem[0] == "irregular-sense-number" for problem in parsed.issues
        )
        sense_ids = {}
        for item in parsed.senses:
            anchor = anchors.get((record.pk, item.number))
            if not anchor:
                continue
            if (
                anchor.code != address(record, item.number, item.gloss)
                or anchor.gloss != item.gloss
            ):
                raise ValueError("底本义项已变化，请另建版次核对")
            if (
                anchor.sense_id
                and anchor.sense.entry_id == record.entry_id
                and (
                    (
                        anchor.reviewed_proof_id
                        and anchor.reviewed_proof.record_id == record.pk
                        and anchor.reviewed_proof.link.sense_id == anchor.sense_id
                    )
                    or (
                        anchor.sense.sense_number == item.number
                        and (
                            anchor.sense.gloss.strip() == item.gloss.strip()
                            or (
                                not record.owns_entry
                                and len(parsed.senses) == 1
                                and anchor.sense.gloss.strip() == original.strip()
                            )
                        )
                    )
                )
            ):
                sense_ids[item.number] = anchor.sense_id
    stamp = source_digest(record)
    for number, fragments in parts.items():
        for position, fragment in enumerate(fragments):
            example = example_text(fragment, record.headword, kind)
            flags = list(problems(example, fragment))
            if numbering:
                flags.append("numbering")
            if number not in sense_ids:
                flags.append("unaligned")
            yield example, SourceExample(
                record_id=record.pk,
                source_sense_number=number,
                position=position,
                fragment=fragment,
                example_id=example.key,
                sense_id=sense_ids.get(number),
                parser_version=VERSION,
                input_digest=stamp,
                review_flags=flags,
            )


def slot(row):
    return row.record_id, row.source_sense_number, row.position


def signature(row, *, version=None):
    return [
        row.example_id,
        row.fragment,
        row.sense_id,
        row.parser_version if version is None else version,
        row.input_digest,
        row.review_flags,
    ]


@transaction.atomic
def rebuild_source_examples(edition_ids, *, apply=False, expect=None):
    """Add missing citations only. Never change an existing, potentially reviewed slot."""
    editions = list(
        DictionaryEdition.objects.filter(pk__in=edition_ids)
        .order_by("pk")
        .select_for_update()
    )
    if (
        not editions
        or len(editions) != len(set(edition_ids))
        or any(d.source not in SUPPORTED for d in editions)
    ):
        raise ValueError("须指定可解析的辞书版次")
    records = SourceRecord.objects.filter(edition__in=editions)
    anchors = {
        (a.record_id, a.number): a
        for a in SourceSenseAnchor.objects.filter(record__edition__in=editions)
        .select_related("sense", "reviewed_proof__link")
        .only(
            "record_id",
            "number",
            "code",
            "gloss",
            "sense_id",
            "reviewed_proof_id",
            "reviewed_proof__record_id",
            "reviewed_proof__link__sense_id",
            "sense__entry_id",
            "sense__sense_number",
            "sense__gloss",
        )
        .iterator(chunk_size=500)
    }
    readings = {
        entry: (pk, gloss)
        for entry, pk, gloss in EntrySense.objects.filter(
            entry_id__in=records.filter(kind=SourceRecord.Kind.READING).values(
                "entry_id"
            ),
            sense_number=1,
        ).values_list("entry_id", "pk", "gloss")
    }
    old = {
        slot(x): signature(x)
        for x in SourceExample.objects.filter(
            record__edition__in=editions
        ).select_for_update()
    }
    added, contents, inventory = [], {}, []
    counts = defaultdict(Counter)
    for record in (
        records.select_related("edition", "evidence")
        .defer("notes")
        .order_by("pk")
        .iterator(chunk_size=500)
    ):
        report = counts[record.edition.source]
        report["records"] += 1
        for example, row in prepared(record, anchors, readings):
            contents.setdefault(example.key, example)
            prior = old.pop(slot(row), None)
            if prior is None:
                added.append(row)
            elif prior != signature(row) and prior != signature(row, version=1):
                # Identical v1 slots can stay in place. Never rewrite a changed slot.
                raise ValueError("既有用例与底本、义项或校对状态不符，不覆盖原校对")
            inventory.append([slot(row), signature(row), prior is None])
            report["occurrences"] += 1
            report["review"] += bool(row.review_flags)
            report["unaligned"] += row.sense_id is None
    if old:
        raise ValueError("存在无法重现的旧用例，不会自动删除")
    known = ExampleText.objects.in_bulk(contents.keys())
    for key, row in known.items():
        if any(
            getattr(row, field.name) != getattr(contents[key], field.name)
            for field in ExampleText._meta.fields
        ):
            raise ValueError("既有用例正文已变化，不覆盖原校对")
    fresh = [row for key, row in contents.items() if key not in known]
    fingerprint = digest(
        [
            VERSION,
            [(d.id, d.checksum, d.source, d.scope_id) for d in editions],
            inventory,
            sorted(x.key for x in fresh),
        ]
    )
    if expect is not None and fingerprint != expect:
        raise ValueError("本次计划与预演不符，未写入")
    if apply:
        ExampleText.objects.bulk_create(fresh, batch_size=400)
        SourceExample.objects.bulk_create(added, batch_size=400)
    return {
        "sources": dict(counts),
        "occurrences": len(inventory),
        "texts": len(contents),
        "new_occurrences": len(added),
        "new_texts": len(fresh),
        "sha256": fingerprint,
        "applied": apply,
    }
