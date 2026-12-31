from unittest.mock import patch
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from guantou.models import Dialect, Entry, EntrySense, EvidenceRecord, Recording
from user.models import EmailVerification, PhoneChallenge, SmsWindow, UserInfo
from user.view.wechat import OpenId
from utils.exceptions.types.not_found import NotFoundException
from utils.exceptions.types.unauthorized import InvalidTokenException

from .tokens import generate_token, token_user
from .verification import (
    check_email_code,
    issue_email_code,
)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailVerificationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    @patch("user.verification.generate_email_code", return_value="123456")
    def test_send_and_consume_email_code(self, generate_email_code):
        response = self.client.post(
            "/users/email-code",
            data='{"email": "User@Example.com"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        record = EmailVerification.objects.get(normalized_email="user@example.com")
        self.assertNotIn("123456", record.code_digest)
        self.assertIsNotNone(record.delivered_at)
        self.assertTrue(
            check_email_code(
                "user@example.com",
                "123456",
                EmailVerification.Purpose.REGISTER,
            )
        )
        self.assertFalse(
            check_email_code(
                "user@example.com",
                "123456",
                EmailVerification.Purpose.REGISTER,
            )
        )

    def test_reject_invalid_email(self):
        response = self.client.post(
            "/users/email-code",
            data='{"email": "invalid"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_rejects_email_already_bound_to_an_account(self):
        User.objects.create_user(username="bound", email="bound@example.com")
        response = self.client.post(
            "/users/email-code",
            data='{"email": "BOUND@example.com", "purpose": "register"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)

    @patch("user.verification.generate_email_code", return_value="123456")
    def test_email_registration_normalizes_address_and_preserves_password_hash(
        self, _generate
    ):
        issue_email_code("New@Example.com", EmailVerification.Purpose.REGISTER)
        response = self.client.post(
            "/users",
            data={
                "username": "email-register",
                "password": "new-pass-123",
                "email": " New@Example.com ",
                "code": "123456",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        user = User.objects.get(username="email-register")
        self.assertEqual(user.email, "new@example.com")
        self.assertTrue(user.check_password("new-pass-123"))

    @patch("user.verification.generate_email_code", return_value="123456")
    def test_bind_purpose_is_required_and_email_binding_succeeds(self, _generate):
        user = User.objects.create_user(username="binder", password="old-pass")
        UserInfo.objects.create(user=user, nickname="Binder")
        issue_email_code("bind@example.com", EmailVerification.Purpose.BIND)
        self.assertFalse(
            check_email_code(
                "bind@example.com", "123456", EmailVerification.Purpose.REGISTER
            )
        )
        response = self.client.put(
            f"/users/{user.id}/email",
            data={"email": "BIND@example.com", "code": "123456"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(user)}",
        )
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.email, "bind@example.com")

    @override_settings(EMAIL_CODE_THROTTLE_SECONDS=0)
    @patch("user.verification.generate_email_code", side_effect=["111111", "222222"])
    def test_resend_invalidates_the_previous_code(self, _generate):
        issue_email_code("resend@example.com", EmailVerification.Purpose.REGISTER)
        issue_email_code("resend@example.com", EmailVerification.Purpose.REGISTER)
        self.assertFalse(
            check_email_code(
                "resend@example.com", "111111", EmailVerification.Purpose.REGISTER
            )
        )
        self.assertTrue(
            check_email_code(
                "resend@example.com", "222222", EmailVerification.Purpose.REGISTER
            )
        )

    @patch("user.verification.generate_email_code", return_value="123456")
    def test_expired_code_is_rejected(self, _generate):
        issue_email_code("expired@example.com", EmailVerification.Purpose.REGISTER)
        EmailVerification.objects.filter(normalized_email="expired@example.com").update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertFalse(
            check_email_code(
                "expired@example.com", "123456", EmailVerification.Purpose.REGISTER
            )
        )

    @override_settings(EMAIL_CODE_MAX_ATTEMPTS=2)
    @patch("user.verification.generate_email_code", return_value="123456")
    def test_maximum_attempts_consumes_the_code(self, _generate):
        issue_email_code("attempts@example.com", EmailVerification.Purpose.REGISTER)
        for _ in range(2):
            self.assertFalse(
                check_email_code(
                    "attempts@example.com",
                    "000000",
                    EmailVerification.Purpose.REGISTER,
                )
            )
        self.assertFalse(
            check_email_code(
                "attempts@example.com", "123456", EmailVerification.Purpose.REGISTER
            )
        )

    @patch("user.verification.generate_email_code", return_value="123456")
    def test_email_delivery_is_throttled(self, _generate):
        first = self.client.post(
            "/users/email-code",
            data={"email": "throttle@example.com", "purpose": "register"},
            content_type="application/json",
        )
        second = self.client.post(
            "/users/email-code",
            data={"email": "throttle@example.com", "purpose": "register"},
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)

    @override_settings(EMAIL_CODE_DEMO_MODE=True)
    @patch("user.verification.generate_email_code", return_value="123456")
    @patch("user.verification.send_mail")
    def test_demo_mode_returns_code_without_smtp(self, send_mail, _generate):
        response = self.client.post(
            "/users/email-code",
            data={"email": "demo@example.com", "purpose": "bind"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["demo_code"], "123456")
        self.assertEqual(payload["delivery"], "demo")
        send_mail.assert_not_called()
        self.assertTrue(
            check_email_code(
                "demo@example.com",
                "123456",
                EmailVerification.Purpose.BIND,
            )
        )

    @override_settings(EMAIL_CODE_DEMO_MODE=False)
    @patch("user.verification.generate_email_code", return_value="123456")
    def test_real_delivery_omits_demo_code(self, _generate):
        response = self.client.post(
            "/users/email-code",
            data={"email": "live@example.com", "purpose": "bind"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("demo_code", response.json())
        self.assertEqual(response.json()["retry_after"], 60)

    @patch("user.verification.generate_email_code", return_value="123456")
    def test_password_reset_uses_username_scope_without_old_token(self, _generate):
        user = User.objects.create_user(
            username="forgotten", email="owner@example.com", password="old-pass"
        )
        UserInfo.objects.create(user=user, nickname="Owner")

        lookup = self.client.get("/login/forget", {"username": "forgotten"})
        self.assertEqual(lookup.status_code, 200)
        self.assertNotIn("owner@example.com", lookup.content.decode())

        sent = self.client.post(
            "/login/forget",
            data='{"username": "forgotten"}',
            content_type="application/json",
        )
        self.assertEqual(sent.status_code, 200)

        reset = self.client.put(
            "/login/forget",
            data='{"username": "forgotten", "code": "123456", "password": "new-pass-123"}',
            content_type="application/json",
        )
        self.assertEqual(reset.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("new-pass-123"))

    def test_forget_lookup_requires_a_bound_email(self):
        user = User.objects.create_user(username="phoneless", password="pw")
        UserInfo.objects.create(user=user, nickname="Phone")
        response = self.client.get("/login/forget", {"username": "phoneless"})
        self.assertEqual(response.status_code, 404)
        self.assertIn("邮箱", response.json()["message"])

    @override_settings(EMAIL_CODE_DEMO_MODE=True)
    @patch("user.verification.generate_email_code", return_value="123456")
    @patch("user.verification.send_mail")
    def test_forget_post_returns_demo_code_without_smtp(self, send_mail, _generate):
        user = User.objects.create_user(
            username="demo-reset", email="reset@example.com", password="old-pass"
        )
        UserInfo.objects.create(user=user, nickname="Reset")
        response = self.client.post(
            "/login/forget",
            data='{"username": "demo-reset"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["demo_code"], "123456")
        send_mail.assert_not_called()


@override_settings(
    PHONE_CODE_DEMO_MODE=True,
    PHONE_CODE_TTL_SECONDS=300,
    PHONE_CODE_THROTTLE_SECONDS=60,
)
class PhoneAuthenticationTests(TestCase):
    phone = "13800000000"

    def setUp(self):
        cache.clear()
        self.client = Client()

    @patch("user.verification.generate_phone_code", return_value="123456")
    def test_demo_code_is_throttled_and_returned(self, generate_phone_code):
        response = self.client.post(
            "/users/phone-code",
            data={"phone": "138 0000-0000"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["demo_code"], "123456")
        self.assertEqual(response.json()["expires_in"], 300)
        self.assertNotEqual(PhoneChallenge.objects.get().digest, "123456")

        throttled = self.client.post(
            "/users/phone-code",
            data={"phone": self.phone},
            content_type="application/json",
        )
        self.assertEqual(throttled.status_code, 429)
        self.assertEqual(generate_phone_code.call_count, 1)

    @override_settings(PHONE_CODE_DEMO_MODE=False)
    @patch("user.verification.generate_phone_code", return_value="123456")
    def test_phone_login_is_disabled_without_demo_or_sms_delivery(
        self, generate_phone_code
    ):
        response = self.client.post(
            "/users/phone-code",
            data={"phone": self.phone},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("demo_code", response.json())
        self.assertEqual(generate_phone_code.call_count, 0)

    def test_invalid_phone_is_rejected(self):
        response = self.client.post(
            "/users/phone-code",
            data={"phone": "23800000000"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)

    def send_code(self, code):
        with patch("user.verification.generate_phone_code", return_value=code):
            response = self.client.post(
                "/users/phone-code",
                {"phone": self.phone},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["demo_code"], code)

    def test_verified_phone_requires_explicit_creation_and_password_login(self):
        for action in ("create", "login"):
            SmsWindow.objects.update(resets_at=timezone.now())
            self.send_code("123456")
            pending = self.client.post(
                "/login/phone",
                {"phone": self.phone, "code": "123456"},
                content_type="application/json",
            )
            self.assertEqual(set(pending.json()), {"step", "ticket"})
            result = self.client.post(
                "/login/phone",
                {
                    "phone": self.phone,
                    "ticket": pending.json()["ticket"],
                    "action": action,
                    "password": "my-password",
                },
                content_type="application/json",
            )
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["is_new"], action == "create")
            user = User.objects.get()
            self.assertTrue(user.has_usable_password())
            self.assertEqual(user.user_info.telephone, self.phone)
            self.assertEqual(token_user(result.json()["token"]), user)
            self.assertEqual(PhoneChallenge.objects.get().decision_digest, "")

    def test_code_is_one_time_and_wrong_code_is_rejected(self):
        self.send_code("123456")
        wrong = self.client.post(
            "/login/phone",
            data={"phone": self.phone, "code": "000000"},
            content_type="application/json",
        )
        self.assertEqual(wrong.status_code, 401)

        accepted = self.client.post(
            "/login/phone",
            data={"phone": self.phone, "code": "123456"},
            content_type="application/json",
        )
        self.assertEqual(accepted.status_code, 200)

        replay = self.client.post(
            "/login/phone",
            data={"phone": self.phone, "code": "123456"},
            content_type="application/json",
        )
        self.assertEqual(replay.status_code, 401)

    def test_nonempty_phone_identity_is_unique(self):
        first = User.objects.create_user(username="first")
        second = User.objects.create_user(username="second")
        UserInfo.objects.create(user=first, telephone=self.phone)

        with self.assertRaises(IntegrityError), transaction.atomic():
            UserInfo.objects.create(user=second, telephone=self.phone)


class WechatPasswordlessRegistrationTests(TestCase):
    @patch("user.view.wechat.OpenId.get_openid", return_value="openid-1")
    def test_wechat_registration_requires_no_password(self, get_openid):
        response = self.client.post(
            "/users/wechat/register",
            data={
                "jscode": "one-time-code",
                "username": "wx_demo_user",
                "telephone": "13800000000",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        user = User.objects.get(id=response.json()["id"])
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.user_info.wechat, "openid-1")
        self.assertEqual(user.user_info.telephone, "")

    @patch("user.view.wechat.OpenId.get_openid", return_value="openid-1")
    def test_wechat_login_matches_openid_exactly(self, get_openid):
        partial = User.objects.create_user(username="partial")
        UserInfo.objects.create(user=partial, wechat="prefix-openid-1-suffix")

        missing = self.client.post(
            "/login/wechat",
            data={"jscode": "one-time-code"},
            content_type="application/json",
        )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["data"]["reason"], "wechat_unbound")

        exact = User.objects.create_user(username="exact")
        UserInfo.objects.create(user=exact, wechat="openid-1")
        response = self.client.post(
            "/login/wechat",
            data={"jscode": "another-code"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], exact.id)

    @override_settings(WECHAT_BIND_DEMO_MODE=True)
    def test_demo_bind_writes_a_local_openid(self):
        user = User.objects.create_user(username="binder")
        UserInfo.objects.create(user=user, nickname="Binder")
        response = self.client.put(
            f"/users/{user.id}/wechat",
            data='{"demo": true, "overwrite": false}',
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(user)}",
        )
        self.assertEqual(response.status_code, 200)
        user.user_info.refresh_from_db()
        self.assertEqual(user.user_info.wechat, f"demo-wechat-{user.id}")

    @override_settings(WECHAT_BIND_DEMO_MODE=False)
    def test_demo_bind_is_rejected_when_wechat_is_configured(self):
        user = User.objects.create_user(username="live-bind")
        UserInfo.objects.create(user=user, nickname="Live")
        response = self.client.put(
            f"/users/{user.id}/wechat",
            data='{"demo": true, "overwrite": false}',
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(user)}",
        )
        self.assertEqual(response.status_code, 400)
        user.user_info.refresh_from_db()
        self.assertEqual(user.user_info.wechat, "")


@override_settings(APP_ID="mini-app-id", APP_SECRET="canonical-mini-secret")
class WechatOpenIdTests(TestCase):
    @patch("user.view.wechat.requests.get")
    def test_uses_canonical_secret_params_and_timeout(self, request_get):
        request_get.return_value.json.return_value = {
            "openid": " openid-from-wechat ",
            "session_key": "session-key",
        }
        self.assertEqual(OpenId("one-time-code").get_openid(), "openid-from-wechat")
        request_get.assert_called_once_with(
            "https://api.weixin.qq.com/sns/jscode2session",
            params={
                "appid": "mini-app-id",
                "secret": "canonical-mini-secret",
                "js_code": "one-time-code",
                "grant_type": "authorization_code",
            },
            timeout=8,
        )

    @patch("user.view.wechat.requests.get")
    def test_rejects_wechat_error_and_malformed_json(self, request_get):
        request_get.return_value.json.return_value = {"errcode": 40029, "errmsg": "bad"}
        with self.assertRaises(NotFoundException):
            OpenId("expired-code").get_openid()

        request_get.return_value.json.side_effect = ValueError("not json")
        with self.assertRaises(NotFoundException):
            OpenId("malformed-response").get_openid()


class BearerTokenTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="collector", password="pw")

    def test_login_and_refresh_token_with_authorization_bearer(self):
        response = self.client.post(
            "/login",
            data='{"username": "collector", "password": "pw"}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]

        response = self.client.put(
            "/login",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], self.user.id)
        self.assertIn("token", response.json())

    def test_role_changes_require_fresh_login_and_staff_password_revokes_session(self):
        from user.tokens import token_check

        previous = generate_token(self.user)
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.assertFalse(token_check(previous))
        staff = generate_token(self.user)
        self.assertEqual(token_check(staff), self.user)
        self.assertFalse(token_check(staff, -1))

        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.assertFalse(token_check(staff))
        admin = generate_token(self.user)
        self.assertEqual(token_check(admin, -1), self.user)
        self.user.set_password("another-password")
        self.user.save(update_fields=["password"])
        self.assertFalse(token_check(admin))
        newest = generate_token(self.user)
        self.user.is_superuser = False
        self.user.is_staff = False
        self.user.save(update_fields=["is_superuser", "is_staff"])
        self.assertFalse(token_check(newest))

    def test_refresh_token_rejects_legacy_token_header(self):
        response = self.client.put(
            "/login",
            HTTP_TOKEN=generate_token(self.user),
        )

        self.assertEqual(response.status_code, 401)

    def test_token_is_invalid_after_account_username_is_replaced(self):
        token = generate_token(self.user)
        self.user.username = "replacement-login"
        self.user.save(update_fields=["username"])

        with self.assertRaises(InvalidTokenException):
            token_user(token)


class UserPrimaryDialectTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="collector", password="pw")
        UserInfo.objects.create(
            user=self.user,
            nickname="采集者",
            telephone="13800000000",
        )
        self.dialect = Dialect.objects.create(name="游洋", code="游洋")

    def test_public_profile_uses_dialect_ref_without_private_fields(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        response = self.client.get(f"/users/{self.user.id}")

        self.assertEqual(response.status_code, 200)
        profile = response.json()["user"]
        self.assertIsNone(profile["primary_dialect"])
        self.assertNotIn("telephone", profile)
        self.assertNotIn("email", profile)
        self.assertNotIn("is_staff", profile)

    @override_settings(
        DEFAULT_AVATAR_URL="https://assets.example.invalid/default-avatar.png"
    )
    def test_owner_profile_exposes_staff_capability(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])

        response = self.client.get(
            f"/users/{self.user.id}",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(self.user)}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["user"]["is_staff"])
        self.assertIsNone(response.json()["user"]["birthday"])
        self.assertTrue(response.json()["user"]["avatar"])

    def test_owner_cannot_claim_another_accounts_phone(self):
        other = User.objects.create_user(username="other", password="pw")
        UserInfo.objects.create(
            user=other,
            nickname="其他用户",
            telephone="13900000000",
        )

        response = self.client.put(
            f"/users/{self.user.id}",
            data='{"user": {"telephone": "139 0000 0000"}}',
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(self.user)}",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "请验证新手机号")

    def test_owner_can_update_primary_dialect_id(self):
        response = self.client.put(
            f"/users/{self.user.id}",
            data=f'{{"user": {{"primary_dialect_id": {self.dialect.id}}}}}',
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(self.user)}",
        )

        self.assertEqual(response.status_code, 200)
        self.user.user_info.refresh_from_db()
        self.assertEqual(self.user.user_info.primary_dialect_id, self.dialect.id)
        self.assertTrue(
            self.user.user_info.followed_dialects.filter(id=self.dialect.id).exists()
        )
        self.assertEqual(
            response.json()["user"]["primary_dialect"]["qualified_code"],
            "游洋",
        )
        self.assertEqual(response.json()["user"]["telephone"], "13800000000")


class UserManageProfileTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="collector", password="pw")
        UserInfo.objects.create(user=self.user, nickname="采集者")
        self.auth = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(self.user)}"}
        self.dialect = Dialect.objects.create(name="莆仙方言", code="莆仙")
        self.public_recording = Recording.objects.create(
            recorder=self.user,
            audio_url="https://example.com/public.mp3",
            usage_dialect=self.dialect,
            visibility=True,
        )
        self.hidden_recording = Recording.objects.create(
            recorder=self.user,
            audio_url="https://example.com/hidden.mp3",
            usage_dialect=self.dialect,
            visibility=False,
        )
        self.public_entry = Entry.objects.create(
            summary="公开词条",
            created_by=self.user,
            visibility=True,
        )
        self.hidden_entry = Entry.objects.create(
            summary="隐藏词条",
            created_by=self.user,
            visibility=False,
        )
        EntrySense.objects.create(
            entry=self.public_entry,
            gloss="公开义项",
            created_by=self.user,
        )
        EntrySense.objects.create(
            entry=self.hidden_entry,
            gloss="隐藏义项",
            created_by=self.user,
        )
        EvidenceRecord.objects.create(
            source_type=EvidenceRecord.SourceType.USER_STATEMENT,
            original_gloss="用户原话",
            contributor=self.user,
        )

    def test_owner_can_update_username_and_receives_a_new_token(self):
        old_token = generate_token(self.user)
        response = self.client.put(
            f"/users/{self.user.id}",
            data='{"user": {"username": "new-handle"}}',
            content_type="application/json",
            **self.auth,
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "new-handle")
        self.assertEqual(response.json()["user"]["username"], "new-handle")
        new_token = response.json()["token"]
        self.assertEqual(token_user(new_token).id, self.user.id)
        with self.assertRaises(InvalidTokenException):
            token_user(old_token)

    def test_username_change_rejects_a_taken_name_without_saving(self):
        User.objects.create_user(username="taken", password="pw")
        response = self.client.put(
            f"/users/{self.user.id}",
            data='{"user": {"username": "Taken"}}',
            content_type="application/json",
            **self.auth,
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["message"], "用户名已被占用")
        self.assertEqual(
            response.json()["data"]["username"]["message"], "用户名已被占用"
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "collector")

    def test_anonymous_profile_omits_uploaded_counts(self):
        response = self.client.get(f"/users/{self.user.id}")

        self.assertEqual(response.status_code, 200)
        contribution = response.json()["contribution"]
        self.assertEqual(contribution["recordings"], 1)
        self.assertEqual(contribution["entries"], 1)
        self.assertEqual(contribution["senses"], 1)
        self.assertEqual(contribution["evidence"], 1)
        self.assertNotIn("recordings_total", contribution)
        self.assertNotIn("entries_total", contribution)
        self.assertNotIn("senses_total", contribution)
        profile = response.json()["user"]
        self.assertNotIn("points_sum", profile)
        self.assertNotIn("title", profile)
        self.assertNotIn("level", profile)

    def test_owner_profile_includes_uploaded_counts(self):
        response = self.client.get(f"/users/{self.user.id}", **self.auth)

        self.assertEqual(response.status_code, 200)
        contribution = response.json()["contribution"]
        self.assertEqual(contribution["recordings"], 1)
        self.assertEqual(contribution["recordings_total"], 2)
        self.assertEqual(contribution["entries"], 1)
        self.assertEqual(contribution["entries_total"], 2)
        self.assertEqual(contribution["senses"], 1)
        self.assertEqual(contribution["senses_total"], 2)
        self.assertEqual(contribution["evidence"], 1)

    def test_owner_profile_includes_password_flag(self):
        response = self.client.get(f"/users/{self.user.id}", **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["user"]["has_password"])
        self.assertNotIn("points_now", response.json()["user"])

    def test_legacy_points_endpoint_is_retired(self):
        response = self.client.get(f"/users/{self.user.id}/points", **self.auth)
        self.assertEqual(response.status_code, 404)

    def test_passwordless_owner_can_set_a_password_without_the_old_one(self):
        self.user.set_unusable_password()
        self.user.save(update_fields=["password"])
        response = self.client.put(
            f"/users/{self.user.id}/password",
            data='{"oldpassword": "", "newpassword": "new-pass"}',
            content_type="application/json",
            **self.auth,
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("new-pass"))

    def test_password_change_still_requires_the_old_password(self):
        response = self.client.put(
            f"/users/{self.user.id}/password",
            data='{"oldpassword": "wrong", "newpassword": "new-pass"}',
            content_type="application/json",
            **self.auth,
        )
        self.assertEqual(response.status_code, 401)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("pw"))


class AvatarUrlTests(TestCase):
    def test_keeps_local_dev_avatar_urls(self):
        from user.avatar import upload_avatar

        local = "http://localhost:8000/files/image/8/2026/08/27/abc.png"
        loopback = "http://127.0.0.1:8000/files/image/8/2026/08/27/abc.png"
        trusted = "https://cos.example.invalid/files/image/8/x.png"
        self.assertEqual(upload_avatar(8, local), local)
        self.assertEqual(upload_avatar(8, loopback), loopback)
        self.assertEqual(upload_avatar(8, trusted), trusted)

    def test_rejects_untrusted_avatar_when_download_fails(self):
        from user.avatar import upload_avatar

        with patch("user.avatar.download_file", return_value=None):
            with self.assertRaises(NotFoundException):
                upload_avatar(8, "https://evil.example/a.png")

    @override_settings(HINGHWA_MANAGED_MEDIA_ENABLED=True)
    def test_preserves_unchanged_legacy_profile_and_refuses_new_nonmedia_avatar(self):
        user = User.objects.create_user(username="avatar-owner")
        existing = "https://previous.example.test/legacy-profile.jpg"
        UserInfo.objects.create(user=user, avatar=existing)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(user)}"}

        def change(avatar):
            return self.client.put(
                f"/users/{user.pk}",
                {"user": {"nickname": "头像测试", "avatar": avatar}},
                content_type="application/json",
                **headers,
            )

        self.assertEqual(change(existing).status_code, 200)
        with patch("user.avatar.download_file") as downloader:
            self.assertEqual(change("http://localhost:8000/admin/").status_code, 400)
            downloader.assert_not_called()
        self.assertEqual(UserInfo.objects.get(user=user).avatar, existing)
        old = "https://cos.example.invalid/files/image/8/x.png"
        self.assertEqual(change(old).status_code, 200)
        self.assertEqual(UserInfo.objects.get(user=user).avatar, old)

    @override_settings(HINGHWA_MANAGED_MEDIA_ENABLED=True)
    @patch("user.view.wechat.WechatWebAuth")
    def test_wechat_registration_validates_supplied_avatar_and_keeps_provider_photo(
        self, auth
    ):
        auth.return_value.get_openid.return_value = "fixture-wechat-avatar"
        provider_photo = "https://thirdwx.qlogo.cn/mmopen/fixture/132"
        auth.return_value.get_user_info.return_value = {"headimgurl": provider_photo}
        endpoint = "/login/wechat/web/register"
        invalid = self.client.post(
            endpoint,
            {
                "username": "avatar-wechat",
                "code": "fixture",
                "avatar": "http://localhost:8000/admin/",
            },
            content_type="application/json",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(User.objects.filter(username="avatar-wechat").exists())
        response = self.client.post(
            endpoint,
            {
                "username": "avatar-wechat",
                "code": "fixture",
                "telephone": "13800000000",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            UserInfo.objects.get(wechat="fixture-wechat-avatar").telephone, ""
        )
        self.assertEqual(
            UserInfo.objects.get(wechat="fixture-wechat-avatar").avatar, provider_photo
        )


class _MockXhsHttpResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


@override_settings(
    XHS_MINI_APP_ID="xhs_app_test_id",
    XHS_MINI_APP_SECRET="xhs_app_test_secret",
)
class XhsAuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def _mock_xhs_api(self, mock_post, mock_get, openid="xhs_openid_001"):
        mock_post.return_value = _MockXhsHttpResponse(
            {
                "code": 0,
                "success": True,
                "data": {"access_token": "xhs_access_token_1", "expire_in": 7200},
            }
        )
        mock_get.return_value = _MockXhsHttpResponse(
            {
                "code": 0,
                "success": True,
                "data": {"openid": openid, "session_key": "xhs_sk_1"},
            }
        )

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_xhs_uses_distinct_token_and_session_contracts(self, post, get):
        self._mock_xhs_api(post, get)
        response = self.client.post(
            "/login/xhs",
            {"code": "once", "app_id": "ignored", "auto_register": True},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("xhs_sk_1", response.content.decode())
        self.assertEqual(
            get.call_args.args, ("https://miniapp.xiaohongshu.com/api/rmp/session",)
        )
        self.assertEqual(
            get.call_args.kwargs["params"],
            {
                "app_id": "xhs_app_test_id",
                "access_token": "xhs_access_token_1",
                "code": "once",
            },
        )
        self.assertEqual(
            post.call_args.args, ("https://miniapp.xiaohongshu.com/api/rmp/token",)
        )
        self.assertEqual(
            post.call_args.kwargs["json"],
            {
                "appid": "xhs_app_test_id",
                "secret": "xhs_app_test_secret",
            },
        )
        for request in (post, get):
            self.assertEqual(request.call_count, 1)
            self.assertIs(request.call_args.kwargs["allow_redirects"], False)

        # The login guide also spells the identifier open_id.
        get.return_value = _MockXhsHttpResponse(
            {"code": 0, "data": {"open_id": "xhs_openid_001", "session_key": "key"}}
        )
        returning = self.client.post(
            "/login/xhs", {"code": "another"}, content_type="application/json"
        )
        self.assertEqual(returning.status_code, 200)
        self.assertEqual(returning.json()["id"], response.json()["id"])
        self.assertFalse(returning.json()["is_new"])

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_provider_failures_cannot_create_or_bind_accounts(self, post, get):
        self._mock_xhs_api(post, get)
        member = User.objects.create_user(username="existing")
        info = UserInfo.objects.create(user=member)
        auth = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(member)}"}
        rejected = self.client.put(
            f"/users/{member.pk}/xhs",
            {"code": "unused"},
            content_type="application/json",
        )
        self.assertIn(rejected.status_code, (401, 403))
        post.assert_not_called()
        get.assert_not_called()
        for result in [
            {"success": False, "code": 0, "data": {"openid": "rejected"}},
            {"data": {"openid": "unconfirmed"}},
            {"success": "false", "data": {"openid": "malformed"}},
            {"success": True, "code": 200, "data": {"openid": "nonzero"}},
            {"success": True, "code": 0, "data": {"openid": ["invalid"]}},
            {"success": True, "code": 0, "data": {}},
        ]:
            with self.subTest(result=result):
                get.return_value = _MockXhsHttpResponse(result)
                for request, url, headers in [
                    (self.client.post, "/login/xhs", {}),
                    (self.client.post, "/users/xhs/register", {}),
                    (self.client.put, f"/users/{member.pk}/xhs", auth),
                ]:
                    response = request(
                        url,
                        {"code": "bad", "username": "untrusted", "auto_register": True},
                        content_type="application/json",
                        **headers,
                    )
                    self.assertEqual(response.status_code, 404)
                    self.assertNotIn("token", response.json())
        info.refresh_from_db()
        self.assertEqual(info.xhs, "")
        self.assertEqual(User.objects.count(), 1)

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_xhs_token_failure_stops_before_session_exchange(self, post, get):
        for status, token in [(302, "redirect"), (200, ["invalid"])]:
            with self.subTest(status=status):
                cache.clear()
                get.reset_mock()
                post.return_value = _MockXhsHttpResponse(
                    {"success": True, "code": 0, "data": {"access_token": token}},
                    status,
                )
                response = self.client.post(
                    "/login/xhs",
                    {"code": "unused", "auto_register": True},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 404)
                get.assert_not_called()
                self.assertFalse(User.objects.exists())

    @override_settings(XHS_MINI_APP_ID="", XHS_MINI_APP_SECRET="")
    def test_unconfigured_xhs_credentials_degrade_gracefully_with_404(self):
        response = self.client.post(
            "/login/xhs",
            {"code": "xhs_code", "auto_register": True},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("尚未配置", response.json()["message"])

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_xhs_login_caches_access_token_and_supports_unbound_and_auto_register(
        self, mock_post, mock_get
    ):
        self._mock_xhs_api(mock_post, mock_get, openid="xhs_openid_alpha")

        unbound = self.client.post(
            "/login/xhs",
            {"code": "code_1", "auto_register": False},
            content_type="application/json",
        )
        self.assertEqual(unbound.status_code, 404)
        self.assertEqual(unbound.json()["data"]["reason"], "xhs_unbound")
        self.assertEqual(mock_post.call_count, 1)

        created = self.client.post(
            "/login/xhs",
            {"code": "code_2", "auto_register": True},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 200, created.content)
        payload = created.json()
        self.assertTrue(payload["is_new"])
        # Second call reused cached access_token without re-posting /api/rmp/token.
        self.assertEqual(mock_post.call_count, 1)
        self.assertEqual(mock_get.call_count, 2)

        user = User.objects.get(pk=payload["id"])
        self.assertTrue(user.username.startswith("xhs_"))
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.user_info.xhs, "xhs_openid_alpha")

        # Private profile exposes boolean xhs flag; public profile hides auto handle.
        private_res = self.client.get(
            f"/users/{user.id}",
            HTTP_AUTHORIZATION=f"Bearer {payload['token']}",
        )
        self.assertEqual(private_res.status_code, 200)
        self.assertIs(private_res.json()["user"]["xhs"], True)
        public_res = self.client.get(f"/users/{user.id}")
        self.assertEqual(public_res.json()["user"]["username"], "")

        user.email = "auto@example.com"
        user.save(update_fields=["email"])
        for has_password in (False, True):
            if has_password:
                user.set_password("test-password")
                user.save(update_fields=["password"])
            denied = self.client.delete(
                f"/users/{user.pk}/xhs",
                HTTP_AUTHORIZATION=f"Bearer {generate_token(user)}",
            )
            self.assertEqual(denied.status_code, 403)

        # Subsequent login with jscode alias returns existing account with is_new=False.
        again = self.client.post(
            "/login/xhs",
            {"jscode": "code_3", "auto_register": True},
            content_type="application/json",
        )
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["id"], user.id)
        self.assertFalse(again.json()["is_new"])

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_xhs_registration_bounds_nickname_and_fallback(self, mock_post, mock_get):
        for index, (path, fields, expected) in enumerate(
            [
                (
                    "/users/xhs/register",
                    {"username": "longnick", "nickname": "乡" * 101},
                    "乡" * 100,
                ),
                ("/users/xhs/register", {"username": "a" * 101}, "a" * 100),
                (
                    "/users/xhs/register",
                    {"username": "trimmed", "nickname": "   "},
                    "trimmed",
                ),
                (
                    "/login/xhs",
                    {"auto_register": True, "nickname": "  " + "乡" * 101},
                    "乡" * 100,
                ),
            ]
        ):
            with self.subTest(index=index):
                self._mock_xhs_api(mock_post, mock_get, openid=f"xhs_length_{index}")
                response = self.client.post(
                    path,
                    {"code": f"length_{index}", **fields},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 200)
                info = UserInfo.objects.get(user_id=response.json()["id"])
                self.assertEqual(info.nickname, expected)
                if "username" in fields:
                    self.assertEqual(info.user.username, fields["username"])

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_xhs_register_ignores_unverified_phone_numbers(self, mock_post, mock_get):
        owner = User.objects.create_user(username="phone_owner")
        taken = "13800000000"
        UserInfo.objects.create(user=owner, telephone=taken)
        client = Client(raise_request_exception=False)
        for index, phone in enumerate(("invalid", "13900000000", taken)):
            with self.subTest(phone=phone):
                openid = f"xhs_new_{index}"
                self._mock_xhs_api(mock_post, mock_get, openid=openid)
                response = client.post(
                    "/users/xhs/register",
                    {
                        "username": f"xhs_new_{index}",
                        "code": f"code_{index}",
                        "telephone": phone,
                    },
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 200)
                info = UserInfo.objects.get(user_id=response.json()["id"])
                self.assertEqual(info.xhs, openid)
                self.assertEqual(info.telephone, "")
        self.assertEqual(UserInfo.objects.get(telephone=taken).user_id, owner.pk)

    @patch("user.view.xhs.requests.get")
    @patch("user.view.xhs.requests.post")
    def test_xhs_register_bind_unbind_email_guard_and_staff_block(
        self, mock_post, mock_get
    ):
        self._mock_xhs_api(mock_post, mock_get, openid="xhs_openid_register")
        reg = self.client.post(
            "/users/xhs/register",
            {"username": "xhs_member", "nickname": "小红薯乡友", "code": "reg_code"},
            content_type="application/json",
        )
        self.assertEqual(reg.status_code, 200, reg.content)
        member = User.objects.get(pk=reg.json()["id"])
        self.assertEqual(member.user_info.xhs, "xhs_openid_register")

        # Duplicate XHS openid cannot register again.
        dup = self.client.post(
            "/users/xhs/register",
            {"username": "xhs_member_2", "code": "reg_code_2"},
            content_type="application/json",
        )
        self.assertEqual(dup.status_code, 409)

        # Unbinding without email is blocked with 403 to prevent lockout.
        auth = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(member)}"}
        no_email_unbind = self.client.delete(f"/users/{member.id}/xhs", **auth)
        self.assertEqual(no_email_unbind.status_code, 403)
        member.refresh_from_db()
        self.assertEqual(member.user_info.xhs, "xhs_openid_register")

        # An email alone cannot log this account in.
        member.email = "xhs_member@example.com"
        member.save(update_fields=["email"])
        self.assertEqual(
            self.client.delete(f"/users/{member.id}/xhs", **auth).status_code, 403
        )
        member.set_password("test-password")
        member.save(update_fields=["password"])
        auth = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(member)}"}
        ok_unbind = self.client.delete(f"/users/{member.id}/xhs", **auth)
        self.assertEqual(ok_unbind.status_code, 200)
        member.user_info.refresh_from_db()
        self.assertEqual(member.user_info.xhs, "")
        login = self.client.post(
            "/login",
            {"username": member.username, "password": "test-password"},
            content_type="application/json",
        )
        self.assertEqual(login.status_code, 200)

        self._mock_xhs_api(mock_post, mock_get, openid="xhs_openid_rebound")
        ok_bind = self.client.put(
            f"/users/{member.id}/xhs",
            {"code": "bind_code"},
            content_type="application/json",
            **auth,
        )
        self.assertEqual(ok_bind.status_code, 200)
        member.user_info.refresh_from_db()
        self.assertEqual(member.user_info.xhs, "xhs_openid_rebound")

        # Managed staff is strictly blocked (403) from XHS login, bind, and unbind.
        with patch("user.view.xhs.is_managed_staff", return_value=True):
            staff_login = self.client.post(
                "/login/xhs",
                {"code": "staff_code", "auto_register": False},
                content_type="application/json",
            )
            self.assertEqual(staff_login.status_code, 403)
            staff_bind = self.client.put(
                f"/users/{member.id}/xhs",
                {"code": "staff_code"},
                content_type="application/json",
                **auth,
            )
            self.assertEqual(staff_bind.status_code, 403)
            staff_unbind = self.client.delete(f"/users/{member.id}/xhs", **auth)
            self.assertEqual(staff_unbind.status_code, 403)
