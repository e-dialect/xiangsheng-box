import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction

from guantou.orthography_merge import SCHEMA, Cluster, require, require_synthetic


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "清单中有重复的键")
    return obj


class Command(BaseCommand):
    help = "复核人工异写归并清单，默认只读。仅允许本地合成内存库演练。"
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.allow_abbrev = False
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--preview", nargs="+", type=int, metavar="ENTRY_ID")
        source.add_argument("--manifest", type=Path)
        parser.add_argument("--primary-id", type=int)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true", help="只校验（默认）")
        mode.add_argument(
            "--apply-synthetic", action="store_true", help="只在合成内存库执行"
        )

    def handle(self, *args, **opts):
        try:
            require(
                settings.ENVIRONMENT in ("test", "development")
                and connection.vendor == "sqlite",
                "仅支持本地开发或测试 SQLite",
            )
            apply = opts["apply_synthetic"]
            name = str(connection.settings_dict["NAME"])
            uri = urlsplit(name)
            readonly = (
                uri.scheme == "file"
                and not uri.netloc
                and uri.query == "mode=ro"
                and not uri.fragment
                and Path(unquote(uri.path)).is_file()
            )
            memory = name in (
                ":memory:",
                "file:memorydb_default?mode=memory&cache=shared",
            )
            require(
                memory or (readonly and not apply),
                "只读快照须使用 file:///…?mode=ro，实写限合成内存库",
            )
            require(not (apply and opts["dry_run"]), "只读核验与实际演练不能同时启用")
            if apply:
                require_synthetic()
            with transaction.atomic():
                if opts["preview"]:
                    require(not apply, "预览禁止写入")
                    cluster = Cluster(opts["preview"], opts["primary_id"])
                    result = {"schema": SCHEMA, "clusters": [cluster.preview()]}
                else:
                    require(opts["primary_id"] is None, "主条编号须写入清单")
                    result = self.process(Path(opts["manifest"]), apply)
        except (ValueError, OSError, DatabaseError) as error:
            raise CommandError(str(error)) from error
        return json.dumps(result, ensure_ascii=False, indent=2)

    def process(self, path, apply):
        data = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys
        )
        require(
            isinstance(data, dict)
            and set(data) == {"schema", "clusters"}
            and data["schema"] == SCHEMA
            and isinstance(data["clusters"], list)
            and data["clusters"],
            "需要独立的人工确认清单",
        )
        seen = set()
        results = []
        for item in data["clusters"]:
            require(isinstance(item, dict), "无效清单项")
            cluster = Cluster(item.get("entry_ids"), item.get("primary_id"))
            require(seen.isdisjoint(cluster.ids), "同一词条不能参与多个簇")
            seen.update(cluster.ids)
            results.append(
                {"primary_id": cluster.primary, "status": cluster.confirm(item, apply)}
            )
        return results
