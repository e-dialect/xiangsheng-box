from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, TestCase

from user.models import UserInfo
from user.tokens import generate_token

from .models import Notification
from .services import send_event_notification, send_notification


def bearer(user):
    return f"Bearer {generate_token(user)}"


class InboxApiTests(TestCase):
    def setUp(self):
        self.sender = User.objects.create_user(username="sender", password="pw")
        self.recipient = User.objects.create_user(username="recipient", password="pw")
        UserInfo.objects.create(user=self.sender, nickname="发送者")
        UserInfo.objects.create(user=self.recipient, nickname="接收者")
        self.client = Client()

    def test_send_list_detail_and_mark_read(self):
        response = self.client.post(
            "/notifications",
            data='{"recipients": [%d], "title": "通知", "content": "内容"}'
            % self.recipient.id,
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(self.sender),
        )
        self.assertEqual(response.status_code, 200)
        notification_id = response.json()["notifications"][0]

        response = self.client.get(
            "/notifications",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["notifications"][0]["title"], "通知")
        self.assertEqual(
            response.json()["notifications"][0]["verb"],
            Notification.Verb.SYSTEM,
        )

        response = self.client.get(
            f"/notifications/{notification_id}",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["unread"])

    def post_mail(self, recipients):
        return self.client.post(
            "/notifications",
            data={"recipients": recipients, "title": "咨询", "content": "请帮助"},
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(self.sender),
        )

    def test_direct_mail_rejects_ineligible_and_malformed_targets_atomically(self):
        admin = User.objects.create_user(username="admin", is_superuser=True)
        inactive = User.objects.create_user(username="inactive", is_active=False)
        UserInfo.objects.create(user=admin, nickname="管理员")
        UserInfo.objects.create(user=inactive, nickname="停用用户")
        for recipients in (
            [self.sender.id],
            [admin.id],
            [inactive.id],
            [2147483647],
            [self.recipient.id, inactive.id],
            [],
            ["-1", self.recipient.id],
            [True],
            [1.5],
            ["bad"],
            ["9" * 100],
            ["--1"],
            None,
            "1",
        ):
            with self.subTest(recipients=recipients):
                self.assertEqual(self.post_mail(recipients).status_code, 400)
                self.assertFalse(Notification.objects.exists())

    def test_delivery_rechecks_recipient_after_search(self):
        for field in ("is_active", "is_superuser"):
            with self.subTest(field=field):
                self.recipient.is_active = True
                self.recipient.is_superuser = False
                self.recipient.save()
                response = self.client.get(
                    f"/users?search={self.recipient.id}",
                    HTTP_AUTHORIZATION=bearer(self.sender),
                )
                self.assertEqual(response.json()["users"][0]["id"], self.recipient.id)
                setattr(self.recipient, field, field == "is_superuser")
                self.recipient.save()
                self.assertEqual(
                    self.post_mail([str(self.recipient.id)]).status_code, 400
                )
                self.assertFalse(Notification.objects.exists())

    def test_administrator_mail_delivers_string_and_integer_sentinel_with_real_actor(
        self,
    ):
        admins = [
            User.objects.create_user(username=f"admin-{i}", is_superuser=True)
            for i in range(2)
        ]
        User.objects.create_user(
            username="inactive-admin", is_superuser=True, is_active=False
        )
        for sentinel in ("-1", -1):
            with self.subTest(sentinel=sentinel):
                response = self.post_mail([sentinel])
                self.assertEqual(response.status_code, 200)
                delivered = Notification.objects.filter(
                    id__in=response.json()["notifications"]
                )
                self.assertEqual(
                    set(delivered.values_list("recipient_id", flat=True)),
                    {admin.id for admin in admins},
                )
                self.assertEqual(
                    set(delivered.values_list("actor_id", flat=True)), {self.sender.id}
                )
        response = self.client.post(
            "/notifications",
            data={"recipients": [str(self.sender.id)], "content": "回复"},
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(admins[0]),
        )
        self.assertEqual(response.status_code, 200)
        reply = Notification.objects.get(id=response.json()["notifications"][0])
        self.assertEqual(reply.recipient_id, self.sender.id)
        self.assertEqual(reply.actor_id, admins[0].id)

    def test_administrator_service_preserves_sender(self):
        admin = User.objects.create_user(username="admin", is_superuser=True)
        ids = send_notification(self.sender, None, "咨询")
        notification = Notification.objects.get(id=ids[0])
        self.assertEqual(notification.actor_id, self.sender.id)
        self.assertEqual(notification.recipient_id, admin.id)

    def test_administrator_mail_without_active_administrators_fails(self):
        User.objects.create_user(
            username="inactive-admin", is_superuser=True, is_active=False
        )
        self.assertEqual(self.post_mail(["-1"]).status_code, 400)
        self.assertFalse(Notification.objects.exists())

    def test_direct_mail_accepts_frontend_string_ids_without_duplicate_delivery(self):
        response = self.post_mail([str(self.recipient.id), self.recipient.id])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["notifications"]), 1)

    def test_event_notification_exposes_stable_verb_and_target(self):
        notification = send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.USAGE_ATTESTATION,
            description="为你的词条补充了地区使用证据",
            metadata={
                "target_type": "entry",
                "target_id": 42,
                "target_url": "/pages/entries/details?id=42",
                "comment_id": 7,
                "parent_comment_id": 3,
            },
        )

        response = self.client.get(
            "/notifications",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )

        self.assertEqual(response.status_code, 200)
        item = response.json()["notifications"][0]
        self.assertEqual(item["id"], notification.id)
        self.assertEqual(item["verb"], Notification.Verb.USAGE_ATTESTATION)
        self.assertEqual(
            item["target"],
            {
                "type": "entry",
                "id": 42,
                "url": "/pages/entries/details?id=42",
                "comment_id": 7,
                "parent_comment_id": 3,
            },
        )

    def test_list_filters_by_verb(self):
        send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.RECORDING_LIKE,
            description="赞了你的录音",
        )
        send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.ENTRY_BOOKMARK,
            description="收藏了你的词条",
        )

        response = self.client.get(
            "/notifications",
            {"verb": "recording.like"},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(
            response.json()["notifications"][0]["verb"],
            Notification.Verb.RECORDING_LIKE,
        )

        response = self.client.get(
            "/notifications",
            {"verb": "recording.like,entry.bookmark"},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)
        self.assertEqual(
            {item["verb"] for item in response.json()["notifications"]},
            {
                Notification.Verb.RECORDING_LIKE,
                Notification.Verb.ENTRY_BOOKMARK,
            },
        )

        empty = self.client.get(
            "/notifications",
            {"verb": ","},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(empty.status_code, 400)

        unknown = self.client.get(
            "/notifications",
            {"verb": "recording.like,not-a-verb"},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(unknown.status_code, 400)

    def test_event_notification_suppresses_self_notifications(self):
        result = send_event_notification(
            actor=self.sender,
            recipient=self.sender,
            verb=Notification.Verb.ENTRY_BOOKMARK,
        )

        self.assertIsNone(result)
        self.assertFalse(Notification.objects.exists())

    def test_review_with_missing_profiles_is_readable_without_exposing_login(self):
        actor = User.objects.create_user("private-editor-login")
        recipient = User.objects.create_user("private-reader-login")
        row = Notification.objects.create(
            actor=actor,
            recipient=recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description="请补充来源",
            public=False,
            metadata={"status": "returned", "reason": "请补充来源"},
        )
        response = self.client.get(
            "/notifications",
            {"verb": "curation.review"},
            HTTP_AUTHORIZATION=bearer(recipient),
        )
        self.assertEqual(response.status_code, 200)
        item = response.json()["notifications"][0]
        self.assertEqual(item["id"], row.pk)
        self.assertEqual(item["review"]["reason"], "请补充来源")
        for key, account in (("from", actor), ("to", recipient)):
            self.assertEqual(item[key]["nickname"], f"乡友 {account.pk}")
            self.assertEqual(item[key]["avatar"], settings.DEFAULT_AVATAR_URL)
            self.assertNotContains(response, account.username)
            self.assertFalse(UserInfo.objects.filter(user=account).exists())
        other = self.client.get(
            "/notifications", HTTP_AUTHORIZATION=bearer(self.sender)
        )
        self.assertEqual(other.json()["notifications"], [])

    def test_review_mixed_profiles_preserve_public_identity_and_empty_avatar(self):
        no_profile = User.objects.create_user("private-missing-profile-login")
        for known in (self.sender, self.recipient):
            UserInfo.objects.filter(user=known).update(
                avatar="https://example.com/avatar.png"
            )
        for actor, recipient, known, known_key, absent_key in (
            (no_profile, self.recipient, self.recipient, "to", "from"),
            (self.sender, no_profile, self.sender, "from", "to"),
        ):
            with self.subTest(known_key=known_key):
                row = Notification.objects.create(
                    actor=actor,
                    recipient=recipient,
                    verb=Notification.Verb.CURATION_REVIEW,
                    description="请补充来源",
                    public=False,
                )
                response = self.client.get(
                    f"/notifications/{row.pk}",
                    HTTP_AUTHORIZATION=bearer(recipient),
                )
                self.assertEqual(response.status_code, 200)
                item = response.json()
                profile = UserInfo.objects.get(user=known)
                self.assertEqual(item[known_key]["nickname"], profile.nickname)
                self.assertEqual(item[known_key]["avatar"], profile.avatar)
                self.assertEqual(item[absent_key]["nickname"], f"乡友 {no_profile.pk}")
                self.assertEqual(
                    item[absent_key]["avatar"], settings.DEFAULT_AVATAR_URL
                )
                self.assertNotContains(response, no_profile.username)
                self.assertFalse(UserInfo.objects.filter(user=no_profile).exists())

        UserInfo.objects.filter(user=self.sender).update(avatar="")
        row = Notification.objects.create(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description="请补充来源",
            public=False,
        )
        response = self.client.get(
            "/notifications", HTTP_AUTHORIZATION=bearer(self.recipient)
        )
        self.assertEqual(response.status_code, 200)
        item = next(
            item for item in response.json()["notifications"] if item["id"] == row.pk
        )
        self.assertEqual(item["from"]["nickname"], "发送者")
        self.assertEqual(item["from"]["avatar"], settings.DEFAULT_AVATAR_URL)
        self.assertEqual(UserInfo.objects.get(user=self.sender).avatar, "")

    def test_curation_review_notification_exposes_structured_review_and_url_fallback(
        self,
    ):
        rejected = send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description="你的录音暂未进入公开列表",
            metadata={
                "target_type": "recording",
                "target_id": 18,
                "url": "/pages/recordings/details?id=18",
                "status": " rejected ",
                "reason": " 录音前半段背景杂音较大，请重录后再提交。 ",
                "action_type": "review",
            },
        )
        malformed = Notification.objects.create(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.SYSTEM,
            description="兼容非字典元数据",
            metadata=["legacy-array"],
        )

        filtered = self.client.get(
            "/notifications",
            {"verb": "curation.review"},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(filtered.status_code, 200)
        payload = filtered.json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["unread_count"], 2)
        item = payload["notifications"][0]
        self.assertEqual(item["id"], rejected.id)
        self.assertEqual(item["title"], "整理审核结果")
        self.assertEqual(item["verb"], "curation.review")
        self.assertEqual(
            item["target"],
            {
                "type": "recording",
                "id": 18,
                "url": "/pages/recordings/details?id=18",
                "comment_id": None,
                "parent_comment_id": None,
            },
        )
        self.assertEqual(
            item["review"],
            {
                "status": "rejected",
                "reason": "录音前半段背景杂音较大，请重录后再提交。",
                "action_type": "review",
            },
        )

        detail = self.client.get(
            f"/notifications/{malformed.id}",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(detail.status_code, 200)
        self.assertIsNone(detail.json()["review"])
        self.assertEqual(detail.json()["target"]["url"], "")

    def test_list_returns_global_unread_count_across_filters_and_pagination(self):
        first = send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description="审核反馈 1",
            metadata={
                "status": "published",
                "target_type": "recording",
                "target_id": 1,
            },
        )
        send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description="审核反馈 2",
            metadata={"status": "reviewed", "target_type": "entry", "target_id": 2},
        )
        liked = send_event_notification(
            actor=self.sender,
            recipient=self.recipient,
            verb=Notification.Verb.RECORDING_LIKE,
            description="赞了你的录音",
        )
        liked.unread = False
        liked.save(update_fields=["unread"])

        # Switch to a verb tab whose own rows have 0 unread notifications:
        # global unread_count must still report the 2 unread review notifications.
        like_tab = self.client.get(
            "/notifications",
            {"verb": "recording.like"},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(like_tab.status_code, 200)
        self.assertEqual(like_tab.json()["total"], 1)
        self.assertFalse(like_tab.json()["notifications"][0]["unread"])
        self.assertEqual(like_tab.json()["unread_count"], 2)

        # Pagination with pageSize=1 still reports global unread_count=2.
        paged = self.client.get(
            "/notifications",
            {"page": 1, "pageSize": 1},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(paged.status_code, 200)
        self.assertEqual(len(paged.json()["notifications"]), 1)
        self.assertEqual(paged.json()["unread_count"], 2)

        # Mark one notification read and verify global unread_count drops to 1, then 0.
        mark_one = self.client.put(
            "/notifications/unread",
            data=f'{{"notifications": [{first.id}]}}',
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(mark_one.status_code, 200)
        after_one = self.client.get(
            "/notifications",
            {"verb": "recording.like"},
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(after_one.json()["unread_count"], 1)

        mark_all = self.client.put(
            "/notifications/unread",
            data="{}",
            content_type="application/json",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(mark_all.status_code, 200)
        after_all = self.client.get(
            "/notifications",
            HTTP_AUTHORIZATION=bearer(self.recipient),
        )
        self.assertEqual(after_all.json()["unread_count"], 0)
