"""Join the second collation to the original book, never to a guessed sense."""

import csv
import hashlib
import io
import re
from itertools import zip_longest

from django.core.management.base import CommandError
from django.db import transaction

from .models import DictionaryEdition, LiteraryRevision, SourceRecord
from .reading_examples import HAN, public_reading_records
from .sources import LITERARY

# The second collation expands abbreviations, converts illustrative text to
# traditional characters and adds editorial hypotheses. These columns, however,
# refer exactly to the base transcription in its original printed order.
IDENTITY = {
    "汉语拼音": "汉语拼音",
    "原书简体字": "简体字",
    "初校繁体字": "繁体字",
    "义项": "义项",
    "文白读": "文白读",
    "原书方言拼音": "方言拼音",
    "PDF页码": "PDF页码",
    "初校备注": "校对备注",
}
DETAILS = {
    "修订繁体正字",
    "释义(繁)",
    "二次修订问题标签",
    "二次修订建议",
    "广韵匹配音韵地位",
    "莆仙理论推导文读",
}
LABELS = {
    "甲1": "注音与音义对应待核",
    "甲2": "音头对应待核",
    "乙1": "同形异字待分辨",
    "乙2": "正字修订",
    "丙1": "鼻尾待核",
    "丙2": "鼻尾待核",
    "丙3": "声韵调待核",
    "丁": "原书注音待核",
}


def _fields(row, record, number):
    if (
        None in row
        or any(x is None for x in row.values())
        or any(row[k] != record.raw.get(v) for k, v in IDENTITY.items())
    ):
        raise CommandError(f"第 {number} 行与底本不对应，停止导入")
    corrected = row["修订繁体正字"]
    if not re.fullmatch(rf"[{HAN}]", corrected):
        raise CommandError(f"第 {number} 行正字格式待核")
    label = row["二次修订问题标签"]
    flags = (
        []
        if label == "正常(音义地位吻合)"
        else [part.partition("-")[0] for part in label.split("；")]
    )
    if any(flag not in LABELS for flag in flags):
        raise CommandError(f"第 {number} 行存在未知校勘分类")
    return dict(
        corrected_form=corrected,
        corrected=corrected != row["初校繁体字"],
        questionable=bool(set(flags) - {"乙2"}),
        flags=flags,
        suggestion=row["二次修订建议"],
        inferred=row["莆仙理论推导文读"],
        gloss=row["释义(繁)"],
        rhyme=row["广韵匹配音韵地位"],
    )


@transaction.atomic
def attach_revision(data, edition_name, base_digest, digest):
    if not data or hashlib.sha256(data).hexdigest() != digest:
        raise CommandError("修订稿文件校验失败")
    edition = (
        DictionaryEdition.objects.select_for_update()
        .filter(source=LITERARY, edition=edition_name, checksum=base_digest)
        .first()
    )
    if not edition or not re.fullmatch("[0-9a-f]{64}", base_digest):
        raise CommandError("未找到校验值一致的《莆仙方言文读字汇》底本")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    headers = reader.fieldnames or []
    if len(set(headers)) != len(headers) or not set(IDENTITY).union(DETAILS) <= set(
        headers
    ):
        raise CommandError("修订稿表头不完整或有重名")
    base = edition.records.filter(kind=SourceRecord.Kind.READING).order_by("pk")
    matches = (
        base.select_related("literary_revision").defer("notes").iterator(chunk_size=500)
    )
    additions = []
    summary = dict(records=0, flagged=0, corrected=0, questionable=0, overlap=0)
    for number, (row, record) in enumerate(zip_longest(reader, matches), start=2):
        if row is None or record is None:
            raise CommandError("底本与修订稿记录总数不同")
        fields = _fields(row, record, number)
        old = getattr(record, "literary_revision", None)
        if old:
            if old.checksum != digest or any(
                getattr(old, k) != v for k, v in fields.items()
            ):
                raise CommandError("已有其他校勘结果，不能直接覆盖")
        else:
            additions.append(
                LiteraryRevision(record_id=record.pk, checksum=digest, **fields)
            )
        summary["records"] += 1
        summary["flagged"] += int(bool(fields["flags"]))
        summary["corrected"] += int(fields["corrected"])
        summary["questionable"] += int(fields["questionable"])
        summary["overlap"] += int(fields["corrected"] and fields["questionable"])
    if not summary["records"]:
        raise CommandError("修订稿没有数据")
    LiteraryRevision.objects.bulk_create(additions, batch_size=400)
    return {**summary, "created": len(additions)}


def revision_label(revision, initial_form):
    # Only expose the single, attested character being corrected.
    # Never forward the private collation, inferred form or editorial prose.
    label = {
        "corrected_form": revision.corrected_form,
        "corrected": revision.corrected,
        "questionable": revision.questionable,
        "labels": list(dict.fromkeys(LABELS[k] for k in revision.flags if k in LABELS)),
    }
    if (
        revision.corrected
        and isinstance(initial_form, str)
        and re.fullmatch(rf"[{HAN}]", initial_form)
    ):
        label["initial_form"] = initial_form
    return label


def entry_revisions(scope, ids):
    if not ids:
        return {}
    rows = (
        public_reading_records(scope)
        .filter(
            entry_id__in=ids,
            literary_revision__isnull=False,
        )
        .select_related("literary_revision")
    )
    return revision_labels(rows)


def revision_labels(rows):
    result = {}
    for record in rows:
        label = revision_label(record.literary_revision, record.raw.get("繁体字"))
        # A source attached to another sense is not a reading for the whole entry.
        if record.entry_id in result and label != result[record.entry_id]:
            result[record.entry_id] = None
        else:
            result[record.entry_id] = label
    return result


def revised_writings(scope, traditional):
    records = (
        public_reading_records(scope)
        .filter(literary_revision__corrected_form=traditional)
        .exclude(headword=traditional)
        .values("headword", "entry_id", "literary_revision__questionable")
        .order_by("literary_revision__questionable", "entry_id")
    )
    terms = {}
    for record in records:
        terms.setdefault(
            record["headword"],
            dict(
                writing=record["headword"],
                corrected_form=traditional,
                entry_id=record["entry_id"],
                questionable=record["literary_revision__questionable"],
            ),
        )
    return list(terms.values())
