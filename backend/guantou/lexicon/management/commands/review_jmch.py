"""Review paired transcriptions with an explicit dry-run and no source edits."""

from collections import Counter
import csv
import hashlib
import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from guantou.models import EntryWriting, PronunciationVariant
from guantou.reading_scheme import PLAN_FIELDS, citation_plan, plan_values
from lexicon.jmch_review import (
    COLUMNS,
    DECISIONS,
    REPAIR_VERSION,
    RepairGuide,
    clean_cell,
    distinct_sources,
    export_reviews,
    records,
    review,
)
from lexicon.models import SourceRecord
from .convert_puxian_readings import owned_books, owned_legacy
from .import_hinghwa_lexicon import dialects


def check_answers(path, rows):
    """Match a returned CSV to the immutable export. Never publish it directly."""
    by_code = {row[0]: list(map(clean_cell, row[:10])) for row in rows}
    seen, counts = set(), Counter()
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        # Workbooks may have an empty first column and short instruction rows.
        start = None
        for line in reader:
            if start is None:
                if (
                    COLUMNS[0] in line
                    and tuple(line[line.index(COLUMNS[0]) :][:14]) == COLUMNS
                ):
                    start = line.index(COLUMNS[0])
                continue
            line = line[start:]
            if not any(line):
                continue
            key = line[0]
            if key in seen or by_code.get(key) != line[:10] or any(line[14:]):
                raise CommandError(
                    f"第 {reader.line_num} 行编号重复、原文变化或版本不符"
                )
            seen.add(key)
            decision, py, ipa, reason = (line[10:] + [""] * 4)[:4]
            if not any((decision, py, ipa, reason)):
                continue
            if (
                decision not in DECISIONS
                or (decision == "采纳建议" and not line[7])
                or (decision == "另行修订" and not (py or ipa))
            ):
                raise CommandError(f"第 {reader.line_num} 行结论或核定字段不完整")
            if py and len(citation_plan(py).split()) != len(line[2]):
                raise CommandError(f"第 {reader.line_num} 行核定拼音不符合逐字调号规则")
            counts[decision] += 1
    if not seen:
        raise CommandError("未发现可核对的回表记录")
    return dict(rows=len(seen), decisions=counts)


def derived_changes(candidates, apply, metrics):
    linked = SourceRecord.objects.filter(pk__in=candidates)
    primary = dict(
        EntryWriting.objects.filter(
            entry_id__in=linked.values("entry_id"),
            is_current=True,
            relation_type="primary",
            status__in=["draft", "reviewed"],
        ).values_list("entry_id", "writing__text")
    )
    regions = dialects()
    targets = {}
    for source in (owned_books, owned_legacy):
        for record, variant, expected in source(linked, regions, None):
            if variant.pk in targets:
                raise CommandError("同一读音有多条整理候选，未写入")
            if (
                not expected
                or primary.get(variant.entry_id) != record.headword
                or variant.status not in ("draft", "reviewed")
            ):
                metrics["skipped"] += 1
                continue
            targets[variant.pk] = (candidates[record.pk], expected)

    qs = PronunciationVariant.objects.filter(pk__in=targets).order_by("id")
    if apply:
        qs = qs.select_for_update()
    pending = []
    for variant in qs:
        row, expected = targets[variant.pk]
        plan = plan_values(row[7], "逐字音整理 · " + row[8])
        plan["plan_version"] = REPAIR_VERSION
        if all(getattr(variant, field) == value for field, value in plan.items()):
            metrics["already"] += 1
            continue
        if any(getattr(variant, field) != value for field, value in expected.items()):
            metrics["skipped"] += 1
            continue
        for field, value in plan.items():
            setattr(variant, field, value)
        pending.append(variant)
    return pending


class Command(BaseCommand):
    help = "核对《莆仙方言简明词汇》原表与旧站校订。仅允许更新有独立依据的派生拼音，录音和原文不变。"

    def add_arguments(self, parser):
        parser.add_argument("--export", help="写入全新 CSV 文件")
        parser.add_argument("--answers", help="检查专家返回的 CSV，不会自动采纳")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expect-sha256", help="指定预演返回的修订摘要")

    @transaction.atomic
    def handle(self, *args, **options):
        apply = options["apply"]
        if apply and (
            not options["expect_sha256"] or options["answers"] or options["export"]
        ):
            raise CommandError("写入前需独立预览，指定 --apply --expect-sha256 摘要")
        sources = list(records())
        if not any(item.version == "原表" for item in sources):
            raise CommandError("没有找到可公开的原表")
        guide = RepairGuide.build(sources)
        rows = [review(item, guide) for item in distinct_sources(sources)]
        metrics = Counter()
        candidates = {}
        for item in sources:
            row = review(item, guide)
            if row[5] == "已整理":
                candidates[item.record_id] = row
        pending = derived_changes(candidates, apply, metrics)
        changes = [
            (
                r.pk,
                r.entry_id,
                r.ipa,
                r.base_romanization,
                r.plan_romanization,
                r.plan_note,
            )
            for r in pending
        ]
        digest = hashlib.sha256(json.dumps(changes).encode()).hexdigest()
        report = dict(
            rows=len(rows),
            summary=Counter(row[5] for row in rows),
            proposals=len(candidates),
            changes=len(pending),
            sha256=digest,
            applied=apply,
            **metrics,
        )
        if options["answers"]:
            report["answers"] = check_answers(options["answers"], rows)
        if options["export"]:
            with open(
                options["export"],
                "x",
                encoding="utf-8-sig",
                newline="",
                opener=lambda path, flags: os.open(path, flags, 0o600),
            ) as stream:
                export_reviews(stream, rows)
        if apply:
            if digest != options["expect_sha256"]:
                raise CommandError("候选与预演不同，请重新核对")
            PronunciationVariant.objects.bulk_update(
                pending, PLAN_FIELDS, batch_size=100
            )
        return json.dumps(report, ensure_ascii=False)
