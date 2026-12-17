"""Apply only approved, app-scoped legacy account aliases to the preview DB."""

from collections import Counter
import json
import os
import secrets
import stat
import sys

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils.crypto import salted_hmac

from guantou.dialect_codes import resolve_dialect
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import (
    Entry,
    EvidenceLink,
    EvidenceRecord,
    LegacyImportRecord,
    Recording,
)
from heritage.models import Article
from user.archive_settings import archive_source_ids
from user.models import UserInfo
from user.preview_identity_projection import MAX_BYTES, SHA, parse
from user.preview_wechat import (
    SYSTEM,
    all_imported_bindings,
    digest,
    enabled,
    is_locked_archive,
    password_activated,
)

MODELS = {
    "word_word": (Entry, "created_by"),
    "word_pronunciation": (Recording, "recorder"),
    "article_article": (Article, "author"),
}


def read_payload(name):
    if name == "-":
        return parse(sys.stdin.buffer.read(MAX_BYTES + 1))
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
        ):
            raise ValueError("身份投影必须是所属用户的 0600 普通文件")
        return parse(stream.read(MAX_BYTES + 1))


def archive_ledger(table, model):
    return LegacyImportRecord.objects.filter(
        source_system=SOURCE_SYSTEM, source_table=table, target_model=model._meta.label
    )


def frozen_owner():
    ledger = (
        archive_ledger("auth_user", User)
        .filter(
            source_id=str(archive_source_ids()[1]),
            metadata__locked=True,
            metadata__book_source=False,
        )
        .first()
    )
    if not ledger:
        raise CommandError("找不到已核对的匿名公开档案占位账号")
    user = (
        User.objects.select_for_update()
        .filter(
            pk=ledger.target_id, is_active=False, is_staff=False, is_superuser=False
        )
        .first()
    )
    if (
        not user
        or user.has_usable_password()
        or UserInfo.objects.filter(user=user).exclude(wechat="").exists()
    ):
        raise CommandError("匿名档案占位账号已变化")
    return user.pk


def account_plan(payload, counts, *, activate_locked):
    issuer = payload["source_app_id"]
    accounts = {}
    aliases = all_imported_bindings()
    old_actors = dict(
        archive_ledger("auth_user", User)
        .exclude(source_id__in=[str(key) for key in archive_source_ids()])
        .values_list("source_id", "target_id")
    )
    for row in payload["accounts"]:
        key = str(row["source_id"])
        unbound = row["binding"] == "unbound"
        fingerprint = "" if unbound else digest(issuer, row["openid"])
        prior = aliases.filter(source_id=key).first()
        native = None
        if not unbound:
            matches = aliases.filter(fingerprint=fingerprint).exclude(source_id=key)
            if matches.exists():
                counts["account_conflicts"] += 1
                continue
            native = (
                UserInfo.objects.select_related("user")
                .filter(wechat=row["openid"])
                .first()
            )
        if key in old_actors and old_actors[key] not in (
            prior.target_id if prior else None,
            native.pk if native else None,
        ):
            # A full production migration is not an anonymous test snapshot.
            # A source id alone cannot safely claim an existing local identity.
            counts["archive_owner_conflicts"] += 1
            counts["account_conflicts"] += 1
            continue
        if activate_locked and (
            not prior
            or prior.action not in ("created_locked", "activated", "password_verified")
        ):
            counts["account_conflicts"] += 1
            continue
        if prior:
            owner = (
                UserInfo.objects.select_related("user")
                .filter(pk=prior.target_id)
                .first()
            )
            if (
                prior.metadata.get("app_id") != issuer
                or prior.metadata.get("disabled") is True
                or prior.metadata.get("wechat_revoked") is True
                or not owner
                or owner.user.is_staff
                or owner.user.is_superuser
                or (native and owner.pk != native.pk)
                or aliases.filter(target_id=owner.pk).exclude(source_id=key).exists()
            ):
                counts["account_conflicts"] += 1
                continue
            if is_locked_archive(prior, owner):
                if unbound:
                    action = "existing_locked"
                elif activate_locked:
                    action = "activated"
                else:
                    counts["accounts_activation_required"] += 1
                    continue
            elif password_activated(prior) and owner.user.is_active:
                if unbound:
                    action = "existing"
                elif activate_locked and owner.wechat in ("", row["openid"]):
                    action = "add_verified_wechat"
                else:
                    counts["accounts_activation_required"] += 1
                    continue
            elif (
                unbound
                or prior.metadata.get("locked") is True
                or prior.fingerprint != fingerprint
                or not owner.user.is_active
                or (owner.wechat and owner.wechat != row["openid"])
            ):
                counts["account_conflicts"] += 1
                continue
            else:
                action = "existing"
            accounts[key] = (owner.pk, action, fingerprint, None)
            counts[f"accounts_{action}"] += 1
        elif native:
            if (
                not native.user.is_active
                or native.user.is_staff
                or native.user.is_superuser
                or aliases.filter(target_id=native.pk).exists()
            ):
                counts["account_conflicts"] += 1
                continue
            accounts[key] = (native.pk, "linked", fingerprint, None)
            counts["accounts_linked"] += 1
        else:
            dialect = (
                resolve_dialect(row["primary_dialect"])
                if row["primary_dialect"]
                else None
            )
            if dialect and not dialect.qualified_code.startswith("闽.莆仙."):
                dialect = None
            action = "created_locked" if unbound else "created"
            accounts[key] = (None, action, fingerprint, dialect.pk if dialect else None)
            counts[f"accounts_{action}"] += 1
    return accounts


