import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from lexicon.attested_labels import handle_batch
from lexicon.queries import public_concepts
from siteconfig.stations import root_for


class Command(BaseCommand):
    help = "从莆仙公开辞书的单一明确简名生成书证索引，默认预演回滚。"

    def add_arguments(self, parser):
        parser.add_argument("--edition", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--withdraw", action="store_true")
        parser.add_argument(
            "--export", type=Path, help="导出此结果下本站公开概念的 code → label"
        )

    def handle(self, *args, **options):
        edition = options["edition"].strip()
        if not edition or len(edition) > 80:
            raise CommandError("请提供有效的公开辞书版次")
        target = options["export"]
        staged_file = None
        try:
            root = root_for("pxm")
            if root is None:
                raise ValueError("莆仙站地区未设置")
            with transaction.atomic():
                scope, result = handle_batch(
                    root, edition, withdraw=options["withdraw"]
                )
                if target:
                    catalog = dict(
                        public_concepts(scope)
                        .order_by("code")
                        .values_list("code", "label")
                    )
                    with NamedTemporaryFile(
                        mode="w",
                        encoding="utf-8",
                        dir=target.parent,
                        prefix=".attested-labels-",
                        delete=False,
                    ) as file:
                        staged_file = Path(file.name)
                        json.dump(catalog, file, ensure_ascii=False, indent=2)
                        file.write("\n")
                    result["catalog_count"] = len(catalog)
                if not options["apply"]:
                    transaction.set_rollback(True)
            if staged_file:
                staged_file.replace(target)
        except (OSError, ValueError, LookupError, IntegrityError) as exc:
            raise CommandError(str(exc)) from exc
        finally:
            if staged_file:
                staged_file.unlink(missing_ok=True)
        self.stdout.write(
            json.dumps({**result, "applied": options["apply"]}, ensure_ascii=False)
        )
