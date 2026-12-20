import json
import sys
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from lexicon.literary_revision import attach_revision


class Command(BaseCommand):
    help = "将二次修订附在不可变的原书记录上，默认回滚。用 - 从标准输入读取。"

    def add_arguments(self, parser):
        parser.add_argument("--input", required=True)
        parser.add_argument("--edition", required=True)
        parser.add_argument("--base-sha256", required=True)
        parser.add_argument("--sha256", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        source = options["input"]
        data = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
        with transaction.atomic():
            report = attach_revision(
                data, options["edition"], options["base_sha256"], options["sha256"]
            )
            if not options["apply"]:
                transaction.set_rollback(True)
        return json.dumps({"applied": options["apply"], **report})
