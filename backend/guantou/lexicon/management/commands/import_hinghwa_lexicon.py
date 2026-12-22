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
from lexicon.example_index import SUPPORTED, rebuild_source_examples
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
    def point(parent, code):
        try:
            return Dialect.objects.get(code=code, parent=parent)
        except Dialect.DoesNotExist as exc:
            raise CommandError(
                f"缺少辞书所需的方言点「{code}」，请先核对外部口音目录并运行 load_hinghwa_accents"
            ) from exc

    root = point(None, "闽")
    puxian = point(root, "莆仙")
    putian = point(puxian, "莆田")
    xianyou = point(puxian, "仙游")
    city = point(putian, "城里")
    mountain = point(puxian, "山里")
    youyang = point(mountain, "游洋")
    xinxian = point(mountain, "新县")
    return {
        "莆仙": puxian,
        "莆": putian,
        "仙": xianyou,
        "城里": city,
        "城关": point(xianyou, "城关"),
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
                    if source == LITERARY:
                        from lexicon.reading_examples import rebuild_examples

                        report["reading_examples"] = rebuild_examples(
                            edition_id=edition.pk
                        )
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
                selected_editions = DictionaryEdition.objects.filter(
                    edition=edition_label, scope=regions["莆仙"]
                )
                report["new_source_sense_ids"] = prepare_anchors(selected_editions)
                example_editions = list(
                    selected_editions.filter(source__in=SUPPORTED).values_list(
                        "pk", flat=True
                    )
                )
                if example_editions:
                    report["source_examples"] = rebuild_source_examples(
                        example_editions, apply=options["apply"]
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
