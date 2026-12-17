"""Reconcile the old owner's history with the already verified preview identity.

This extension has a separate receipt per source row. The receipt survives
unliking an article, reading mail and editing a preference in the new app.
All writes are planned in memory and committed together by the command.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import hashlib
import json

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import CommandError
from django.utils.crypto import salted_hmac

from guantou.dialect_codes import resolve_dialect
from guantou.hinghwa_accents import saved_accent_code
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import Entry, LegacyImportRecord
from heritage.models import Article, ArticleComment, Correction, LegacyRow, PointEvent
from inbox.models import Notification
from siteconfig.stations import root_for
from user.models import UserInfo
from user.archive_settings import archive_source_ids
from user.preview_wechat import (
    all_imported_bindings,
    digest,
    enabled,
    is_locked_archive,
    password_activated,
)

SYSTEM = "hinghwa-preview-history"
PROFILE = "profiles"
HOLD = "hinghwa-owner-"
LIVE_TARGETS = {
    PROFILE: UserInfo,
    "points": PointEvent,
    "likes": Article.likes.through,
    "comment_likes": ArticleComment.likes.through,
    "comments": ArticleComment,
    "corrections": Correction,
    "messages": Notification,
}
HELD_KINDS = {"likes": "like", "comment_likes": "comment_like", "comments": "comment"}


def stamp(value):
    # Old Django wrote naïve UTC to SQLite with USE_TZ enabled.
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def signature(context, data):
    return salted_hmac(
        f"{SYSTEM}.{context}.v1",
        json.dumps(data, sort_keys=True, separators=(",", ":"), default=str),
        algorithm="sha256",
    ).hexdigest()


def archive(table, model, **filters):
    return LegacyImportRecord.objects.filter(
        source_system=SOURCE_SYSTEM,
        source_table=table,
        target_model=model._meta.label,
        **filters,
    )


def original_owners(data):
    book_source, anonymous_source = archive_source_ids()
    aliases = list(all_imported_bindings().select_for_update())
    source = {r["id"] for r in data[PROFILE]}
    if len(aliases) != len(source) or {a.source_id for a in aliases} != {
        str(k) for k in source
    }:
        raise CommandError("请先核对全部原账号的同源身份映射")
    book = archive(
        "auth_user",
        User,
        source_id=str(book_source),
        metadata__book_source=True,
        metadata__locked=True,
    ).first()
    anonymous = archive(
        "auth_user",
        User,
        source_id=str(anonymous_source),
        metadata__book_source=False,
        metadata__locked=True,
    ).first()
    if not book or not anonymous:
        raise CommandError("公开资料的机构或匿名占位映射缺失")
    frozen = [book.target_id, anonymous.target_id]
    ids = {a.target_id for a in aliases}
    if len(ids) != len(source) or ids.intersection(frozen) or len(set(frozen)) != 2:
        raise CommandError("个人、机构或匿名映射重叠")
    if (
        User.objects.filter(
            pk__in=frozen, is_active=False, is_staff=False, is_superuser=False
        ).count()
        != 2
    ):
        raise CommandError("占位账号状态已变化")
    if (
        User.groups.through.objects.filter(user_id__in=ids).exists()
        or User.user_permissions.through.objects.filter(user_id__in=ids).exists()
    ):
        raise CommandError("个人档案含本地管理授权，请另行核实")
    profiles = (
        UserInfo.objects.select_for_update()
        .select_related("user")
        .prefetch_related("user__groups", "user__user_permissions")
        .in_bulk(ids)
    )
    owners = {book_source: book.target_id}
    if len(profiles) != len(source):
        raise CommandError("原账号档案缺失")
    for link in aliases:
        info = profiles[link.target_id]
        account = info.user
        same_app = link.metadata.get("app_id") == settings.APP_ID
        wechat = (
            link.action in ("created", "activated", "linked")
            and link.metadata.get("binding") == "wechat"
            and link.metadata.get("locked") is False
            and bool(link.fingerprint)
            and (
                not info.wechat
                or link.fingerprint == digest(settings.APP_ID, info.wechat)
            )
        )
        if (
            not same_app
            or link.metadata.get("disabled")
            or account.is_staff
            or account.is_superuser
            or not (
                is_locked_archive(link, info)
                or (account.is_active and (wechat or password_activated(link)))
            )
        ):
            raise CommandError("原账号绑定、启用状态或权限与投影不符")
        owners[int(link.source_id)] = account.pk
    return owners, profiles, anonymous.target_id


class HistoryPlan:
    def __init__(self, data):
        if not enabled() or data["app"] != settings.APP_ID:
            raise CommandError("历史恢复只适用于同一应用的兴化语记测试站")
        self.root = root_for("pxm")
        if not self.root:
            raise CommandError("缺少莆仙话站点")
        self.owners, self.people, self.anonymous = original_owners(data)
        self.counts = Counter()
        self.creates = defaultdict(list)
        self.receipts = []
        self.people_updates = {}
        self.joined = []
        self.authors = []
        self.existing = {}
        self.to_verify = defaultdict(list)
        for receipt in LegacyImportRecord.objects.select_for_update().filter(
            source_system=SYSTEM
        ):
            key = receipt.source_table, receipt.source_id
            if key in self.existing:
                raise CommandError("同一份历史有多条恢复记录，请先核实")
            self.existing[key] = receipt
        self.state = []
        self.profiles(data[PROFILE])
        self.points(data["points"])
        self.articles(data)
        self.corrections(data["corrections"])
        self.messages(data["messages"])
        for row in data["private"]:
            if self.pending(row["kind"], row):
                self.hold(row["kind"], row)
        if self.existing:
            raise CommandError("来源有缺行或撤回，请先核对差异")
        self.verify_targets()
        self.sha256 = signature("plan", [data, self.owners, self.state])

    def pending(self, key, row):
        owner = self.owners[row.get("owner", row["id"])]
        # Profile edits and the act of opening a message are local decisions.
        fields = (
            {k: v for k, v in row.items() if k != "unread"}
            if key != PROFILE
            else {k: v for k, v in row.items() if k not in ("now", "total")}
        )
        fingerprint = signature("row", [key, owner, fields])
        previous = self.existing.pop((key, str(row["id"])), None)
        if previous:
            model = (
                LIVE_TARGETS.get(key, LegacyRow) if row.get("visible", 1) else LegacyRow
            )
            if (
                previous.fingerprint != fingerprint
                or previous.metadata.get("owner") != owner
                or previous.target_model != model._meta.label
            ):
                raise CommandError("来源行的归属或内容发生变化，请核对后处理")
            self.to_verify[model].append((previous, row, owner))
            self.state.append([key, previous.pk, previous.target_id])
            self.counts[key + "_existing"] += 1
            return False
        self.current = LegacyImportRecord(
            source_system=SYSTEM,
            source_table=key,
            source_id=str(row["id"]),
            fingerprint=fingerprint,
            metadata={"owner": owner},
        )
        return True

    def verify_targets(self):
        """Recheck ownership, not mutable preferences, read state or revoked likes."""
        for model, rows in self.to_verify.items():
            targets = (
                self.people
                if model is UserInfo
                else model.objects.select_for_update().in_bulk(
                    [r.target_id for r, _, _ in rows]
                )
            )
            for receipt, row, owner in rows:
                key = receipt.source_table
                target = targets.get(receipt.target_id)
                if model in (Article.likes.through, ArticleComment.likes.through):
                    # Removing a like removes the join row. Never recreate it.
                    ok = target is None or target.user_id == owner
                elif not target:
                    ok = False
                elif model is UserInfo:
                    ok = target.pk == owner
                elif model is PointEvent:
                    ok = (
                        target.user_id == owner
                        and target.source_key == f"{SYSTEM}/{receipt.source_id}"
                        and target.points == row["amount"]
                    )
                elif model is LegacyRow:
                    ok = (
                        target.table == HOLD + HELD_KINDS.get(key, key)
                        and target.source_id == receipt.source_id
                        and target.fingerprint == receipt.fingerprint
                        and target.payload.get("owner_id") == owner
                    )
                elif model is Notification:
                    ok = (
                        not target.public
                        and target.recipient_id == owner
                        and target.actor_id == self.owners[row["sender"]]
                        and target.metadata.get("legacy_id") == row["id"]
                    )
                else:
                    ok = target.author_id == owner
                if not ok:
                    raise CommandError("历史记录的目标缺失、金额或归属不符，请先核实")

    def record(self, obj):
        self.receipts.append((self.current, obj))
        if obj.pk is None:
            self.creates[type(obj)].append(obj)
        self.state.append([self.current.source_table, self.current.source_id, obj.pk])
        self.counts[self.current.source_table + "_import"] += 1

    def profiles(self, rows):
        dialects = {}
        for row in rows:
            if not self.pending(PROFILE, row):
                continue
            info = self.people[self.owners[row["id"]]]
            user = info.user
            self.state.append(
                [
                    info.pk,
                    info.primary_dialect_id,
                    info.legacy_location,
                    info.birthday,
                    info.avatar,
                    info.points_now,
                    info.points_sum,
                    user.date_joined,
                ]
            )
            if not info.birthday and row["birthday"]:
                info.birthday = date.fromisoformat(row["birthday"])
                self.counts["birthdays"] += 1
            if row["archive_avatar"] and not info.avatar and not user.last_login:
                info.avatar = row["archive_avatar"]
                self.counts["archive_avatars"] += 1
            if row["county"] or row["town"]:
                if not info.legacy_location:
                    info.legacy_location = {k: row[k] for k in ("county", "town")}
                code = saved_accent_code(row["county"], row["town"])
                if info.primary_dialect_id:
                    self.counts["preferences_preserved"] += 1
                elif code:
                    if code not in dialects:
                        dialects[code] = resolve_dialect(code)
                    if not dialects[code]:
                        raise CommandError("旧发音偏好对应的口音目录未安装")
                    info.primary_dialect = dialects[code]
                    self.state.append([info.pk, info.primary_dialect_id])
                    self.counts["preferences_mapped"] += 1
                else:
                    self.counts["preferences_outside"] += 1
            if user.username.startswith(("preview_wx_", "preview_archive_")):
                user.date_joined = stamp(row["joined"])
                self.joined.append(user)
            self.people_updates[info.pk] = info
            self.current.metadata.update(mail=row["mail"], phone=row["phone"])
            self.record(info)

    def points(self, rows):
        if rows and archive("rewards_transaction", PointEvent).exists():
            raise CommandError("测试库已有完整旧库积分，拒绝重复入账")
        pending_keys = []
        for row in rows:
            if not self.pending("points", row):
                continue
            info = self.people[self.owners[row["owner"]]]
            self.state.append([info.pk, info.points_now, info.points_sum])
            info.points_now += row["amount"]
            info.points_sum += max(0, row["amount"])
            pending_keys.append(f"{SYSTEM}/{row['id']}")
            self.people_updates[info.pk] = info
            self.counts["balance_delta"] += row["amount"]
            self.record(
                PointEvent(
                    source_key=pending_keys[-1],
                    user_id=info.pk,
                    points=row["amount"],
                    created=stamp(row["date"]),
                    reason=row["reason"],
                )
            )
        if (
            pending_keys
            and PointEvent.objects.filter(source_key__in=pending_keys).exists()
        ):
            raise CommandError("积分流水已存在但恢复记录缺失，拒绝重复入账")

    def hold(self, kind, row):
        self.record(
            LegacyRow(
                table=HOLD + kind,
                source_id=str(row["id"]),
                fingerprint=self.current.fingerprint,
                payload={
                    "owner_id": self.owners[row["owner"]],
                    "title": row.get("title", ""),
                    "detail": row.get("text", ""),
                    "date": stamp(row["date"]).isoformat() if row.get("date") else None,
                    "views": row.get("views", 0),
                },
            )
        )

    def articles(self, data):
        items = {
            int(k): v
            for k, v in archive("article_article", Article).values_list(
                "source_id", "target_id"
            )
        }
        public = (
            Article.objects.select_for_update()
            .filter(dialect=self.root, visible=True)
            .in_bulk(items.values())
        )
        comments = {
            int(k): v
            for k, v in archive("article_comment", ArticleComment).values_list(
                "source_id", "target_id"
            )
        }
        active = (
            ArticleComment.objects.select_for_update()
            .filter(visible=True, article_id__in=public)
            .in_bulk(comments.values())
        )
        for row in data["comments"]:
            if not self.pending("comments", row):
                continue
            if not row["visible"]:
                self.hold("comment", row)
                continue
            comment = active.get(comments.get(row["id"]))
            if not comment or comment.article_id != items.get(row["article"]):
                raise CommandError("公开评论所属文章已变化")
            if hashlib.sha256(comment.body.encode()).hexdigest() != row["checksum"]:
                raise CommandError("评论正文已发生变化，请先核实原署名")
            owner = self.owners[row["owner"]]
            self.state.append([comment.pk, comment.author_id, comment.article_id])
            if comment.author_id == self.anonymous:
                comment.author_id = owner
                self.authors.append(comment)
            elif comment.author_id != owner:
                raise CommandError("评论署名与原作者不符")
            self.record(comment)
        for key, field, mapping, targets in (
            ("likes", "article", items, public),
            ("comment_likes", "comment", comments, active),
        ):
            for row in data[key]:
                if not self.pending(key, row):
                    continue
                if not row["visible"]:
                    self.hold("like" if key == "likes" else "comment_like", row)
                    continue
                item = targets.get(mapping.get(row[field]))
                if not item:
                    raise CommandError("点赞对应的原文不可用")
                through = item.likes.through
                attrs = {
                    item._meta.model_name + "_id": item.pk,
                    "user_id": self.owners[row["owner"]],
                }
                self.state.append(attrs)
                self.record(through.objects.filter(**attrs).first() or through(**attrs))

    def corrections(self, rows):
        mapping = dict(
            archive(
                "word_word",
                Entry,
                source_id__in=[str(r["word"]) for r in rows if r["word"]],
            ).values_list("source_id", "target_id")
        )
        public = set(
            Entry.objects.filter(
                pk__in=mapping.values(),
                visibility=True,
                usage_dialect_id__in=self.root.descendant_ids(),
            ).values_list("pk", flat=True)
        )
        for row in rows:
            if not self.pending("corrections", row):
                continue
            entry = mapping.get(str(row["word"]))
            entry = entry if entry in public else None
            self.state.append([row["id"], entry])
            self.record(
                Correction(
                    author_id=self.owners[row["owner"]],
                    entry_id=entry,
                    dialect=self.root,
                    status="history",
                    writing=row["writing"],
                    body=row["body"],
                    reason=row["reason"],
                )
            )

    def messages(self, rows):
        for row in rows:
            if self.pending("messages", row):
                self.record(
                    Notification(
                        recipient_id=self.owners[row["owner"]],
                        actor_id=self.owners[row["sender"]],
                        unread=bool(row["unread"]),
                        timestamp=stamp(row["date"]),
                        verb=Notification.Verb.SYSTEM,
                        description=row["text"],
                        public=False,
                        metadata={"title": row["title"], "legacy_id": row["id"]},
                    )
                )

    def apply(self):
        User.objects.bulk_update(self.joined, ["date_joined"], batch_size=150)
        UserInfo.objects.bulk_update(
            self.people_updates.values(),
            [
                "birthday",
                "avatar",
                "primary_dialect",
                "legacy_location",
                "points_now",
                "points_sum",
            ],
            batch_size=80,
        )
        ArticleComment.objects.bulk_update(self.authors, ["author"])
        for model, rows in self.creates.items():
            model.objects.bulk_create(rows, batch_size=80)
        for receipt, obj in self.receipts:
            if not obj.pk:
                raise CommandError("目标记录缺少编号，整批回滚")
            receipt.target_model = obj._meta.label
            receipt.target_id = obj.pk
        LegacyImportRecord.objects.bulk_create(
            [r for r, _ in self.receipts], batch_size=80
        )
