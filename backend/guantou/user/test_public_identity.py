from django.contrib.auth.models import User
from django.test import TestCase
from types import SimpleNamespace

from guantou.restoration import CommentSerializer
from guantou.shared_serializers import UserLiteSerializer
from heritage.views import author_name
from user.dto.user_all import user_all
from user.dto.user_simple import user_simple
from user.models import UserInfo
from user.public_identity import public_name, public_username
from user.tokens import generate_token


class PublicIdentityTests(TestCase):
    def person(self, handle, nickname):
        user = User.objects.create_user(username=handle)
        UserInfo.objects.create(user=user, nickname=nickname)
        return user

    def test_hidden_login_handle_cannot_replace_a_public_nickname(self):
        key = "preview_archive_" + "a" * 32
        author = self.person(key, "海边的乡友")
        note = SimpleNamespace(author=author)
        for payload in (
            user_all(author),
            user_simple(author),
            UserLiteSerializer(author).data,
        ):
            self.assertNotIn(key, str(payload))
            self.assertEqual(payload["nickname"], "海边的乡友")
        self.assertEqual(author_name(note), "海边的乡友")
        self.assertEqual(CommentSerializer().get_author_name(note), "海边的乡友")
        self.assertEqual(
            CommentSerializer().get_reply_to_author_name(
                SimpleNamespace(reply_to_id=1, reply_to=note)
            ),
            "海边的乡友",
        )
        self.assertEqual(user_all(author, private=True)["username"], key)

    def test_generated_and_contact_labels_keep_their_original_value_only_for_owner(
        self,
    ):
        for handle, nickname in (
            ("wx_" + "c" * 32, "wx_" + "c" * 32),
            ("phone_3491_aabbff00", "乡友3491"),
            ("preview_wx_" + "b" * 32, "wx_Demo9x4S"),
            ("private@example.invalid", "１２３４５６７８９０１"),
        ):
            user = self.person(handle, nickname)
            self.assertEqual(public_username(user), "")
            self.assertEqual(public_name(user), f"乡友 {user.pk}")
            self.assertEqual(user_all(user, private=True)["nickname"], nickname)
        self.assertEqual(public_name(self.person("collector", "")), "collector")
        self.assertEqual(public_name(self.person("wx_collector", "")), "wx_collector")

    def test_recipient_lookup_and_public_profile_do_not_reveal_internal_names(self):
        viewer = self.person("viewer", "访客")
        auth = {"HTTP_AUTHORIZATION": "Bearer " + generate_token(viewer)}
        author = self.person("preview_wx_" + "a" * 32, "蓝色的风")
        other = self.person("phone_8103_deadbeef", "乡友8103")
        short = self.person("phone_abcdefabcdefab", "小海")
        self.assertNotIn(
            short.username, str(self.client.get(f"/users/{short.pk}", **auth).json())
        )
        self.assertEqual(user_all(short, private=True)["username"], short.username)
        self.assertEqual(self.client.get("/users").json()["users"], [])
        self.assertEqual(self.client.get("/users?email=").json()["users"], [])
        for q in ("preview_wx", "aaa", "8103", "phone_", "deadbeef", "abcdefab"):
            data = self.client.get("/users", {"search": q}, **auth).json()
            self.assertEqual(data["users"], [])
        result = self.client.get("/users", {"search": "蓝色"}, **auth).json()["users"]
        self.assertEqual([row["id"] for row in result], [author.pk])
        self.assertEqual(result[0]["username"], "")
        result = self.client.get("/users", {"search": str(other.pk)}, **auth).json()[
            "users"
        ]
        self.assertEqual(result[0]["id"], other.pk)
        self.assertNotIn("8103", str(result[0]))
        self.assertNotIn(
            "preview_wx", str(self.client.get(f"/users/{author.pk}").json())
        )
