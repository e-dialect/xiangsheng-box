#!/usr/bin/env python3
"""Project selected legacy accounts from a frozen SQLite backup."""

import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile

from hinghwa_snapshot import approved_audio

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "guantou"))

from user.archive_settings import archive_source_ids
from user.preview_identity_projection import (
    APP_ID,
    FORMAT,
    OPENID,
    avatar,
    nickname,
    parse,
)  # noqa: E402

CLAIMS = {
    "word_word": "SELECT id, contributor_id FROM word_word WHERE visibility = 1",
    "word_pronunciation": """SELECT recording.id, recording.contributor_id
        FROM word_pronunciation recording JOIN word_word word ON word.id = recording.word_id
        WHERE recording.visibility = 1 AND word.visibility = 1 AND approved_audio(recording.source) = 1""",
    "article_article": "SELECT id, author_id FROM article_article WHERE visibility = 1",
}


def projection(
    source, app_id, selected, include_public_profiles=False, *, all_active=False
):
    if not APP_ID.fullmatch(app_id):
        raise ValueError("旧站 AppID 形式无效")
    source = source.absolute()
    metadata = source.lstat()
    if not stat.S_ISREG(metadata.st_mode) or any(
        Path(str(source) + suffix).exists() for suffix in ("-wal", "-journal")
    ):
        raise ValueError("请选择无日志文件的旧站 SQLite 冻结备份")
    with source.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    with closing(
        sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("旧站数据库备份完整性检查失败")
        db.execute("BEGIN")
        result = project_readonly_transaction(
            db,
            app_id,
            selected,
            include_public_profiles,
            all_active=all_active,
            checksum=checksum,
        )
    after = source.lstat()
    if (metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns) != (
        after.st_dev,
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
    ):
        raise ValueError("读取时旧站备份已变化")
    return result


def project_readonly_transaction(
    db,
    app_id,
    selected,
    include_public_profiles=False,
    *,
    all_active=False,
    checksum=None
):
    """Read only public attribution and same-app aliases from one consistent view.

    A site without a frozen backup can run this in its own read-only transaction.
    In that case snapshot_sha256 covers just the projected source fields.
    """
    if not APP_ID.fullmatch(app_id):
        raise ValueError("旧站 AppID 形式无效")
    if not db.in_transaction or db.execute("PRAGMA query_only").fetchone() != (1,):
        raise ValueError("请先开启只读一致性事务")
    institution_id, _ = archive_source_ids()
    if not os.getenv("BOX_AUDIO_HOST"):
        raise ValueError("Provide the institutional exclusion ID and authorized audio hostname")
    db.create_function("source_institution_id", 0, lambda: institution_id)
    db.create_function("approved_audio", 1, approved_audio)
    counts = dict(
        db.execute(
            "SELECT wechat, COUNT(*) FROM user_userinfo WHERE length(wechat) = 28 GROUP BY wechat"
        )
    )
    fields = ", info.nickname, info.avatar" if include_public_profiles else ""
    rows = db.execute(
        "SELECT account.id, account.is_staff, account.is_superuser, info.wechat"
        + fields
        + " FROM auth_user account "
        "LEFT JOIN user_userinfo info ON info.user_id = account.id "
        "WHERE account.is_active = 1 AND account.id <> source_institution_id() ORDER BY account.id"
    )
    accounts = []
    statuses = Counter(
        {
            "wechat_bound": 0,
            "wechat_unbound": 0,
            "excluded_unbound": 0,
            "excluded_invalid_wechat": 0,
            "excluded_conflicting_wechat": 0,
            "legacy_privileges_not_copied": 0,
        }
    )
    for source_id, staff, superuser, openid, *profile in rows:
        if selected is not None and source_id not in selected:
            continue
        row = {"source_id": source_id}
        if openid in (None, ""):
            if not all_active and selected is None:
                statuses["excluded_unbound"] += 1
                continue
            row["binding"] = "unbound"
            statuses["wechat_unbound"] += 1
        elif not isinstance(openid, str) or not OPENID.fullmatch(openid):
            statuses["excluded_invalid_wechat"] += 1
            continue
        elif counts[openid] != 1:
            statuses["excluded_conflicting_wechat"] += 1
            continue
        else:
            row["openid"] = openid
            statuses["wechat_bound"] += 1
        if staff or superuser:
            statuses["legacy_privileges_not_copied"] += 1
        if profile:
            public_nick, public_avatar = nickname(profile[0]), avatar(profile[1])
            if public_nick:
                row.update(nickname=public_nick, nickname_visibility="public")
            if public_avatar:
                row["avatar"] = public_avatar
        accounts.append(row)
    eligible = {row["source_id"] for row in accounts}
    if (selected is not None and eligible != selected) or not eligible:
        raise ValueError("指定账号不存在、已停用、不可导入，或其微信标识有冲突或不规范")
    contributions = [
        {"table": table, "source_id": source_id, "creator_source_id": creator}
        for table, sql in sorted(CLAIMS.items())
        for source_id, creator in db.execute(sql + " ORDER BY 1")
        if creator in eligible
    ]
    obj = {
        "format": FORMAT,
        "source_app_id": app_id,
        "snapshot_sha256": checksum,
        "accounts": accounts,
        "contributions": contributions,
    }
    if checksum is None:
        obj["snapshot_sha256"] = hashlib.sha256(
            json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    parse(raw)
    return raw, {
        "accounts": len(eligible),
        "contributions": dict(Counter(row["table"] for row in contributions)),
        **statuses,
    }


def write_private(path, raw):
    path = path.absolute()
    fd, staging = tempfile.mkstemp(prefix=".identity-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        # Atomically add an exclusive name without replacing or following an existing path.
        os.link(staging, path, follow_symlinks=False)
    finally:
        os.unlink(staging)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, required=True, help="只读旧站 SQLite 冻结备份"
    )
    parser.add_argument(
        "--source-app-id", required=True, help="已核实的旧站小程序 AppID"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--source-id", type=int, action="append", help="获准迁移的旧站编号，可重复"
    )
    group.add_argument(
        "--all-active-wechat",
        action="store_true",
        help="已获准迁移的所有有效旧站微信绑定（排除机构账号）",
    )
    group.add_argument(
        "--all-active",
        action="store_true",
        help="所有有效用户按普通账号导入，未绑定微信的账号以停用档案保留",
    )
    parser.add_argument(
        "--include-public-profiles",
        action="store_true",
        help="附带可公开的旧站昵称和站内头像",
    )
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument(
        "--dry-run", action="store_true", help="仅输出汇总，此为默认行为"
    )
    destination.add_argument("--output", help="受控管道 - 或新建的 0600 文件")
    args = parser.parse_args(argv)
    if args.output == "-" and sys.stdout.isatty():
        parser.error("身份投影不可输出到终端，请使用受控管道或 0600 文件")
    try:
        raw, counts = projection(
            args.source,
            args.source_app_id,
            set(args.source_id) if args.source_id else None,
            args.include_public_profiles,
            all_active=args.all_active,
        )
        if args.output == "-":
            sys.stdout.buffer.write(raw)
        elif args.output is not None:
            write_private(Path(args.output), raw)
    except (OSError, sqlite3.Error):
        parser.exit(1, "无法安全读取备份或写入投影\n")
    except ValueError as error:
        parser.exit(1, str(error) + "\n")
    print(
        json.dumps(counts, sort_keys=True),
        file=sys.stderr if args.output else sys.stdout,
    )


if __name__ == "__main__":
    main()
