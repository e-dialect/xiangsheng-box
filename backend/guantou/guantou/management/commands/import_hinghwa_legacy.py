import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from django.conf import settings
from heritage.importer import SnapshotImporter
from guantou.legacy_import import (
    export_demo_fixture,
    import_demo_fixture,
    open_legacy_database,
)


class Command(BaseCommand):
    help = "只读分析/导入兴化语记旧库 SQLite，或导入/导出脱敏逻辑键 demo fixture"

    def add_arguments(self, parser):
        parser.add_argument(
            "--legacy-app-id", default="", help="仅核对为同一小程序后绑定微信"
        )
        parser.add_argument(
            "--hold-audio",
            action="append",
            type=int,
            default=[],
            help="隔离有争议的旧录音编号，可重复指定",
        )
        parser.add_argument(
            "--confirmed-freeze",
            action="store_true",
            help="仅在旧站停止写入后对生产库使用",
        )
        source_group = parser.add_mutually_exclusive_group(required=True)
        source_group.add_argument("--source", help="旧 SQLite 文件路径（始终只读）")
        source_group.add_argument("--fixture", help="脱敏逻辑键 JSON fixture 路径")
        mode_group = parser.add_mutually_exclusive_group(required=True)
        mode_group.add_argument(
            "--dry-run", action="store_true", help="只校验，不写数据库"
        )
        mode_group.add_argument("--apply", action="store_true", help="执行写入")
        scope_group = parser.add_mutually_exclusive_group()
        scope_group.add_argument("--all", action="store_true", help="处理全部来源记录")
        scope_group.add_argument(
            "--limit", type=int, help="各类最多处理 N 条，用于测试"
        )
        parser.add_argument("--report", help="将无秘密汇总报告写为 JSON")
        parser.add_argument(
            "--export-demo",
            help="源库 apply 后导出五地方言的脱敏逻辑键 fixture",
        )

    def handle(self, *args, **options):
        if options["limit"] is not None and options["limit"] <= 0:
            raise CommandError("--limit 必须大于 0")
        if options["source"] and not (options["all"] or options["limit"]):
            raise CommandError("旧库导入必须明确指定 --all 或 --limit")
        if options["fixture"] and (options["all"] or options["limit"]):
            raise CommandError("fixture 导入不接受 --all/--limit")
        if options["export_demo"] and not (
            options["source"] and options["apply"] and options["all"]
        ):
            raise CommandError("--export-demo 只可配合 --source --apply --all")

        outputs = [
            Path(options[k]).expanduser().resolve()
            for k in ("report", "export_demo")
            if options[k]
        ]
        if len(set(outputs)) != len(outputs) or any(path.exists() for path in outputs):
            raise CommandError("报告和演示文件须使用互不相同的新路径，不能覆盖已有文件")
        if (
            settings.ENVIRONMENT == "production"
            and options["fixture"] is not None
            and options["apply"]
        ):
            raise CommandError("生产库禁止写入演示 fixture，只允许 --dry-run 校验")
        if options["source"] and settings.ENVIRONMENT == "production":
            if not (
                options["apply"] and options["all"] and options["confirmed_freeze"]
            ):
                raise CommandError(
                    "生产库只允许停写后的全量正式切换，请在独立副本上演练"
                )
        try:
            if options["source"]:
                with open_legacy_database(options["source"]) as connection:
                    report = SnapshotImporter(
                        connection,
                        apply=options["apply"],
                        limit=options["limit"],
                        legacy_app_id=options["legacy_app_id"],
                        hold_audio=options["hold_audio"],
                    ).run()
            else:
                fixture_path = Path(options["fixture"]).expanduser().resolve()
                payload = json.loads(fixture_path.read_text(encoding="utf-8"))
                report = import_demo_fixture(payload, apply=options["apply"])
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise CommandError(str(exc)) from exc

        if options["export_demo"]:
            demo_path = Path(options["export_demo"]).expanduser().resolve()
            demo_path.parent.mkdir(parents=True, exist_ok=True)
            with demo_path.open("x", encoding="utf-8") as stream:
                stream.write(
                    json.dumps(export_demo_fixture(), ensure_ascii=False, indent=2)
                    + "\n"
                )
            report["demo_fixture"] = str(demo_path)

        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        if options["report"]:
            report_path = Path(options["report"]).expanduser().resolve()
            report_path.parent.mkdir(parents=True, exist_ok=True)
            with report_path.open("x", encoding="utf-8") as stream:
                stream.write(serialized + "\n")
        self.stdout.write(serialized)
