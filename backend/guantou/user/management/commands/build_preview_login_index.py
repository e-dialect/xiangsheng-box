"""Build a private keyed index for imported identities, without changing the DB."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from user import preview_login_index
from user.archive_settings import archive_source_ids
from user.preview_login_index import MAX_BYTES, binding_key, name_key
from user.models import UserInfo
from user.preview_wechat import all_imported_bindings
from user.view.hinghwa_login import _unique


def build_index(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError()
    rows = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(rows, list):
        raise ValueError()
    names = {}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "username"}:
            raise ValueError()
        source, name = row["id"], row["username"]
        if (
            type(source) is not int
            or not 0 < source < 2**63
            or not isinstance(name, str)
            or not 0 < len(name) <= 150
            or name != name.strip()
            or "\0" in name
            or str(source) in names
            or name in seen
        ):
            raise ValueError()
        seen.add(name)
        names[str(source)] = name
    index = {}
    links = (
        all_imported_bindings()
        .filter(
            metadata__app_id=settings.APP_ID,
            action__in=("created_locked", "created", "activated", "password_verified"),
        )
        .exclude(source_id__in=[str(key) for key in archive_source_ids()])
    )
    links = links.filter(
        target_id__in=UserInfo.objects.filter(
            user__is_staff=False,
            user__is_superuser=False,
        ).values("pk")
    )
    for link in links.iterator():
        name = names.get(link.source_id)
        if name and link.metadata.get("disabled", False) is False:
            index.setdefault(name_key(name), []).append(
                binding_key(name, link.source_id, link.target_id)
            )
    if not index:
        raise ValueError()
    encoded = json.dumps(index, sort_keys=True, separators=(",", ":")).encode("ascii")
    if len(encoded) > MAX_BYTES:
        raise ValueError()
    return sum(map(len, index.values())), encoded


class Command(BaseCommand):
    help = "从标准输入读取仅含 id 和 username 的 JSON 数组，在测试站核对已迁移账号。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not preview_login_index.routing_enabled():
            raise CommandError("只允许已启用原账号验证的测试站生成索引")
        try:
            path = preview_login_index.index_path()
            count, data = build_index(sys.stdin.buffer.read(MAX_BYTES + 1))
        except (ValueError, RecursionError, OSError):
            raise CommandError("无法核对输入或测试站配置，未更新索引") from None
        if options["apply"]:
            try:
                with TemporaryDirectory(dir=path.parent) as folder:
                    temporary = Path(folder) / "index"
                    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, path)
            except OSError:
                raise CommandError("无法写入测试站索引") from None
        self.stdout.write(json.dumps({"indexed": count, "applied": options["apply"]}))
