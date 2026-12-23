"""Build a local orthography review report from source observations."""

from collections import Counter
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from ...orthography_mining import mine_candidates, parse_observation


class Command(BaseCommand):
    help = "只读挖掘同方言点、同调的异写候选并写入本地 JSON 审查报告。"
    requires_system_checks = []

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--input", type=Path, help="UTF-8 语料观察 JSONL")
        source.add_argument(
            "--sqlite", type=Path, help="本地 SQLite 快照，以只读模式打开"
        )
        source.add_argument(
            "--database", help="Django 别名，须配置本地 SQLite mode=ro URI"
        )
        parser.add_argument(
            "--dialect-id",
            action="append",
            type=int,
            default=[],
            help="仅采样指定方言点，可重复",
        )
        parser.add_argument(
            "--output", required=True, type=Path, help="报告的新文件路径"
        )
        parser.add_argument(
            "--max-bucket-size",
            type=int,
            default=64,
            help="一个义项桶最多可比较的词条/写法数",
        )

    def handle(self, *args, **options):
        output = options["output"]
        max_bucket_size = options["max_bucket_size"]
        dialect_ids = options["dialect_id"]
        if not 2 <= max_bucket_size <= 128:
            raise CommandError("--max-bucket-size 须在 2 到 128 之间")
        if any(value <= 0 for value in dialect_ids):
            raise CommandError("--dialect-id 须为正整数")
        if os.path.lexists(output):
            raise CommandError(f"报告路径已存在：{output}")
        try:
            if path := options["input"]:
                report = mine_candidates(
                    self._jsonl_rows(path, dialect_ids), max_bucket_size
                )
                report["input_kind"] = "local_jsonl"
            else:
                report = self._database_report(options, max_bucket_size, dialect_ids)
            self._write_report(output, report)
        except (OSError, UnicodeError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"已写入 {len(report['clusters'])} 组候选：{output}")

    @staticmethod
    def _jsonl_rows(path, dialect_ids):
        with path.open(encoding="utf-8-sig") as corpus:
            for number, line in enumerate(corpus, 1):
                if not line.strip():
                    continue
                try:
                    row = parse_observation(json.loads(line))
                except ValueError as exc:
                    raise CommandError(f"JSONL 第 {number} 行：{exc}") from exc
                if not dialect_ids or row.dialect_id in dialect_ids:
                    yield row

    @staticmethod
    def _database_report(options, max_bucket_size, dialect_ids):
        from ...orthography_sources import database_observations, register_signals

        alias = options["database"]
        temporary = options["sqlite"] is not None
        if temporary:
            snapshot = options["sqlite"].resolve(strict=True)
            if not snapshot.is_file():
                raise CommandError("--sqlite 须指向 SQLite 快照文件")
            alias = "orthography_mining_snapshot"
            if alias in connections.databases:
                raise CommandError("SQLite 快照使用的数据库别名已存在")
            connections.databases[alias] = {
                **connections.databases["default"],
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": f"{snapshot.as_uri()}?mode=ro",
                "OPTIONS": {},
            }
        config = connections.databases.get(alias, {})
        uri = urlsplit(str(config.get("NAME", "")))
        if (
            config.get("ENGINE") != "django.db.backends.sqlite3"
            or uri.scheme != "file"
            or uri.netloc not in ("", "localhost")
            or parse_qs(uri.query).get("mode") != ["ro"]
        ):
            raise CommandError("--database 须指向本地 SQLite file: URI，且 mode=ro")
        try:
            counts = Counter()
            report = mine_candidates(
                database_observations(alias, dialect_ids, counts), max_bucket_size
            )
            report["input_kind"] = "sqlite_entry_ids"
            report["statistics"].update(counts)
            report["curation_signals"] = register_signals(alias, report)
            return report
        finally:
            if temporary:
                connections[alias].close()
                del connections[alias]
                del connections.databases[alias]

    @staticmethod
    def _write_report(output, report):
        # Publish only a complete report. Linking rather than replacing also
        # prevents a concurrent run from overwriting an existing file.
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent) as draft:
            json.dump(report, draft, ensure_ascii=False, indent=2)
            draft.write("\n")
            draft.flush()
            os.link(draft.name, output)
