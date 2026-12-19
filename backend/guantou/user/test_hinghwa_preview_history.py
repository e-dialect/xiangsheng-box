"""Old personal activity follows the exact preview identity, across repeated rehearsals."""

import hashlib
from io import BytesIO, StringIO
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings

from guantou.dialect_codes import resolve_dialect
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import Dialect, LegacyImportRecord as Receipt, Recording
from heritage.models import Article, ArticleComment, Correction, LegacyRow, PointEvent
from inbox.models import Notification
from siteconfig.stations import root_for
from user.models import UserInfo
from user.preview_history import HOLD, SYSTEM
from user.preview_history_projection import (
    FORMAT,
    AVATAR_ALIAS,
    AVATAR_HOST,
    archive_avatar,
    supplemental_avatar,
    parse,
    readable,
)
from user.preview_wechat import SYSTEM as IDENTITY_SYSTEM, digest
from user.tokens import generate_token
from user.view.hinghwa_login import _issue_session

APP = "wx" + "a" * 16
TEST_API = "https://api.pxm.test.example.invalid"
TIME = "2020-08-02 14:12:05"
COMMAND = "import_hinghwa_test_history"


def profile(pk, **fields):
    base = dict(
        id=pk,
        joined=TIME,
        birthday=None,
        mail="",
        phone="",
        archive_avatar="",
        county="",
        town="",
        now=0,
        total=0,
    )
    return {**base, **fields}


def receipt(table, key, target, **metadata):
    return Receipt.objects.create(
        source_system=SOURCE_SYSTEM,
        source_table=table,
        source_id=str(key),
        target_model=target._meta.label,
        target_id=target.pk,
        metadata=metadata,
    )


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def headers(user):
    return {
        "HTTP_AUTHORIZATION": f"Bearer {generate_token(user)}",
        "HTTP_X_BOX_STATION": "pxm",
    }


