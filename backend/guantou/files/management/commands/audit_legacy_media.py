import json
import os
import sqlite3
import sys
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from files.legacy_inventory import LegacyInventory


class Command(BaseCommand):
    help = "Read offline legacy media evidence and produce a redacted inventory."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--sqlite", type=Path)
        parser.add_argument("--media", action="append", type=Path, default=[])
        parser.add_argument("--material", action="append", type=Path, default=[])
        parser.add_argument(
            "--local-inventory",
            action="append",
            type=Path,
            default=[],
            help="Offline local media JSONL inventory. Use '-' for standard input.",
        )
        parser.add_argument("--cos-inventory", action="append", type=Path, default=[])
        parser.add_argument(
            "--cos-columns",
            help="Comma-separated columns for a headerless COS inventory",
        )
        parser.add_argument("--cos-host", action="append", default=[])
        parser.add_argument("--legacy-host", action="append", default=[])
        parser.add_argument("--access-log", action="append", type=Path, default=[])
        parser.add_argument(
            "--log-format", choices=["csv", "jsonl", "common"], default="jsonl"
        )
        parser.add_argument("--observed-since", type=date.fromisoformat)
        parser.add_argument("--observed-through", type=date.fromisoformat)
        parser.add_argument("--burst-requests", type=int, default=1000)
        parser.add_argument("--burst-bytes", type=int, default=1024**3)
        parser.add_argument(
            "--report-key",
            type=Path,
            help="Private 32+ byte key for stable pseudonyms across runs",
        )
        parser.add_argument("--output", type=Path, required=True)

    def handle(self, *args, **options):
        if not any(
            options[key]
            for key in (
                "sqlite",
                "media",
                "material",
                "local_inventory",
                "cos_inventory",
                "access_log",
            )
        ):
            raise CommandError("至少提供一项离线来源")
        start, end = options["observed_since"], options["observed_through"]
        if (start is None) != (end is None) or (start and end < start):
            raise CommandError("访问日志的起止日期应成对提供且按时间排序")
        if min(options["burst_requests"], options["burst_bytes"]) < 1:
            raise CommandError("异常流量阈值必须为正整数")
        if options["output"].exists():
            raise CommandError("输出文件已经存在，请选择新文件")
        stdin_path = Path("-")
        if options["local_inventory"].count(stdin_path) > 1:
            raise CommandError("标准输入只能作为一项本机目录清单")
        try:
            key = options["report_key"].read_bytes() if options["report_key"] else None
            if key is not None and len(key) < 32:
                raise CommandError("报告密钥至少需要 32 字节")
            inventory = LegacyInventory(
                cos_hosts=[host.lower() for host in options["cos_host"]],
                legacy_hosts=[host.lower() for host in options["legacy_host"]],
                report_key=key,
            )
            if options["sqlite"]:
                inventory.add_database(options["sqlite"])
            for kind in ("media", "material"):
                for root in options[kind]:
                    inventory.add_local(root, kind)
            for path in options["local_inventory"]:
                try:
                    if path == stdin_path:
                        inventory.add_local_inventory(sys.stdin.buffer)
                    else:
                        with path.open("rb") as stream:
                            inventory.add_local_inventory(stream)
                except ValueError:
                    raise CommandError("本机目录清单无效、超限或未完整传输") from None
            columns = (
                options["cos_columns"].split(",") if options["cos_columns"] else None
            )
            for path in options["cos_inventory"]:
                inventory.add_cos(path, columns)
            for path in options["access_log"]:
                inventory.add_access_log(path, options["log_format"])
            report = inventory.report(
                observed_since=start,
                observed_through=end,
                burst_requests=options["burst_requests"],
                burst_bytes=options["burst_bytes"],
            )
            descriptor = os.open(
                options["output"], os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except (OSError, sqlite3.Error, UnicodeError) as exc:
            raise CommandError("无法读取离线来源或写入报告，请检查格式和权限") from exc
        except ValueError as exc:
            raise CommandError(
                "离线来源格式无效，请检查 SQLite 快照、目录和清单列"
            ) from exc
        self.stdout.write(f"已生成媒体盘点报告，共 {len(report['objects'])} 项")
