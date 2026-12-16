from pathlib import Path
import io
import json
import sqlite3
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from guantou.models import Dialect

from lexicon.reference_index import direct_index
from lexicon.anchors import prepare_anchors
from lexicon.editorial import install_editorial_index
from lexicon.importing import EditionImporter
from lexicon.models import DictionaryEdition
from lexicon.sources import DICTIONARY, JMCH, LEGACY, LITERARY

INPUTS = {
    "dictionary": DICTIONARY,
    "literary": LITERARY,
    "jmch": JMCH,
    "legacy": LEGACY,
}


def dialects():
    root = Dialect.objects.get(code="闽", parent__isnull=True)
    puxian = Dialect.objects.get(code="莆仙", parent=root)
    putian = Dialect.objects.get(code="莆田", parent=puxian)
    xianyou = Dialect.objects.get(code="仙游", parent=puxian)
    city = Dialect.objects.get(code="城里", parent=putian)
    mountain = Dialect.objects.get(code="山里", parent=puxian)
    youyang = Dialect.objects.get(code="游洋", parent=mountain)
    xinxian = Dialect.objects.get(code="新县", parent=mountain)
    return {
        "莆仙": puxian,
        "莆": putian,
        "仙": xianyou,
        "城里": city,
        "城关": Dialect.objects.get(code="城关", parent=xianyou),
        "山里": mountain,
        "游洋": youyang,
        "仙游游洋": youyang,
        "山里游洋": youyang,
        "新县": xinxian,
        "莆田新县": xinxian,
        "山里新县": xinxian,
    }


class Command(BaseCommand):
    help = "导入指定版次的兴化语记辞书。默认在事务结束时撤销写入。"

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirmed-freeze",
            action="store_true",
            help="生产环境合并旧库仅限已经停写的最终快照",
        )
        for name in INPUTS:
            parser.add_argument(f"--{name}", type=Path)
        parser.add_argument(
            "--edition", required=True, help="每份输入使用的固定版次标签"
        )
        parser.add_argument("--apply", action="store_true", help="提交辞书和图谱事务")
        parser.add_argument(
            "--index-direct",
            action="store_true",
            help="为已公开、单一且直接的辞书义同关系建立概念",
        )
        parser.add_argument(
            "--publish", action="store_true", help="将本次提交的版次设为公开"
        )

    def handle(self, *args, **options):
        paths = [
            (source, options[name]) for name, source in INPUTS.items() if options[name]
        ]
        if (
            options["legacy"]
            and settings.ENVIRONMENT == "production"
            and not (options["confirmed_freeze"] and options["apply"])
        ):
            raise CommandError(
                "旧词条只能在停写后使用最终快照并显式确认，演练须使用隔离库"
            )
        if not paths:
            raise CommandError("至少指定一个辞书来源")
        if options["publish"] and not options["apply"]:
            raise CommandError("--publish 需要 --apply")
        edition_label = options["edition"].strip()
        if not edition_label or len(edition_label) > 80:
            raise CommandError("版次标签须为 1 至 80 字")
        report = {"edition": edition_label, "applied": options["apply"], "sources": {}}
        try:
            with transaction.atomic():
                regions = dialects()
                newly_public = set()
                for source, path in paths:
                    if not path.is_file():
                        raise CommandError(f"文件不存在：{path}")
                    edition, counts = EditionImporter(
                        source, edition_label, path, regions, publish=options["publish"]
                    ).run()
                    if edition.public and (
                        "records" in counts or "published_records" in counts
                    ):
                        newly_public.add(edition.pk)
                    report["sources"][source] = counts
                # Sources can be ingested independently. Use the editions of
                # the same release label when extending the editorial index.
                report["indexed_concepts"] = install_editorial_index(
                    DictionaryEdition.objects.filter(edition=edition_label),
                    regions["莆仙"],
                    newly_public,
                )
                # Evidence from a second book may resolve the first book's
                # readings. Re-index only on publication, in this transaction.
                if newly_public:
                    output = io.StringIO()
                    call_command(
                        "convert_puxian_readings",
                        edition=edition_label,
                        apply=True,
                        stdout=output,
                    )
                    report["readings"] = json.loads(output.getvalue())["counts"]
                if options["index_direct"]:
                    report["direct_index"] = direct_index(
                        DictionaryEdition.objects.filter(edition=edition_label),
                        regions["莆仙"],
                    )
                report["new_source_sense_ids"] = prepare_anchors(
                    DictionaryEdition.objects.filter(
                        edition=edition_label, scope=regions["莆仙"]
                    )
                )
                if not options["apply"]:
                    transaction.set_rollback(True)
        except (
            OSError,
            ValueError,
            sqlite3.Error,
            ParseError,
            BadZipFile,
            Dialect.DoesNotExist,
        ) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
