import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from lexicon.decisions import ingest_manifest, withdraw_batch
from lexicon.models import GraphBatch


class Command(BaseCommand):
    help = "载入离线模型候选或撤回指定批次。"

    def add_arguments(self, parser):
        subparsers = parser.add_subparsers(dest="operation", required=True)
        stage = subparsers.add_parser("ingest")
        stage.add_argument("manifest", type=Path)
        stage.add_argument("--publish", action="store_true")
        withdrawal = subparsers.add_parser("withdraw")
        withdrawal.add_argument("batch")

    def handle(self, *args, **options):
        try:
            if options["operation"] == "ingest":
                manifest = json.loads(options["manifest"].read_text(encoding="utf-8"))
                batch, results = ingest_manifest(manifest, publish=options["publish"])
                report = {
                    "batch": batch.key,
                    "state": batch.state,
                    "results": dict(results),
                }
            else:
                batch = GraphBatch.objects.get(key=options["batch"])
                report = {"batch": batch.key, "withdrawn": withdraw_batch(batch.pk)}
        except (OSError, ValueError, GraphBatch.DoesNotExist) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
