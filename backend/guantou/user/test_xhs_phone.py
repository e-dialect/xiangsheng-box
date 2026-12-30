"""Synthetic mini-program exchanges. Never contact XHS or send an SMS."""

import base64
import json
import secrets
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from audit.models import ObjectChangeLog
from siteconfig.models import SiteSettings
from .models import UserInfo, XhsPhoneGrant
from .tokens import token_user

HOST = "mini.example.test"
OTHER = "other.example.test"
PHONE = "13800000000"
PATH = "/login/xhs/phone"
CONFIG = dict(
    SECRET_KEY="test-only-xhs-phone",
    XHS_MINI_APP_ID="fixture-app",
    XHS_MINI_APP_SECRET="fixture-secret",
    XHS_PHONE_ENABLED=True,
    BOX_XHS_API_HOSTS={HOST: "general", OTHER: "general"},
    SMS_ENABLED=False,
    PHONE_CODE_DEMO_MODE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)


def encoded(data):
    return base64.b64encode(data).decode()


def provider(**data):
    return Mock(
        status_code=200, json=lambda: {"code": 0, "success": True, "data": data}
    )


class ConsentFixture:
    def setUp(self):
        cache.clear()
        SiteSettings.get_solo()
        self.post = self.enterContext(
            patch(
                "user.view.xhs.requests.post",
                return_value=provider(access_token="fixture-token"),
            )
        )
        self.key = secrets.token_bytes(16)
        self.get = self.enterContext(patch("user.view.xhs.requests.get"))
        self.provider_key(self.key)

    def provider_key(self, key):
        self.get.return_value = provider(
            openid="fixture-openid", session_key=encoded(key)
        )

    def consent(self, code="once", **changes):
        iv = secrets.token_bytes(16)
        info = {
            "phoneNumber": PHONE,
            "purePhoneNumber": PHONE,
            "countryCode": "86",
            "watermark": {
                "appId": "fixture-app",
                "timestamp": int(timezone.now().timestamp()),
            },
            **changes,
        }
        data = AES.new(self.key, AES.MODE_CBC, iv=iv).encrypt(
            pad(json.dumps(info).encode(), 16)
        )
        return {"code": code, "encryptedData": encoded(data), "iv": encoded(iv)}

    def send(self, data, host=HOST, path=PATH):
        return Client().post(
            path,
            data,
            content_type="application/json",
            HTTP_HOST=host,
            HTTP_X_BOX_PLATFORM="mp-xhs",
        )

    def complete(self, ticket, **changes):
        return {
            "ticket": ticket,
            "phone": PHONE,
            "action": "create",
            "password": "independent-password",
            **changes,
        }


