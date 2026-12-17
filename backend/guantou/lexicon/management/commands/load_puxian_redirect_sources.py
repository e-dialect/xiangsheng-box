"""Generate, verify, apply, or withdraw a redirect proof manifest."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from lexicon.redirect_sources import generate, load


class Command(BaseCommand):
    help = "复验同本辞书唯一的纯转指，并补入既有概念。默认只预览。"

    def add_arguments(self, parser):
        parser.add_argument("manifest", type=Path)
        parser.add_argument(
            "--from-edges", type=Path, help="从本地书证关系导出生成清单"
        )
        parser.add_argument("--edition", default="2026-12-15")
        parser.add_argument("--batch", default="puxian-redirect-exact-20261215")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--revoke", action="store_true")

    def handle(self, *args, **options):
        path = options["manifest"]
        try:
            if edge_path := options["from_edges"]:
                if options["apply"] or options["revoke"]:
                    raise ValueError("生成清单时不可写入或撤回数据库")
                edges = json.loads(edge_path.read_text(encoding="utf-8"))
                manifest, status = generate(
                    edges, edition=options["edition"], batch=options["batch"]
                )
                if path.resolve() == edge_path.resolve():
                    raise ValueError("关系导出和输出清单须为不同文件")
                if not manifest["entries"]:
                    raise ValueError(f"没有通过复验的转指，原清单未写入 · {status}")
                path.write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            else:
                manifest = json.loads(path.read_text(encoding="utf-8"))
                status = load(
                    manifest, apply=options["apply"], withdraw=options["revoke"]
                )
        except (IntegrityError, LookupError, OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True)
        )
