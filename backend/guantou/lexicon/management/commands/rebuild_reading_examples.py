import json

from django.core.management.base import BaseCommand
from django.db import transaction

from lexicon.reading_examples import rebuild_examples


class Command(BaseCommand):
    help = "重建字例索引，默认在事务结束时回滚。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--edition-id", type=int)

    def handle(self, *args, **options):
        with transaction.atomic():
            report = rebuild_examples(edition_id=options["edition_id"])
            if not options["apply"]:
                transaction.set_rollback(True)
        return json.dumps({"applied": options["apply"], **report}, ensure_ascii=False)
