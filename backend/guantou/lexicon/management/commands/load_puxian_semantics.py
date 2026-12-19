import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from lexicon.semantic_release import load_release
from siteconfig.stations import root_for


def unique_keys(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"清单包含重复字段：{key}")
        values[key] = value
    return values


class Command(BaseCommand):
    help = "预演或加载莆仙官方栏目与语义近邻清单。可按原清单撤回批次。"

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument(
            "--apply", action="store_true", help="提交变更；默认完整预演后回滚"
        )
        parser.add_argument(
            "--withdraw", action="store_true", help="按原始清单撤回批次"
        )

    def handle(self, *args, **options):
        try:
            path = options["file"]
            if path.stat().st_size > 48 * 1024 * 1024:
                raise ValueError("清单须小于 48 MiB")
            with path.open(encoding="utf-8") as stream:
                manifest = json.load(stream, object_pairs_hook=unique_keys)
            root = root_for("pxm")
            if root is None:
                raise ValueError("莆仙站地区未设置")
            result = load_release(
                manifest,
                root,
                withdraw=options["withdraw"],
                apply=options["apply"],
            )
        except (LookupError, OSError, ValueError, IntegrityError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
