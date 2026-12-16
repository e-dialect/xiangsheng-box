"""Backfill permanent addresses or apply reviewed, reversible-source mappings."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lexicon.anchors import (
    anchor_report,
    attach_reviewed,
    prepare_anchors,
    export_reviewed,
)
from lexicon.models import DictionaryEdition
from siteconfig.stations import root_for


class Command(BaseCommand):
    help = (
        "给底本义项编号，报告概念覆盖。默认回滚，只有明确提交已核对清单才建立公开关联。"
    )

    def add_arguments(self, parser):
        parser.add_argument("--edition", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--export-reviewed",
            action="store_true",
            help="只读导出当前版次已核对的精确对应 JSON",
        )
        parser.add_argument(
            "--reviewed", type=Path, help="人工审定的一组或多组义项 JSON"
        )
        parser.add_argument(
            "--publish",
            action="store_true",
            help="与 --apply --reviewed 同用，公开已审定的精确对应",
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        review = options["reviewed"]
        if options["export_reviewed"] and (apply or review or options["publish"]):
            raise CommandError("导出不能与导入、写入或发布参数同时使用")
        if options["publish"] and not (apply and review):
            raise CommandError("发布要求 --apply 和 --reviewed")
        if apply and review and not options["publish"]:
            raise CommandError("写入人工审定的公开概念还需 --publish")
        try:
            with transaction.atomic():
                root = root_for("pxm")
                editions = DictionaryEdition.objects.filter(
                    scope=root, edition=options["edition"]
                )
                if not editions.exists():
                    raise CommandError("请先导入指定版次")
                if options["export_reviewed"]:
                    self.stdout.write(
                        json.dumps(
                            export_reviewed(editions, root),
                            ensure_ascii=False,
                            indent=2,
                        )
                    )
                    return
                result = {
                    "applied": apply,
                    "new_source_sense_ids": prepare_anchors(editions),
                }
                if review:
                    decisions = json.loads(review.read_text(encoding="utf-8"))
                    if not isinstance(decisions, list) or not decisions:
                        raise ValueError("审定清单须为非空数组")
                    changes = []
                    for item in decisions:
                        if not isinstance(item, dict) or set(item) != {
                            "code",
                            "label",
                            "anchors",
                        }:
                            raise ValueError("每组应含 code、label、anchors 三个字段")
                        changes.append(
                            attach_reviewed(
                                item["anchors"],
                                editions,
                                root,
                                concept_code=item["code"],
                                label=item["label"],
                            )
                        )
                    result["reviewed"] = changes
                result["coverage"] = anchor_report(editions, root.descendant_ids())
                if not apply:
                    transaction.set_rollback(True)
        except (ValueError, OSError, LookupError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
