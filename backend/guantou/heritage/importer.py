"""Offline migration. The legacy connection stays in one read-only transaction."""

from collections import Counter
from functools import lru_cache
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.hashers import identify_hasher
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from guantou.legacy_import import (
    SOURCE_SYSTEM,
    HinghwaImporter,
    build_review_candidates,
    normalize_legacy_location,
    parse_legacy_datetime,
    resolve_dialect,
    row_fingerprint,
)
from guantou.models import (
    Collection,
    CollectionEntry,
    Entry,
    LegacyImportRecord,
    Recording,
)
from inbox.models import Notification
from user.models import UserInfo
from user.preview_identity_projection import avatar as validated_source_avatar
from user.verification import normalize_email, normalize_phone
from .models import (
    Article,
    ArticleComment,
    Correction,
    Expression,
    LegacyRow,
    Order,
    PointEvent,
    Product,
    Reading,
)


def timestamp(value):
    return parse_legacy_datetime(value) or timezone.now()


def text(row, key):
    return str(row.get(key) or "")


def https_address(value):
    try:
        url = urlsplit(value)
        return bool(
            url.scheme == "https"
            and url.hostname
            and not url.username
            and not url.password
        )
    except ValueError:
        return False


# Account collisions lock a new account or leave credentials unbound.
# Only a proven one-way withdrawal may advance an existing fingerprint.
NON_BLOCKING_CONFLICTS = {
    "username_reserved",
    "email_not_bound",
    "phone_not_bound",
    "wechat_not_bound",
    "visibility_withdrawn",
}


