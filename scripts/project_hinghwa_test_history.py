#!/usr/bin/env python3
"""Inspect a frozen PXM snapshot. Emit owner history only into an explicit pipe."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "guantou"))

from user.preview_history_projection import FIELDS, parse, project  # noqa: E402


def approved_hashes(path):
    if not path:
        return ()
    values = json.loads(path.read_bytes())
    if not isinstance(values, list) or not all(
        isinstance(item, str) and re.fullmatch("[0-9a-f]{64}", item) for item in values
    ):
        raise ValueError
    return frozenset(values)


def frozen(source):
    metadata = source.lstat()
    if not stat.S_ISREG(metadata.st_mode) or any(
        Path(str(source) + suffix).exists() for suffix in ("-wal", "-journal")
    ):
        raise ValueError
    return metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns


def from_backup(path, app_id, approved=()):
    path = path.absolute()
    identity = frozen(path)
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as connection:
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA trusted_schema=OFF")
        connection.execute("BEGIN")
        if connection.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError
        raw = project(connection, app_id, approved)
    if identity != frozen(path):
        raise ValueError
    return raw


def summary(data):
    return {
        **{key: len(data[key]) for key in FIELDS},
        "archive_avatars": sum(bool(row["archive_avatar"]) for row in data["profiles"]),
        "points_balance": sum(row["now"] for row in data["profiles"]),
        "points_total": sum(row["total"] for row in data["profiles"]),
        "unread": sum(row["unread"] for row in data["messages"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", required=True, type=Path, help="冻结的旧站 SQLite 快照"
    )
    parser.add_argument("--source-app-id", required=True)
    parser.add_argument(
        "--approved-avatars", type=Path, help="核实过的公开头像网址 SHA-256 列表"
    )
    parser.add_argument(
        "--pipe", action="store_true", help="只将个人历史写入管道，默认仅输出统计"
    )
    args = parser.parse_args()
    try:
        if args.pipe and not stat.S_ISFIFO(os.fstat(sys.stdout.fileno()).st_mode):
            parser.error("个人历史必须直接通过管道送入测试站，不可写入文件或终端")
        raw = from_backup(
            args.source, args.source_app_id, approved_hashes(args.approved_avatars)
        )
        stats = summary(parse(raw))
        if args.pipe:
            sys.stdout.buffer.write(raw)
        print(
            json.dumps(stats, sort_keys=True),
            file=sys.stderr if args.pipe else sys.stdout,
        )
    except (OSError, sqlite3.Error, ValueError):
        parser.exit(1, "无法安全读取旧站快照或生成个人历史，请核对只读备份和汇总。\n")


if __name__ == "__main__":
    main()