def contribution_plan(payload, accounts, anonymized_id, counts):
    plan = []
    requested = {table: {} for table in MODELS}
    for row in payload["contributions"]:
        requested[row["table"]][str(row["source_id"])] = str(row["creator_source_id"])
    for table, mapping in requested.items():
        model, owner_field = MODELS[table]
        ledgers = archive_ledger(table, model).filter(source_id__in=mapping)
        old_ids = dict(ledgers.values_list("source_id", "target_id"))
        occurrences = Counter(
            archive_ledger(table, model)
            .filter(target_id__in=set(old_ids.values()))
            .values_list("target_id", flat=True)
        )
        targets = model.objects.select_for_update().in_bulk(old_ids.values())
        evidence = set()
        if model in (Entry, Recording):
            field = "entry_id" if model is Entry else "recording_id"
            evidence = set(
                EvidenceLink.objects.filter(
                    **{field + "__in": targets},
                    relation_type=EvidenceLink.RelationType.SUBMITTED,
                    evidence__source_type=EvidenceRecord.SourceType.LEGACY,
                    evidence__source_metadata__visibility=True,
                ).values_list(field, "evidence__citation")
            )
        for source, creator in mapping.items():
            obj = targets.get(old_ids.get(source))
            if not obj or occurrences[obj.pk] != 1 or creator not in accounts:
                counts["contributions_unavailable"] += 1
                continue
            if model is Article:
                public = obj.visible
            else:
                legacy = (obj.metadata or {}).get("legacy", {})
                public = (
                    obj.visibility
                    and legacy.get("system") == SOURCE_SYSTEM
                    and legacy.get("table") == table
                    and str(legacy.get("id")) == source
                    and (obj.pk, f"{SOURCE_SYSTEM}:{table}:{source}") in evidence
                )
                if model is Recording:
                    public = (
                        public
                        and obj.status == Recording.Status.PUBLISHED
                        and obj.media_id is None
                    )
                if model is Entry:
                    public = public and obj.status != Entry.Status.REDIRECTED
            if not public:
                counts["contributions_unavailable"] += 1
                continue
            now = getattr(obj, owner_field + "_id")
            if now != anonymized_id:
                counts[
                    (
                        "contributions_existing"
                        if now == accounts[creator][0]
                        else "contribution_owner_conflicts"
                    )
                ] += 1
                continue
            plan.append((table, obj.pk, creator))
            counts["contributions_to_link"] += 1
    return plan


