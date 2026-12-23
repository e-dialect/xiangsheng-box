from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from tencentcloud.sms.v20210111.models import SendSmsResponse

from .models import PhoneChallenge, SmsWindow
from .verification import check_phone_code

SDK = "tencentcloud.sms.v20210111.sms_client.SmsClient.SendSms"


@override_settings(
    SECRET_KEY="test-only-random-secret-for-sms",
    PHONE_CODE_DEMO_MODE=False,
    SMS_ENABLED=True,
    SMS_SECRET_ID="fixture-id",
    SMS_SECRET_KEY="fixture-secret",
    SMS_SIGN_NAME="fixture",
    SMS_APP_ID="1400000000",
    SMS_TEMPLATE_ID="10000",
)
class SmsTests(TestCase):
    phone = "13800000000"

    def setUp(self):
        self.sdk = self.enterContext(patch(SDK))
        self.reply()
        self.generate = self.enterContext(
            patch("user.verification.generate_phone_code", return_value="098765")
        )

    def reply(self, status="Ok", phone=None):
        response = SendSmsResponse()
        response.from_json_string(
            '{"SendStatusSet":[{"Code":"%s","PhoneNumber":"+86%s"}]}'
            % (status, phone or self.phone)
        )
        self.sdk.return_value = response

    def send(self, phone=None, **headers):
        return self.client.post(
            "/users/phone-code",
            {"phone": phone or self.phone},
            content_type="application/json",
            **headers,
        )

    @override_settings(ENVIRONMENT="production", PHONE_CODE_DEMO_MODE=True)
    def test_production_never_returns_demo_code(self):
        with self.assertLogs("log", "INFO") as logs:
            response = self.send()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["delivery"], "sms")
        self.assertNotIn("demo_code", response.json())
        self.assertIn("no-store", response["Cache-Control"])
        self.sdk.assert_called_once()
        message = self.sdk.call_args.args[0]
        self.assertEqual(message.PhoneNumberSet, ["+86" + self.phone])
        self.assertEqual(message.TemplateParamSet, ["098765"])
        self.assertEqual(message.SignName, "fixture")
        self.assertEqual(message.TemplateId, "10000")
        self.assertNotIn(self.phone, str(logs.output))
        self.assertNotIn("098765", str(logs.output))
        self.assertFalse(User.objects.exists())
        self.assertTrue(check_phone_code(self.phone, "098765"))
        self.assertFalse(check_phone_code(self.phone, "098765"))

    @override_settings(SMS_SECRET_KEY="")
    def test_incomplete_config_fails_closed(self):
        self.assertEqual(self.send().status_code, 503)
        self.sdk.assert_not_called()
        self.generate.assert_not_called()

    def test_failure_keeps_previous_code_and_charges_attempt_once(self):
        self.assertEqual(self.send().status_code, 200)
        SmsWindow.objects.update(resets_at=timezone.now())
        self.generate.return_value = "123456"
        self.sdk.side_effect = TimeoutError("13800000000 code 123456")
        with self.assertLogs("log", "ERROR") as logs:
            response = self.send()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("123456", str(logs.output) + response.content.decode())
        self.assertNotIn(self.phone, str(logs.output))
        self.assertEqual(self.send().status_code, 429)
        self.assertEqual(self.sdk.call_count, 2)
        self.assertFalse(User.objects.exists())
        self.assertFalse(check_phone_code(self.phone, "123456"))
        self.assertTrue(check_phone_code(self.phone, "098765"))

    def test_rejection_and_wrong_destination_do_not_issue_codes(self):
        self.reply("FailedOperation")
        self.assertEqual(self.send().status_code, 502)
        self.assertFalse(check_phone_code(self.phone, "098765"))
        SmsWindow.objects.update(resets_at=timezone.now())
        self.reply(phone="13800000001")
        self.assertEqual(self.send().status_code, 502)
        self.assertFalse(check_phone_code(self.phone, "098765"))
        SmsWindow.objects.update(resets_at=timezone.now())
        self.reply()
        self.assertEqual(self.send().status_code, 200)
        self.assertTrue(check_phone_code(self.phone, "098765"))

    def test_wrong_attempt_budget_expiry_and_demo_isolation(self):
        self.send()
        with self.settings(PHONE_CODE_DEMO_MODE=True):
            self.assertFalse(check_phone_code(self.phone, "098765"))
        for _ in range(5):
            self.assertFalse(check_phone_code(self.phone, "000000"))
        self.assertFalse(check_phone_code(self.phone, "098765"))
        self.assertEqual(PhoneChallenge.objects.get().attempts, 5)
        PhoneChallenge.objects.update(
            attempts=0, expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertFalse(check_phone_code(self.phone, "098765"))

    @override_settings(SMS_IP_HOUR_LIMIT=1)
    def test_untrusted_forwarding_headers_do_not_override_peer(self):
        self.send()
        self.assertEqual(
            self.send(
                "13800000001",
                HTTP_X_REAL_IP="192.0.2.1",
                HTTP_X_FORWARDED_FOR="192.0.2.2",
                HTTP_X_VISITOR_ID="replacement",
            ).status_code,
            429,
        )
        self.sdk.assert_called_once()

    @override_settings(SMS_DEVICE_HOUR_LIMIT=1)
    def test_visitor_limit_across_peers(self):
        self.send(HTTP_X_VISITOR_ID="same")
        self.assertEqual(
            self.send(
                "13800000001", HTTP_X_VISITOR_ID="same", REMOTE_ADDR="192.0.2.3"
            ).status_code,
            429,
        )
        self.sdk.assert_called_once()

    @override_settings(SMS_DAY_LIMIT=1)
    def test_cost_ceiling(self):
        self.send()
        self.assertEqual(
            self.send("13800000001", REMOTE_ADDR="192.0.2.2").status_code, 429
        )
        self.sdk.assert_called_once()

    @override_settings(SMS_PHONE_DAY_LIMIT=1)
    def test_phone_daily_limit_after_cooldown(self):
        self.send()
        SmsWindow.objects.filter(
            resets_at__lt=timezone.now() + timedelta(minutes=2)
        ).update(resets_at=timezone.now())
        self.assertEqual(self.send(REMOTE_ADDR="192.0.2.2").status_code, 429)
        self.sdk.assert_called_once()
