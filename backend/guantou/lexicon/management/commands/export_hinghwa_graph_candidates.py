import json
from pathlib import Path
import sqlite3

from django.core.management.base import BaseCommand, CommandError

from lexicon.candidates import CandidateExport
from lexicon.models import DictionaryEdition
from siteconfig.stations import root_for


class Command(BaseCommand):
    help = "从公开辞书导出离线模型复核候选（JSONL）。"

    def add_arguments(self, parser):
        parser.add_argument("--edition", required=True)
        parser.add_argument(
            "--legacy", type=Path, help="与公开兴化语记旧词条版次一致的只读 SQLite"
        )
        parser.add_argument(
            "--limit", type=int, default=1000, help="最多导出的候选数，1–5000"
        )

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 5000:
            raise CommandError("--limit 必须为 1–5000")
        edition = options["edition"].strip()
        try:
            root = root_for("pxm")
            if (
                not root
                or not DictionaryEdition.objects.filter(
                    edition=edition, public=True, scope_id=root.pk
                ).exists()
            ):
                raise ValueError("莆仙站没有匹配的公开版次")
            export = CandidateExport(
                edition, root.descendant_ids(), options["limit"], options["legacy"]
            )
            for row in export.rows():
                self.stdout.write(
                    json.dumps(row, ensure_ascii=False, separators=(",", ":"))
                )
        except (LookupError, OSError, ValueError, sqlite3.Error) as exc:
            raise CommandError(str(exc)) from exc
