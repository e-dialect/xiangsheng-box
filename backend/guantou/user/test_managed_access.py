from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from user.models import UserInfo
from user.tokens import generate_token


class ManagedAccessTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            username="synthetic-managed", email="managed@example.invalid", is_staff=True
        )
        UserInfo.objects.create(user=user, wechat="synthetic-openid")
        self.owner = user
        self.base = f"/users/{user.pk}"
        self.token = generate_token(user)
        guard = patch(
            "user.preview_staff.is_managed_staff", side_effect=lambda u: u.pk == user.pk
        )
        self.enterContext(patch("user.preview_staff.verified_source", return_value=77))
        guard.start()
        self.addCleanup(guard.stop)

    def send(self, method, path, data):
        return getattr(self.client, method)(
            path,
            data,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )

    def test_only_profile_changes_keep_the_current_bearer(self):
        for method, suffix, data in [
            ("put", "", {"user": {"username": "different"}}),
            ("put", "", {"user": {"telephone": "12345678901"}}),
            ("put", "/password", {"newpassword": "synthetic-password"}),
            ("post", "/password/reset", {}),
            ("put", "/wechat", {}),
            ("delete", "/wechat", {}),
            ("put", "/wechat/web", {}),
            ("put", "/email", {}),
            ("delete", "/email", {}),
        ]:
            with self.subTest(path=suffix, method=method):
                self.assertEqual(
                    self.send(method, self.base + suffix, data).status_code, 403
                )
        with patch("user.view.manage.generate_token") as issue:
            response = self.send(
                "put",
                self.base,
                {"user": {"nickname": "甲", "username": self.owner.username}},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["token"], self.token)
            issue.assert_not_called()
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.has_usable_password())
        self.assertEqual(self.owner.user_info.nickname, "甲")
        self.assertEqual(self.owner.user_info.telephone, "")

    def test_reset_does_not_identify_or_modify_managed_user(self):
        with patch("user.view.forget.routing_enabled", return_value=True), patch(
            "user.view.forget.issue_email_code"
        ) as send, patch(
            "user.view.forget.check_email_code", return_value=True
        ) as verify:
            data = {"username": self.owner.username}
            result = self.send("post", "/login/forget", data)
            self.assertEqual(
                result.json(),
                self.send("post", "/login/forget", {"username": "missing"}).json(),
            )
            result = self.send(
                "put",
                "/login/forget",
                {**data, "code": "000000", "password": "synthetic-password"},
            )
            self.assertEqual(result.status_code, 400)
            send.assert_not_called()
            verify.assert_not_called()

    def test_wechat_cannot_log_in_or_duplicate_managed_user(self):
        count = User.objects.count()
        with patch(
            "user.view.wechat.OpenId.get_openid", return_value="synthetic-openid"
        ), patch(
            "user.view.wechat.WechatWebAuth.get_openid", return_value="synthetic-openid"
        ):
            for path in (
                "wechat",
                "wechat/register",
                "wechat/web",
                "wechat/web/register",
            ):
                result = self.send(
                    "post",
                    "/login/" + path,
                    {"code": "mock", "jscode": "mock", "username": "duplicate"},
                )
                self.assertEqual(result.status_code, 403)
                self.assertNotIn("token", result.json())
        self.assertEqual(User.objects.count(), count)