@override_settings(
    APP_ID=APP,
    PUBLIC_BACKEND_URL=TEST_API,
    HINGHWA_PREVIEW_API_ORIGIN=TEST_API,
    BOX_STATION_ROOTS={"pxm": "闽.莆仙"},
)
class PreviewHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = root_for("pxm")
        cls.accent = Dialect.objects.create(
            parent=cls.root, code="合成点", name="合成点"
        )
        cls.anon = User.objects.create_user("private-placeholder", is_active=False)
        cls.book = User.objects.create_user("book-source", is_active=False)
        UserInfo.objects.create(user=cls.anon, nickname="匿名投稿")
        UserInfo.objects.create(user=cls.book, nickname="书籍")
        receipt("auth_user", 1, cls.anon, locked=True, book_source=False)
        receipt("auth_user", 2, cls.book, locked=True, book_source=True)
        cls.a = User.objects.create_user("preview_wx_a")
        cls.b = User.objects.create_user("preview_archive_b", is_active=False)
        UserInfo.objects.create(user=cls.a, nickname="甲", points_now=5, points_sum=9)
        UserInfo.objects.create(user=cls.b, nickname="乙")
        for pk, user in ((3, cls.a), (4, cls.b)):
            pending = pk == 4
            Receipt.objects.create(
                source_system=IDENTITY_SYSTEM,
                source_table="auth_user",
                source_id=str(pk),
                target_model="auth.User",
                target_id=user.pk,
                action="created_locked" if pending else "created",
                fingerprint="" if pending else digest(APP, "o" + "a" * 27),
                metadata=dict(
                    app_id=APP,
                    binding="unbound" if pending else "wechat",
                    locked=pending,
                ),
            )
        cls.article = Article.objects.create(
            author=cls.a,
            title="示例甲故事",
            content="一篇公开文章",
            visible=True,
            dialect=cls.root,
            views=7,
        )
        cls.comment = ArticleComment.objects.create(
            author=cls.anon, article=cls.article, body="我也这么讲"
        )
        receipt("article_article", 21, cls.article)
        receipt("article_comment", 31, cls.comment)

    def setUp(self):
        accent = patch(
            "user.preview_history.saved_accent_code",
            side_effect=lambda county, town: (
                self.accent.qualified_code
                if (county, town) == ("合成县", "合成镇")
                else None
            ),
        )
        accent.start()
        self.addCleanup(accent.stop)
        env = patch.dict(
            os.environ,
            {
                "BOX_STATION_ENV": "test",
                "HINGHWA_ARCHIVE_BOOK_SOURCE_ID": "2",
                "HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID": "1",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.data = {
            "app": APP,
            "format": FORMAT,
            "profiles": [
                profile(
                    3,
                    birthday="1990-01-02",
                    county="合成县",
                    town="合成镇",
                    mail="h***@***",
                    phone="****1111",
                    now=25,
                    total=30,
                ),
                profile(4, county="甲地区", town="乙镇"),
            ],
            "points": [
                dict(id="AB123456", owner=3, amount=30, date=TIME, reason="贡献录音"),
                dict(id="AB123457", owner=3, amount=-5, date=TIME, reason="兑换"),
            ],
            "likes": [
                dict(id=41, owner=3, article=21, visible=1),
                dict(id=42, owner=3, article=22, visible=0),
            ],
            "comments": [
                dict(
                    id=31,
                    owner=3,
                    visible=1,
                    article=21,
                    date=TIME,
                    text="",
                    checksum=sha(self.comment.body),
                ),
                dict(
                    id=32,
                    owner=3,
                    visible=0,
                    article=22,
                    date=TIME,
                    text="私下建议",
                    checksum=sha("私下建议"),
                ),
            ],
            "comment_likes": [dict(id=43, owner=3, visible=1, comment=31)],
            "corrections": [
                dict(
                    id=50,
                    owner=3,
                    word=None,
                    writing="示例甲",
                    body="月亮",
                    reason="补充",
                )
            ],
            "messages": [
                dict(
                    id=60,
                    owner=3,
                    sender=4,
                    date=TIME,
                    title="历史私信",
                    text="个人内容",
                    unread=1,
                )
            ],
            "private": [
                dict(
                    id=70,
                    owner=3,
                    kind="recording",
                    date=TIME,
                    title="我的录音",
                    text="niou",
                    views=0,
                ),
                dict(
                    id=70,
                    owner=3,
                    kind="word",
                    date=None,
                    title="原词",
                    text="待校对",
                    views=0,
                ),
                dict(
                    id=71,
                    owner=3,
                    kind="article",
                    date=TIME,
                    title="我的未公开文章",
                    text="草稿内容",
                    views=3,
                ),
                dict(
                    id=72,
                    owner=4,
                    kind="file",
                    date=None,
                    title="文件",
                    text="",
                    views=0,
                ),
            ],
        }

    def invoke(self, **options):
        raw = json.dumps(self.data).encode()
        out = StringIO()
        with patch("sys.stdin", SimpleNamespace(buffer=BytesIO(raw))):
            call_command(COMMAND, stdout=out, **options)
        self.assertNotIn("个人内容", out.getvalue())
        return json.loads(out.getvalue())

    def apply(self):
        plan = self.invoke()
        return self.invoke(apply=True, expect=plan["sha256"])

    def test_single_authenticated_owner_and_unclaimed_archive(self):
        self.assertIsNotNone(self.accent)
        plan = self.invoke()
        self.assertEqual(plan["preferences_mapped"], 1)
        self.assertEqual(plan["preferences_outside"], 1)
        self.assertFalse(PointEvent.objects.exists())
        self.assertFalse(Receipt.objects.filter(source_system=SYSTEM).exists())
        self.assertFalse(self.article.likes.exists())
        result = self.invoke(apply=True, expect=plan["sha256"])
        self.assertEqual(result["balance_delta"], 25)
        info = UserInfo.objects.get(pk=self.a.pk)
        self.assertEqual(info.primary_dialect, self.accent)
        self.assertEqual(info.birthday.isoformat(), "1990-01-02")
        self.assertEqual((info.points_now, info.points_sum), (30, 39))
        self.assertEqual(info.user.date_joined.year, 2020)
        self.assertFalse(info.telephone or info.user.email)
        self.assertFalse(info.user.has_usable_password())
        self.assertEqual(self.article.likes.get(), self.a)
        self.assertEqual(self.comment.likes.get(), self.a)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.author, self.a)
        self.assertEqual(Correction.objects.get().status, "history")
        self.assertEqual(Notification.objects.get().recipient, self.a)
        self.b.refresh_from_db()
        self.assertFalse(self.b.is_active)
        self.assertIsNone(self.b.user_info.primary_dialect)
        self.assertEqual(self.b.user_info.legacy_location["town"], "乙镇")
        self.assertEqual(_issue_session(4)["id"], self.b.pk)
        self.assertFalse(self.b.is_staff)
        self.assertIsNone(_issue_session(2))
        self.assertEqual(self.invoke()["profiles_existing"], 2)

    def test_replay_preserves_later_decisions_and_adds_new_points_only_once(self):
        self.apply()
        self.article.likes.remove(self.a)
        self.comment.likes.remove(self.a)
        Notification.objects.update(unread=False)
        UserInfo.objects.filter(pk=self.a.pk).update(
            primary_dialect=self.root, points_now=59, points_sum=68
        )
        repeated = self.apply()
        self.assertEqual(repeated["points_existing"], 2)
        self.assertNotIn("points_import", repeated)
        self.data["points"].append(
            dict(id="AB123458", owner=3, amount=10, date=TIME, reason="补发")
        )
        self.data["profiles"][0].update(now=35, total=40)
        self.assertEqual(self.apply()["points_import"], 1)
        self.assertNotIn("points_import", self.apply())
        info = UserInfo.objects.get(pk=self.a.pk)
        self.assertEqual((info.points_now, info.points_sum), (69, 78))
        self.assertEqual(info.primary_dialect, self.root)
        self.assertFalse(self.article.likes.exists())
        self.assertFalse(self.comment.likes.exists())
        self.assertFalse(Notification.objects.get().unread)
        self.assertEqual(PointEvent.objects.count(), 3)

    def test_existing_preference_and_birthday_take_priority_over_old_defaults(self):
        url = AVATAR_HOST + "files/image/123/2020/05/01/abc.jpg"
        for row in self.data["profiles"]:
            row["archive_avatar"] = url
        UserInfo.objects.filter(pk=self.a.pk).update(
            avatar="https://example.test/new.jpg"
        )
        UserInfo.objects.filter(pk=self.a.pk).update(
            primary_dialect=self.root, birthday="1993-04-05"
        )
        self.assertEqual(self.apply()["preferences_preserved"], 1)
        info = UserInfo.objects.get(pk=self.a.pk)
        self.assertEqual(info.primary_dialect, self.root)
        self.assertEqual(str(info.birthday), "1993-04-05")
        self.assertEqual(info.legacy_location["town"], "合成镇")
        self.assertEqual(info.avatar, "https://example.test/new.jpg")
        self.assertEqual(UserInfo.objects.get(pk=self.b.pk).avatar, url)

    def test_source_target_and_unverified_identity_changes_abort_before_writing(self):
        original = self.invoke()["sha256"]
        with self.assertRaises(CommandError):
            self.invoke(apply=True)
        UserInfo.objects.filter(pk=self.a.pk).update(points_now=80)
        with self.assertRaisesMessage(CommandError, "重新预演"):
            self.invoke(apply=True, expect=original)
        ArticleComment.objects.update(body="已被改写")
        with self.assertRaisesMessage(CommandError, "正文"):
            self.invoke()
        User.objects.filter(pk=self.b.pk).update(is_staff=True)
        with self.assertRaisesMessage(CommandError, "权限"):
            self.invoke()
        self.assertFalse(Receipt.objects.filter(source_system=SYSTEM).exists())
        self.assertFalse(Notification.objects.exists())

    def test_receipts_validate_owner_and_amount_instead_of_trusting_counts(self):
        self.apply()
        held = LegacyRow.objects.get(table=HOLD + "word")
        held.payload["owner_id"] = self.b.pk
        held.save()
        with self.assertRaisesMessage(CommandError, "归属"):
            self.invoke()
        held.payload["owner_id"] = self.a.pk
        held.save()
        PointEvent.objects.update(points=100)
        with self.assertRaisesMessage(CommandError, "金额"):
            self.invoke()

    def test_bad_projection_wrong_host_and_duplicate_imports_are_rejected(self):
        with patch.dict(os.environ, BOX_STATION_ENV="production"):
            with self.assertRaisesMessage(CommandError, "测试站"):
                self.invoke()
        with self.settings(APP_ID="wx" + "b" * 16):
            with self.assertRaisesMessage(CommandError, "同一应用"):
                self.invoke()
        self.data["profiles"][0]["now"] = 2
        with self.assertRaisesMessage(CommandError, "积分"):
            self.invoke()
        self.data["profiles"][0]["now"] = 25
        self.data["profiles"][1]["password"] = "forbidden"
        with self.assertRaisesMessage(CommandError, "格式"):
            self.invoke()
        del self.data["profiles"][1]["password"]
        self.data["likes"].append(self.data["likes"][0])
        with self.assertRaisesMessage(CommandError, "格式"):
            self.invoke()
        self.data["likes"].pop()
        self.data["messages"][0]["owner"] = 99999
        with self.assertRaisesMessage(CommandError, "格式"):
            self.invoke()
        with self.assertRaises(ValueError):
            parse(b'{"format":0,"format":0}')

    def test_owner_history_is_paginated_excludes_other_people_and_has_no_public_cache(
        self,
    ):
        self.apply()

        def mine(tab, user=self.a, **options):
            return self.client.get(
                "/heritage/mine/", {"tab": tab, **options}, **headers(user)
            )

        self.assertIn(self.client.get("/heritage/mine/").status_code, (401, 403))
        overview = mine("overview")
        self.assertEqual(overview.status_code, 200)
        self.assertIn("no-store", overview["Cache-Control"])
        stats = overview.json()
        self.assertEqual(
            (stats["liked"], stats["articles"], stats["article_views"]), (2, 2, 10)
        )
        self.assertEqual(stats["held_files"], 0)
        self.assertEqual(stats["comments"], 2)
        self.assertEqual(stats["recordings"], 1)
        self.assertEqual(stats["words"], 1)
        self.assertEqual(
            mine("liked", page_size=1).json()["results"][0]["article_id"],
            self.article.pk,
        )
        second = mine("liked", page_size=1, page=2).json()["results"][0]
        self.assertIsNone(second["article_id"])
        self.assertNotIn("标题", second["title"])
        self.assertEqual(mine("private").json()["count"], 2)
        recording = Recording.objects.create(
            usage_dialect=self.accent,
            recorder=self.a,
            visibility=True,
            status=Recording.Status.PUBLISHED,
            original_gloss="秋月",
            audio_url="https://example.test/never-copy.mp3",
        )
        audio = mine("recordings").json()
        self.assertEqual(audio["count"], 2)
        self.assertEqual(audio["results"][0]["recording_id"], recording.pk)
        self.assertIsNone(audio["results"][1]["recording_id"])
        self.assertNotIn("never-copy", str(audio))
        self.assertEqual(mine("overview").json()["recordings"], 2)
        self.assertEqual(mine("words").json()["count"], 1)
        self.assertEqual(mine("comments").json()["count"], 2)
        self.assertEqual(mine("articles").json()["results"][1]["detail"], "草稿内容")
        self.assertEqual(mine("unknown").status_code, 400)
        other = User.objects.create_user("stranger")
        UserInfo.objects.create(user=other)
        self.assertEqual(mine("liked", other, owner=self.a.pk).json()["count"], 0)
        self.assertEqual(mine("private", other, user_id=self.a.pk).json()["count"], 0)
        self.assertEqual(mine("comments", other).json()["count"], 0)
        with patch(
            "heritage.mine.effective_actions", return_value={"article_read": False}
        ):
            self.assertNotIn("liked", mine("overview").json())
        profile_path = f"/users/{self.a.pk}"
        owner = self.client.get(profile_path, **headers(self.a)).json()["user"]
        self.assertEqual(owner["original_contact_hint"]["phone"], "****1111")
        self.assertEqual(owner["original_pronunciation_area"], "合成县合成镇")
        self.assertFalse(owner["can_curate"])
        shown = self.client.get(profile_path, **headers(other)).json()["user"]
        for key in (
            "birthday",
            "original_pronunciation_area",
            "original_contact_hint",
            "can_curate",
        ):
            self.assertNotIn(key, shown)

    def test_private_mail_inbox_sent_and_staff_boundaries(self):
        self.apply()
        staff = User.objects.create_user("staff", is_staff=True, is_superuser=True)
        UserInfo.objects.create(user=staff)
        mail = Notification.objects.get()
        detail = f"/notifications/{mail.pk}"
        self.assertEqual(self.client.get(detail, **headers(staff)).status_code, 404)
        self.assertEqual(
            self.client.get(
                "/notifications", {"to": self.a.pk}, **headers(staff)
            ).json()["total"],
            0,
        )
        self.assertTrue(Notification.objects.get().unread)
        _issue_session(4)
        sent = self.client.get("/notifications", {"from": self.b.pk}, **headers(self.b))
        self.assertEqual(sent.json()["total"], 1)
        self.assertIn("no-store", sent["Cache-Control"])
        self.assertTrue(self.client.get(detail, **headers(self.b)).json()["unread"])
        self.assertFalse(self.client.get(detail, **headers(self.a)).json()["unread"])
        self.assertFalse(Notification.objects.get().unread)
        self.assertNotIn("messages_import", self.apply())

    def test_projection_carries_text_and_no_attachment_addresses(self):
        key = "files/image/123/2021/03/04/photo.jpg"
        self.assertEqual(archive_avatar(AVATAR_ALIAS + key), AVATAR_HOST + key)
        self.assertEqual(archive_avatar(AVATAR_HOST + key), AVATAR_HOST + key)
        approved = {hashlib.sha256((AVATAR_HOST + key).encode()).hexdigest()}
        self.assertEqual(supplemental_avatar(AVATAR_HOST + key, approved), "")
        self.assertEqual(
            supplemental_avatar(AVATAR_ALIAS + key, approved), AVATAR_HOST + key
        )
        self.assertEqual(supplemental_avatar(AVATAR_ALIAS + key, set()), "")
        self.assertEqual(archive_avatar(AVATAR_HOST + key + "?signature=private"), "")
        self.assertEqual(archive_avatar(AVATAR_ALIAS + key + "?temporary=yes"), "")
        self.assertEqual(archive_avatar("https://invalid.test/" + key), "")
        self.assertEqual(
            archive_avatar(AVATAR_HOST + "files/download/2020/06/09/a.png"),
            AVATAR_HOST + "files/download/2020/06/09/a.png",
        )
        text = '<p>标题</p><img src="/files/user/x"><script>private()</script><p>注释 https://invalid.test/x</p>'
        self.assertEqual(readable(text), "标题\n注释 〔链接〕")
