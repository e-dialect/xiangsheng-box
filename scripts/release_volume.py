"""Offline rehearsal for a frozen SQLite + media volume, never a live switch."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from hinghwa_snapshot import digest, readonly

BACKEND = Path(__file__).resolve().parents[1] / "backend/guantou"
DB = "db.sqlite3"
MANIFEST = "snapshot.json"


def directory(value):
    path = Path(value)
    if not path.name or not path.is_absolute() or path.resolve() != path:
        raise argparse.ArgumentTypeError("请使用绝对路径，禁止根目录、链接和上级跳转")
    return path


def regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("需要无链接的独立普通文件")
    return path


def media_entries(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("缺少本地媒体目录或存在链接")
    yield folder
    for child in folder.iterdir():
        if child.is_dir():
            yield from media_entries(child)
        else:
            yield regular(child)


def inventory(root):
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(root / (DB + suffix)):
            raise ValueError("发现 SQLite 伴随文件，请先提供已冻结的独立副本")
    entries = {DB: digest(regular(root / DB))}
    for path in media_entries(root / "media"):
        entries[str(path.relative_to(root))] = None if path.is_dir() else digest(path)
    return entries


def check_database(root):
    with readonly(root / DB, frozen=True) as db:
        if db.execute("SELECT 1 FROM django_migrations LIMIT 1").fetchone() is None:
            raise ValueError("找不到已迁移的 Django 数据库")


def copy_volume(source, target, expected):
    # Traverse the filesystem ourselves. Never use manifest values as paths.
    target.mkdir(mode=0o700)
    shutil.copyfile(regular(source / DB), target / DB)
    for path in media_entries(source / "media"):
        dest = target / path.relative_to(source)
        if path.is_dir():
            dest.mkdir()
        else:
            shutil.copyfile(path, dest)
    check_database(target)
    if inventory(target) != expected or inventory(source) != expected:
        raise ValueError("文件清单或摘要不一致，禁止使用本次副本")


def backup(source, snapshot):
    started = datetime.now(timezone.utc).isoformat()
    entries = inventory(source)
    copy_volume(source, snapshot, entries)
    manifest = snapshot / MANIFEST
    content = {"format": 1, "started_utc": started, "entries": entries}
    with manifest.open("x", encoding="utf-8") as stream:
        json.dump(content, stream, sort_keys=True)
    checksum = digest(manifest)
    print(f"snapshot_sha256={checksum}", flush=True)
    return checksum


def restore(snapshot, target, checksum):
    manifest = regular(snapshot / MANIFEST)
    if digest(manifest) != checksum:
        raise ValueError("清单与独立保存的 SHA-256 不一致")
    content = json.loads(manifest.read_text(encoding="utf-8"))
    if content["format"] != 1 or inventory(snapshot) != content["entries"]:
        raise ValueError("快照版本或文件校验失败")
    copy_volume(snapshot, target, content["entries"])
    return content["entries"]


def upgrade_with_rollback(source, run):
    run.mkdir(mode=0o700)
    snapshot = run / "snapshot"
    candidate = run / "candidate"
    checksum = backup(source, snapshot)
    expected = restore(snapshot, candidate, checksum)
    # Do not inherit deployment settings, environment files or storage credentials.
    env = {
        "PATH": os.defpath,
        "ENV_FILE": os.devnull,
        "SQLITE_PATH": str(candidate / DB),
        "MEDIA_ROOT": str(candidate / "media"),
        "LOG_DIR": str(candidate / "logs"),
    }
    try:
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput"],
            cwd=BACKEND,
            env=env,
            check=True,
            stdin=subprocess.DEVNULL,
        )
        check_database(candidate)
        current = inventory(candidate)
        expected[DB] = current[DB]  # Only SQLite may change during this rehearsal.
        if current != expected:
            raise ValueError("迁移期间本地媒体发生变化")
    except (OSError, subprocess.CalledProcessError, ValueError, sqlite3.Error):
        print("迁移或检查失败，停用 candidate，尝试恢复", file=sys.stderr)
        restore(snapshot, run / "recovered", checksum)
        raise ValueError("恢复副本已校验，请在 recovered 核对原版本") from None
    print("迁移副本已校验，请在 candidate 核对业务数据")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("backup", "restore", "upgrade_with_rollback")
    )
    parser.add_argument("source", type=directory)
    parser.add_argument("target", type=directory)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if not args.source.is_dir() or args.target.is_relative_to(args.source):
        parser.error("需要独立的源目录和输出目录")
    if os.path.lexists(args.target) or not args.target.parent.is_dir():
        parser.error("输出目录须为已存在父目录下的全新路径")
    if args.action == "restore":
        if not args.sha256:
            parser.error("恢复时必须指定 --sha256")
        restore(args.source, args.target, args.sha256)
        print("恢复副本已校验")
    elif args.action == "backup":
        backup(args.source, args.target)
    else:
        upgrade_with_rollback(args.source, args.target)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except ValueError as exc:
        sys.exit(str(exc))
    except (OSError, sqlite3.Error, KeyError, TypeError):
        sys.exit("卷读写、清单或数据库检查失败，禁止使用未验证的副本")