def apply_plan(payload, accounts, plan, anonymized_id):
    target_ids = {}
    for row in payload["accounts"]:
        key = str(row["source_id"])
        if key not in accounts:
            continue
        pk, action, fingerprint, dialect_id = accounts[key]
        if action in ("created", "created_locked"):
            locked = action == "created_locked"
            user = User(
                username=("preview_archive_" if locked else "preview_wx_")
                + secrets.token_hex(16),
                is_active=not locked,
                is_staff=False,
                is_superuser=False,
                email="",
            )
            user.set_unusable_password()
            user.save()
            pk = user.pk
            UserInfo.objects.create(
                user=user,
                nickname=row["nickname"] or "乡音用户",
                avatar=row["avatar"],
                primary_dialect_id=dialect_id,
            )
        target_ids[key] = pk
        metadata = {
            "app_id": payload["source_app_id"],
            "snapshot_sha256": payload["snapshot_sha256"],
            "binding": row["binding"],
            "locked": action == "created_locked",
        }
        if action in ("activated", "add_verified_wechat"):
            if (
                action == "activated"
                and User.objects.filter(
                    pk=pk, is_active=False, is_staff=False, is_superuser=False
                ).update(is_active=True)
                != 1
            ):
                raise CommandError("锁定档案已变化")
            alias = all_imported_bindings().get(source_id=key, target_id=pk)
            alias.action = "activated"
            alias.fingerprint = fingerprint
            alias.metadata = {**alias.metadata, **metadata}
            alias.save(
                update_fields=["action", "fingerprint", "metadata", "updated_at"]
            )
        elif action in ("created", "created_locked", "linked"):
            LegacyImportRecord.objects.create(
                source_system=SYSTEM,
                source_table="auth_user",
                source_id=key,
                target_model=User._meta.label,
                target_id=pk,
                fingerprint=fingerprint,
                action=action,
                metadata=metadata,
            )
    for table, pk, creator in plan:
        model, owner = MODELS[table]
        owner += "_id"
        if (
            model.objects.filter(pk=pk, **{owner: anonymized_id}).update(
                **{owner: target_ids[creator]}
            )
            != 1
        ):
            raise CommandError("贡献关联在执行期间已变化")


class Command(BaseCommand):
    help = "仅在兴化语记测试站核对精简投影并安装旧账号的同源微信登录。默认只预演。"

    def add_arguments(self, parser):
        parser.add_argument(
            "--projection", required=True, help="标准输入 - 或私有 0600 JSON 文件"
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--activate-locked",
            action="store_true",
            help="单独预演或启用一名已取得同源绑定的锁定档案",
        )
        parser.add_argument("--expect", help="应用时必填的预演摘要")

    def handle(self, *args, **options):
        if not enabled():
            raise CommandError("身份投影仅允许在微信已配置的兴化语记测试站处理")
        try:
            payload = read_payload(options["projection"])
        except OSError as error:
            raise CommandError("无法读取私有身份投影") from error
        except ValueError as error:
            raise CommandError(str(error)) from None
        if payload["source_app_id"] != settings.APP_ID:
            raise CommandError("旧站 AppID 与测试站不属于同一微信应用")
        activate_locked = options["activate_locked"]
        if activate_locked and (
            len(payload["accounts"]) != 1
            or payload["accounts"][0]["binding"] != "wechat"
        ):
            raise CommandError("启用锁定档案时需提供单一同源微信绑定账户")
        if (options["apply"] or options["expect"]) and not SHA.fullmatch(
            options["expect"] or ""
        ):
            raise CommandError("请先预演并提供对应摘要")
        lock_sqlite = connection.vendor == "sqlite" and options["apply"]
        if lock_sqlite:
            connection.ensure_connection()
            previous_mode = connection.transaction_mode
            connection.transaction_mode = "IMMEDIATE"
        try:
            with transaction.atomic():
                counts = Counter()
                anonymous_user = frozen_owner()
                accounts = account_plan(
                    payload, counts, activate_locked=activate_locked
                )
                if activate_locked and not accounts:
                    raise CommandError("锁定档案不符合启用条件，或与现有绑定冲突")
                if options["apply"] and counts["archive_owner_conflicts"]:
                    raise CommandError(
                        "测试库中已有归档账号指向其他身份。请核对归档映射，未写入本批账号。"
                    )
                claims = contribution_plan(payload, accounts, anonymous_user, counts)
                signature = salted_hmac(
                    "hinghwa-preview-identity.plan.v1",
                    json.dumps(
                        [payload, accounts, claims], ensure_ascii=False, sort_keys=True
                    ),
                    algorithm="sha256",
                ).hexdigest()
                if options["expect"] and not secrets.compare_digest(
                    signature, options["expect"]
                ):
                    raise CommandError("测试站账号或来源关联已变化，请重新预演")
                if options["apply"]:
                    apply_plan(payload, accounts, claims, anonymous_user)
        finally:
            if lock_sqlite:
                connection.transaction_mode = previous_mode
        self.stdout.write(
            json.dumps(
                {"applied": options["apply"], "sha256": signature, **counts},
                sort_keys=True,
            )
        )
