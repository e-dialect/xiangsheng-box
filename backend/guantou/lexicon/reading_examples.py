"""Searchable examples of a character. They do not attest a compound reading."""

import re

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.db.models.functions import Trim

from guantou.models import Entry, EntrySense, EntryWriting, PronunciationVariant

from .credits import public_credits, public_record
from .literary_example_lists import additional_fragments
from .models import ReadingExample, SourceRecord
from .sources import LITERARY

HAN = r"〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af"
FRAGMENT = re.compile(rf"[{HAN}～]{{2,4}}")
EXPLANATION = re.compile(rf"[{HAN}]{{1,12}}[：:]([{HAN}～]{{2,4}})")
NAME_NOTE = re.compile(r"[地人山水河村县省国族姓市镇乡路湖岛]名|地名用字|用于姓名")


def examples_for_record(record):
    """Keep the entire gloss intact. Accept only complete, unquoted example lists."""
    if record.kind != SourceRecord.Kind.READING or not re.fullmatch(
        rf"[{HAN}]", record.headword
    ):
        return []
    gloss = (record.raw or {}).get("释义")
    if not isinstance(gloss, str) or "～" not in gloss or NAME_NOTE.search(gloss):
        return []
    text = gloss.strip().removesuffix("。")
    if match := EXPLANATION.fullmatch(text):
        parts = [match[1]]
    else:
        parts = additional_fragments(gloss, record.headword) or re.split(
            "[，、；。]", text
        )
    examples = []
    for position, part in enumerate(parts):
        fragment = part.strip()
        if "～" not in fragment or not FRAGMENT.fullmatch(fragment):
            return []
        writing = fragment.replace("～", record.headword)
        if len(writing) >= 3 and writing.endswith(("省", "市", "县", "镇", "乡", "村")):
            return []
        examples.append(
            ReadingExample(
                record=record, position=position, fragment=fragment, writing=writing
            )
        )
    return examples


@transaction.atomic
def rebuild_examples(edition_id=None):
    """Reconcile by stable source position without replacing source records or entries."""
    records = SourceRecord.objects.filter(edition__source=LITERARY)
    if edition_id is not None:
        records = records.filter(edition_id=edition_id)
    existing = {
        (row.record_id, row.position): row
        for row in ReadingExample.objects.filter(record_id__in=records.values("pk"))
    }
    add, change = [], []
    total = 0
    for record in records.only("id", "headword", "raw", "kind").iterator():
        for example in examples_for_record(record):
            total += 1
            old = existing.pop((record.pk, example.position), None)
            if not old:
                add.append(example)
            elif old.writing != example.writing or old.fragment != example.fragment:
                example.pk = old.pk
                change.append(example)
    ReadingExample.objects.bulk_create(add, batch_size=500)
    ReadingExample.objects.bulk_update(change, ["writing", "fragment"], batch_size=500)
    if existing:
        ReadingExample.objects.filter(
            pk__in=[row.pk for row in existing.values()]
        ).delete()
    return {
        "examples": total,
        "created": len(add),
        "updated": len(change),
        "removed": len(existing),
    }


def public_reading_records(scope):
    """Only a matching, still-public source reading can support derived information."""
    from .queries import public_records

    primary = EntryWriting.objects.filter(
        entry_id=OuterRef("entry_id"),
        is_current=True,
        status=EntryWriting.Status.REVIEWED,
        relation_type=EntryWriting.RelationType.PRIMARY,
        writing__text=OuterRef("headword"),
    )
    sense = EntrySense.objects.filter(
        entry_id=OuterRef("entry_id"),
        status=EntrySense.Status.REVIEWED,
        sense_number=1,
        gloss=Trim(OuterRef("evidence__original_gloss")),
    )
    records = public_records(scope).filter(
        Exists(primary),
        Exists(sense),
        entry__status=Entry.Status.REVIEWED,
        edition__source=LITERARY,
        kind=SourceRecord.Kind.READING,
    )
    if scope is not None:
        records = records.filter(edition__scope_id__in=scope)
    return records


def public_examples(scope):
    # Keep the index as the outer relation so exact writing lookups stay bounded.
    records = public_reading_records(scope).filter(pk=OuterRef("record_id"))
    return ReadingExample.objects.filter(Exists(records))


def example_rows(scope, writing):
    examples = list(
        public_examples(scope)
        .filter(writing=writing)
        .select_related("record__edition", "record__entry", "record__literary_revision")
        .order_by("record_id", "position")
    )
    if not examples:
        return []
    # Only the pronunciation supported by this very book row may be shown.
    variants = PronunciationVariant.objects.filter(
        evidence_links__evidence_id__in={x.record.evidence_id for x in examples},
        status__in=[
            PronunciationVariant.Status.REVIEWED,
            PronunciationVariant.Status.DISPUTED,
        ],
    ).values(
        "evidence_links__evidence_id",
        "entry_id",
        "dialect_id",
        "id",
        "reading_type",
        "status",
        "plan_romanization",
        "plan_version",
    )
    readings = {}
    for variant in variants:
        key = (
            variant["evidence_links__evidence_id"],
            variant["entry_id"],
            variant["dialect_id"],
        )
        # Multiple variants without an explicit selector are ambiguous.
        readings[key] = None if key in readings else variant
    result = []
    with public_credits(scope):
        for example in examples:
            record = example.record
            key = (record.evidence_id, record.entry_id, record.entry.usage_dialect_id)
            reading = readings.get(key) or {}
            credit = public_record(record)
            revision = getattr(record, "literary_revision", None)
            plan = reading.get("plan_romanization", "")
            reliable = (
                reading.get("status") == PronunciationVariant.Status.REVIEWED
                and reading.get("plan_version", "").startswith("pxm-plan-")
                and re.fullmatch("[a-z]+ⁿ?[1-7]", plan)
            )
            result.append(
                {
                    "writing": example.writing,
                    "character": record.headword,
                    "fragment": example.fragment,
                    "position": example.position,
                    "entry_id": record.entry_id,
                    "reading_id": reading.get("id"),
                    "pinyin": plan if reliable else "",
                    "questionable": bool(revision and revision.questionable),
                    "reading_type": reading.get("reading_type", ""),
                    "status": reading.get("status", ""),
                    "source": " · ".join(
                        filter(None, (credit["title"], credit["locator"]))
                    ),
                }
            )
    return result