class SnapshotImporter(HinghwaImporter):
    """Never transfer a pre-existing account, its credentials, privileges or balance."""

    def __init__(self, *args, legacy_app_id="", hold_audio=(), **kwargs):
        super().__init__(*args, **kwargs)
        if legacy_app_id and (
            legacy_app_id != settings.APP_ID or legacy_app_id.startswith("DEFAULT")
        ):
            raise ValueError("旧版与目标小程序 AppID 未核对一致")
        self.same_app = bool(legacy_app_id)
        self.hold_audio = set(hold_audio)
        self.tables = {
            row[0]
            for row in self.connection.execute(
                "select name from sqlite_master where type='table'"
            )
        }
        self.report["withheld"] = {}
        self.dialect = resolve_dialect("闽.莆仙")
        if not self.dialect:
            raise ValueError("请先应用方言树迁移")
        if len(self.users) != self._source_count("auth_user") or len(
            self.user_by_id
        ) != len(self.users):
            raise ValueError("旧账号与资料存在缺失或重复，先对账再导入")

    def _rows(self, table):
        # Only internal constants, never user-selected SQL identifiers.
        if table not in self.tables:
            return []
        self.report["source_counts"][table] = self._source_count(table)
        return [
            dict(row)
            for row in self.connection.execute(
                f'SELECT * FROM "{table}" ORDER BY id LIMIT ?', (self.limit or -1,)
            )
        ]

    def _conflict(self, table, pk, reason):
        self.report["conflicts"].append(dict(table=table, source_id=pk, reason=reason))

    def import_users(self):
        phones = Counter(normalize_phone(row["telephone"]) for row in self.users)
        wechat = Counter(row["wechat"] for row in self.users)
        resolve = lru_cache(maxsize=256)(resolve_dialect)
        for row in self.users[: self.limit]:
            key = row["id"]
            existing = self._ledger("auth_user", key)
            if existing:
                if not User.objects.filter(pk=existing.target_id).exists():
                    raise ValueError(f"账号映射丢失，旧编号 {key}")
                if existing.fingerprint != row_fingerprint(row):
                    self._conflict("auth_user", key, "identity_changed")
                self.user_map[key] = existing.target_id
                self.report["skipped"]["users"] += 1
                continue
            username = str(row["username"]).strip()
            book = key == 2 and username == "兴化语记"
            collision = (
                not username or User.objects.filter(username__iexact=username).exists()
            )
            if collision:
                self._conflict("auth_user", key, "username_reserved")
                username = f"legacy_hinghwa_{key}"
                if User.objects.filter(username__iexact=username).exists():
                    raise ValueError(f"临时账号名已占用，旧编号 {key}")
            email = normalize_email(row["email"])
            phone = normalize_phone(row["telephone"])
            wx = row["wechat"] or ""
            if email and (
                email in self.duplicate_emails
                or User.objects.filter(email__iexact=email).exists()
            ):
                self._conflict("auth_user", key, "email_not_bound")
                email = ""
            if phone and (
                phones[phone] != 1 or UserInfo.objects.filter(telephone=phone).exists()
            ):
                self._conflict("auth_user", key, "phone_not_bound")
                phone = ""
            if wx and not self.same_app:
                self.report["normalized"]["wechat_awaiting_appid"] += 1
                wx = ""
            if wx and (wechat[wx] != 1 or UserInfo.objects.filter(wechat=wx).exists()):
                self._conflict("auth_user", key, "wechat_not_bound")
                wx = ""
            if row["qq"]:
                self.report["normalized"]["qq_awaiting_appid"] += 1
            locked = book or collision or not row["is_active"]
            user = User(
                username=username,
                is_active=not locked,
                is_staff=False,
                is_superuser=False,
                email="" if locked else email,
                date_joined=timestamp(row["date_joined"]),
            )
            user.set_unusable_password()
            if not locked:
                try:
                    h = identify_hasher(row["password"])
                    if h.algorithm not in (
                        "pbkdf2_sha256",
                        "argon2",
                        "scrypt",
                        "bcrypt_sha256",
                    ):
                        raise ValueError
                    h.decode(row["password"])
                    user.password = row["password"]
                except (ValueError, TypeError, AttributeError, AssertionError):
                    self.report["normalized"]["needs_password_reset"] += 1
            user.save()
            loc = normalize_legacy_location(row["county"], row["town"], for_user=True)
            node = resolve(loc["qualified_code"])
            avatar = str(row["avatar"] or "")
            UserInfo.objects.update_or_create(
                user=user,
                defaults=dict(
                    wechat="" if locked else wx,
                    telephone="" if locked else phone,
                    nickname=str(row["nickname"] or row["username"])[:100],
                    birthday=(
                        parse_date(row["birthday"])
                        if row["birthday"] and row["birthday"] != "1970-01-01"
                        else None
                    ),
                    avatar=validated_source_avatar(avatar),
                    primary_dialect=node,
                    legacy_location=loc["legacy"],
                    points_now=int(row["points_now"] or 0),
                    points_sum=int(row["points_sum"] or 0),
                ),
            )
            self._record_ledger(
                "auth_user", row, user, metadata={"locked": locked, "book_source": book}
            )
            self.user_map[key] = user.pk
            self.report["created"]["users"] += 1

    def _map(self, table, model, key):
        ledger = self._ledger(table, key, target_model=model._meta.label)
        return ledger.target_id if ledger else None

    def _entity(self, table, model, create):
        for row in self._rows(table):
            old = self._ledger(table, row["id"], target_model=model._meta.label)
            if old:
                if old.fingerprint != row_fingerprint(row):
                    self._conflict(table, row["id"], "source_changed")
                if not model.objects.filter(pk=old.target_id).exists():
                    self.report["failed"].append(
                        {
                            "table": table,
                            "source_id": row["id"],
                            "reason": "target_missing",
                        }
                    )
                self.report["skipped"][table] += 1
                continue
            item = create(row)
            if item is None:
                self.report["skipped"][table] += 1
                continue
            self._record_ledger(table, row, item)
            self.report["created"][table] += 1

    def _readings(self):
        rows = self._rows("word_character")
        old = {
            item.source_id: item.fingerprint
            for item in LegacyImportRecord.objects.filter(
                source_system=SOURCE_SYSTEM,
                source_table="word_character",
                target_model=Reading._meta.label,
            )
        }
        pending = []
        ledger = []
        for row in rows:
            key = str(row["id"])
            digest = row_fingerprint(row)
            if key in old:
                if digest != old[key]:
                    self._conflict("word_character", key, "reading_changed")
                self.report["skipped"]["word_character"] += 1
                continue
            pending.append(
                Reading(
                    source_id=row["id"],
                    character=row["character"],
                    traditional=text(row, "traditional"),
                    ipa=text(row, "ipa"),
                    pinyin=text(row, "pinyin"),
                    initial=text(row, "shengmu"),
                    final=text(row, "yunmu"),
                    tone=text(row, "shengdiao"),
                    locality=" ".join(filter(None, (row["county"], row["town"]))),
                    reading_type=text(row, "type"),
                )
            )
            ledger.append(
                LegacyImportRecord(
                    source_system=SOURCE_SYSTEM,
                    source_table="word_character",
                    source_id=key,
                    target_model=Reading._meta.label,
                    fingerprint=digest,
                )
            )
        Reading.objects.bulk_create(pending, batch_size=500)
        for record, reading in zip(ledger, pending):
            record.target_id = reading.pk
        LegacyImportRecord.objects.bulk_create(ledger, batch_size=500)
        self.report["created"]["word_character"] += len(pending)

    def _comment(self, r):
        author = self.user_map.get(r["user_id"])
        article = self._map("article_article", Article, r["article_id"])
        if not author or not article:
            return None
        return ArticleComment.objects.create(
            article_id=article,
            author_id=author,
            body=r["content"],
            created=timestamp(r["time"]),
        )

    def _community(self):
        users = self.user_map.get
        self._entity(
            "word_list",
            Collection,
            lambda r: Collection.objects.create(
                title=r["name"],
                description=text(r, "description"),
                owner_id=users(r["author_id"]),
                is_public=False,
            ),
        )
        self._entity(
            "word_listship",
            CollectionEntry,
            lambda r: (
                CollectionEntry.objects.get_or_create(
                    collection_id=self._map("word_list", Collection, r["li_id"]),
                    entry_id=self.v2_entry_map[r["word_id"]],
                    defaults={"sort_order": r["id"]},
                )[0]
                if r["word_id"] in self.v2_entry_map
                else None
            ),
        )
        self._entity(
            "article_article",
            Article,
            lambda r: Article.objects.create(
                author_id=users(r["author_id"]),
                title=r["title"],
                description=text(r, "description"),
                content=r["content"],
                cover=text(r, "cover"),
                views=max(r["views"], 0),
                visible=bool(r["visibility"]),
                dialect=self.dialect,
                published=timestamp(r["publish_time"]),
                updated=timestamp(r["update_time"]),
            ),
        )
        self._entity("article_comment", ArticleComment, self._comment)
        for r in self._rows("article_comment"):
            if r.get("parent_id") and r["parent_id"] != r["id"]:
                parent = self._map("article_comment", ArticleComment, r["parent_id"])
                pk = self._map("article_comment", ArticleComment, r["id"])
                if parent and pk:
                    ArticleComment.objects.filter(
                        pk=pk, article__comments__id=parent, parent=None
                    ).update(parent_id=parent)
        for table, model, field in (
            ("article_article", Article, "article"),
            ("article_comment", ArticleComment, "comment"),
        ):
            through = model.likes.through

            def like(r):
                target = self._map(table, model, r[field + "_id"])
                if target and users(r["user_id"]):
                    return through.objects.get_or_create(
                        user_id=users(r["user_id"]),
                        **{model._meta.model_name + "_id": target},
                    )[0]

            self._entity(table + "_like_users", through, like)
        self._entity(
            "word_application",
            Correction,
            lambda r: Correction.objects.create(
                author_id=users(r["contributor_id"]),
                reviewer_id=users(r["verifier_id"]),
                dialect=self.dialect,
                entry_id=self.v2_entry_map.get(r["word_id"]),
                writing=text(r, "content_word"),
                body="\n".join(
                    text(r, key)
                    for key in (
                        "definition",
                        "annotation",
                        "mandarin",
                        "standard_ipa",
                        "standard_pinyin",
                        "tags",
                    )
                ),
                reason=text(r, "reason"),
                status="history",
            ),
        )
        self._entity(
            "website_dailyexpression",
            Expression,
            lambda r: Expression.objects.create(
                mandarin=r["mandarin"],
                character=r["character"],
                pinyin=text(r, "pinyin"),
                english=text(r, "english"),
            ),
        )
        self._entity(
            "notifications_notification",
            Notification,
            lambda r: (
                None
                if r["deleted"]
                else Notification.objects.create(
                    recipient_id=users(r["recipient_id"]),
                    unread=bool(r["unread"]),
                    timestamp=timestamp(r["timestamp"]),
                    verb=Notification.Verb.SYSTEM,
                    description=" ".join(
                        (text(r, "verb"), text(r, "description"))
                    ).strip(),
                    metadata={"legacy_id": r["id"]},
                    public=False,
                )
            ),
        )
        self._entity(
            "rewards_transaction",
            PointEvent,
            lambda r: PointEvent.objects.create(
                user_id=users(r["user_id"]),
                reason=text(r, "reason"),
                created=timestamp(r["timestamp"]),
                points=(
                    int(r["points"])
                    if r["action"] == "earn"
                    else -abs(int(r["points"]))
                ),
            ),
        )
        self._entity(
            "rewards_product",
            Product,
            lambda r: Product.objects.create(
                name=r["name"],
                points=r["points"],
                quantity=r["quantity"],
                details=text(r, "details"),
                picture=text(r, "picture"),
                active=False,
            ),
        )
        self._entity(
            "rewards_order",
            Order,
            lambda r: Order.objects.create(
                user_id=users(r["user_id"]), status="history", note=text(r, "comment")
            ),
        )
        self._readings()
        from exams.importer import import_questions

        import_questions(self)
        # Secondary link and history tables have no public endpoint. Keep only
        # the original relationship keys and explicitly allowed history fields.
        for table, fields in {
            "quiz_paper": ("title",),
            "quiz_paper_quizzes": ("paper_id", "quiz_id"),
            "quiz_paperrecord": ("timestamp", "contributor_id", "paper_id"),
            "quiz_quizrecord": (
                "answer",
                "correctness",
                "timestamp",
                "contributor_id",
                "paper_id",
                "quiz_id",
            ),
            "rewards_title": ("name", "points", "color"),
            "word_application_related_words": ("application_id", "word_id"),
            "word_application_related_articles": ("application_id", "article_id"),
            "word_word_related_articles": ("word_id", "article_id"),
        }.items():
            rows = self._rows(table)
            for row in rows:
                _, created = LegacyRow.objects.update_or_create(
                    table=table,
                    source_id=str(row["id"]),
                    defaults={
                        "fingerprint": row_fingerprint(row),
                        "payload": {k: row[k] for k in fields},
                        "withdrawn": False,
                    },
                )
                self.report["created" if created else "skipped"][table] += 1
            if table in self.tables:
                LegacyRow.objects.filter(table=table).exclude(
                    source_id__in=[str(r["id"]) for r in rows]
                ).update(withdrawn=True)

    def recording_allowed(self, row, word_row):
        return (
            super().recording_allowed(row, word_row)
            and row["id"] not in self.hold_audio
            and https_address(row["source"] or "")
        )

    def recording_variant_allowed(self, row, word_row):
        return self.recording_allowed(row, word_row)

    def _withdrawals(self, words, audio):
        if self.limit:
            return
        visible = {row["id"] for row in words if row["visibility"]}
        approved = {
            row["id"]
            for row in audio
            if row["visibility"]
            and row["word_id"] in visible
            and row["id"] not in self.hold_audio
            and https_address(row["source"] or "")
        }
        articles = self._rows("article_article")
        for table, model, allowed, rows in [
            ("word_word", Entry, visible, words),
            ("word_pronunciation", Recording, approved, audio),
            (
                "article_article",
                Article,
                {row["id"] for row in articles if row["visibility"]},
                articles,
            ),
            (
                "article_comment",
                ArticleComment,
                {row["id"] for row in self._rows("article_comment")},
                (),
            ),
        ]:
            if table not in self.tables:
                continue
            ledger = LegacyImportRecord.objects.filter(
                source_system=SOURCE_SYSTEM,
                source_table=table,
                target_model=model._meta.label,
            )
            keep = set(map(str, allowed))
            excluded = [
                pk
                for source, pk in ledger.values_list("source_id", "target_id")
                if source not in keep
            ]
            targets = model.objects.filter(pk__in=excluded)
            if model == Recording:
                targets.update(visibility=False, status=Recording.Status.WITHDRAWN)
            elif model == Entry:
                targets.update(visibility=False)
            else:
                targets.update(visible=False)
            self.report["withheld"][table] = len(excluded)

            # Accept exactly visibility 1 -> 0 after hiding the mapped target.
            # Any concurrent edit or later attempt to republish remains blocking.
            changed = {
                item["source_id"]: item
                for item in self.report["conflicts"]
                if item.get("table") == table
                and item["reason"] in ("source_changed", "source_changed_after_import")
            }
            if not changed:
                continue
            for row in rows:
                if row["id"] not in changed or row["visibility"] != 0:
                    continue
                previous = ledger.filter(
                    source_id=str(row["id"]),
                    target_id__in=model.objects.values("pk"),
                    fingerprint=row_fingerprint({**row, "visibility": 1}),
                )
                if previous.update(fingerprint=row_fingerprint(row)):
                    changed[row["id"]]["reason"] = "visibility_withdrawn"

    @transaction.atomic
    def run(self):
        self.report["source_counts"]["auth_user"] = len(self.users)
        words = self._rows("word_word")
        audio = self._rows("word_pronunciation")
        self.review_candidates = build_review_candidates(words, audio)
        self.import_users()
        self.import_entries_v2()
        self.import_recordings_v2()
        self.import_review_candidates_v2()
        if not self.limit:
            self._community()
        self._withdrawals(words, audio)
        result = self.final_report()
        blocking = Counter(
            item["reason"]
            for item in result["conflicts"]
            if item["reason"] not in NON_BLOCKING_CONFLICTS
        )
        result["blocking_conflicts"] = dict(blocking)
        if self.apply and blocking:
            summary = ", ".join(
                f"{reason}={n}" for reason, n in sorted(blocking.items())
            )
            raise ValueError(
                f"关键来源冲突（{summary}），已取消整批写入。请在隔离副本核对差异。"
            )
        if self.apply and settings.ENVIRONMENT == "production" and result["failed"]:
            raise ValueError("存在迁移失败项，已取消整批写入。请先在隔离副本查明原因。")
        if not self.apply:
            transaction.set_rollback(True)
        return result
