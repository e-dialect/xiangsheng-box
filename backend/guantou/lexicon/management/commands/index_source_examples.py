import json

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from lexicon.example_index import rebuild_source_examples


class Command(BaseCommand):
    help = "按指定版次归并用例正文，保留每条书证。默认只预演。"

    def add_arguments(self, parser):
        parser.add_argument("--edition-id", type=int, action="append", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expect", help="预演所得的 SHA-256")

    def handle(self, *args, **options):
        if options["apply"] and not options["expect"]:
            raise CommandError("写入前须提供预演摘要 --expect")
        try:
            result = rebuild_source_examples(
                options["edition_id"], apply=options["apply"], expect=options["expect"]
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        except IntegrityError as exc:
            raise CommandError("用例已变化，请重新预演") from exc
        return json.dumps(result, ensure_ascii=False, sort_keys=True)