@override_settings(**CONFIG)
class XhsPhoneTests(ConsentFixture, TestCase):
    def test_official_exchange_then_explicit_creation_without_platform_binding(self):
        body = self.consent()
        response = self.send(body)
        self.assertEqual(response.status_code, 200, response.content)
        self.post.assert_called_once_with(
            "https://miniapp.xiaohongshu.com/api/rmp/token",
            json={"appid": "fixture-app", "secret": "fixture-secret"},
            timeout=8,
            allow_redirects=False,
        )
        self.get.assert_called_once_with(
            "https://miniapp.xiaohongshu.com/api/rmp/session",
            params={
                "app_id": "fixture-app",
                "access_token": "fixture-token",
                "code": "once",
            },
            timeout=8,
            allow_redirects=False,
        )
        self.assertIn("no-store", response["Cache-Control"])
        choice = response.json()
        self.assertEqual(set(choice), {"phone", "ticket", "step"})
        self.assertEqual(choice["step"], "create")
        self.assertFalse(User.objects.exists())
        stored = str(XhsPhoneGrant.objects.values().get())
        for private in [
            PHONE,
            body["encryptedData"],
            encoded(self.key),
            choice["ticket"],
            "fixture-openid",
        ]:
            self.assertNotIn(private, stored)
        decision = self.complete(choice["ticket"])
        self.assertEqual(
            self.send({**decision, "phone": "13900000000"}).status_code, 409
        )
        self.assertEqual(self.send(decision, host=OTHER).status_code, 409)
        with self.settings(XHS_MINI_APP_ID="other"):
            self.assertEqual(self.send(decision).status_code, 409)
        with self.settings(PHONE_CODE_DEMO_MODE=True):
            self.assertEqual(self.send(decision, path="/login/phone").status_code, 409)
        result = self.send(decision)
        user = token_user(result.json()["token"])
        self.assertEqual(user.user_info.telephone, PHONE)
        self.assertFalse(user.user_info.xhs)
        self.assertEqual(
            ObjectChangeLog.objects.get(actor_user=user).after,
            {"event": "phone_created", "source": "xhs"},
        )
        self.assertEqual(self.send(decision).status_code, 409)
        self.assertEqual(self.get.call_count, 1)

    def test_password_required_renewal_does_not_move_old_binding(self):
        old = User.objects.create_user("previous", password="prior-password")
        prior = UserInfo.objects.create(
            user=old, telephone=PHONE, xhs="prior-openid", wechat="prior-wechat"
        )
        choice = self.send(self.consent()).json()
        self.assertEqual(choice["step"], "choose")
        self.assertEqual(
            self.send(self.complete(choice["ticket"], action="login")).status_code, 401
        )
        choice = self.send(self.consent("second")).json()
        response = self.send(
            self.complete(choice["ticket"], action="login", password="prior-password")
        )
        self.assertEqual(token_user(response.json()["token"]), old)
        choice = self.send(self.consent("third")).json()
        renew = self.complete(choice["ticket"], action="renew")
        self.assertEqual(self.send(renew).status_code, 400)
        result = self.send({**renew, "confirmed": True})
        new = token_user(result.json()["token"])
        self.assertNotEqual(new.pk, old.pk)
        prior.refresh_from_db()
        self.assertEqual(
            (prior.xhs, prior.wechat, prior.telephone),
            ("prior-openid", "prior-wechat", ""),
        )
        self.assertEqual((new.user_info.xhs, new.user_info.telephone), ("", PHONE))

    def test_no_recovery_and_stale_owner_remain_protected(self):
        user = User.objects.create_user("legacy")
        UserInfo.objects.create(user=user, telephone=PHONE)
        first = self.send(self.consent()).json()
        self.assertEqual(
            self.send(
                self.complete(first["ticket"], action="renew", confirmed=True)
            ).status_code,
            403,
        )
        second = self.send(self.consent("second")).json()
        user.set_password("changed")
        user.save()
        self.assertEqual(
            self.send(
                self.complete(second["ticket"], action="renew", confirmed=True)
            ).status_code,
            409,
        )
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, user)

    def test_no_client_selected_identity_or_gateway(self):
        body = self.consent()
        for injected in (
            "openid",
            "session_key",
            "appId",
            "phone",
            "telephone",
            "auto_register",
        ):
            self.assertEqual(self.send({**body, injected: "ignored"}).status_code, 401)
        self.assertEqual(self.send(body, host="testserver").status_code, 403)
        for config in [{"XHS_PHONE_ENABLED": False}, {"XHS_MINI_APP_SECRET": ""}]:
            with self.settings(**config):
                self.assertEqual(self.send(body).status_code, 403)
        SiteSettings.objects.update(remote_capabilities={"xhs_auth": False})
        self.assertEqual(self.send(body).status_code, 403)
        self.post.assert_not_called()
        self.get.assert_not_called()

    def test_bad_proof_and_provider_failures_fail_closed(self):
        for body in [
            self.consent(countryCode="1"),
            self.consent(phoneNumber="13900000000"),
            self.consent(watermark={"appId": "fixture-app", "timestamp": 1}),
            self.consent(
                watermark={
                    "appId": "other",
                    "timestamp": int(timezone.now().timestamp()),
                }
            ),
            {**self.consent(), "iv": "bad"},
            {**self.consent(), "encryptedData": "bad"},
        ]:
            self.assertEqual(self.send(body).status_code, 401)
        self.provider_key(secrets.token_bytes(16))
        self.assertEqual(self.send(self.consent()).status_code, 401)
        for response in [
            provider(openid="x"),
            provider(session_key=encoded(self.key)),
            provider(openid="x", session_key=encoded(self.key), app_id="other"),
            Mock(status_code=302),
            Mock(status_code=200, json=lambda: {"success": False, "code": 1}),
        ]:
            self.get.return_value = response
            self.assertEqual(self.send(self.consent()).status_code, 401)
        self.assertFalse(XhsPhoneGrant.objects.exists())

    def test_code_and_ciphertext_replays_and_expired_ticket(self):
        self.key = secrets.token_bytes(24)
        self.provider_key(self.key)
        body = self.consent()
        first = self.send(body).json()
        self.assertEqual(self.send(self.consent()).status_code, 409)
        self.assertEqual(
            self.send({**body, "code": "second"}, host=OTHER).status_code, 409
        )
        XhsPhoneGrant.objects.update(expires_at=timezone.now())
        self.assertEqual(self.send(self.complete(first["ticket"])).status_code, 409)
        self.assertFalse(User.objects.exists())


@override_settings(**CONFIG)
class XhsPhoneRaceTests(ConsentFixture, TransactionTestCase):
    def test_one_concurrent_creator(self):
        decision = self.complete(self.send(self.consent()).json()["ticket"])
        barrier = Barrier(2)

        def submit(_):
            try:
                barrier.wait(timeout=5)
                return self.send(decision).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(submit, range(2))), [200, 409])
        self.assertEqual(User.objects.count(), 1)
