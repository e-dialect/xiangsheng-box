import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from guantou.models import Dialect, Entry, EntryBookmark, Recording
from user.models import UserInfo, WechatLoginRequest
from user.tokens import generate_token, token_user
from user.view.wechat_bridge import OpenId
from user.wechat_launch import WechatLaunchUnavailable, launch_url, mini_program_code

BASE_URL = "/login/wechat/bridge/"
LAUNCH_URL = "https://wxaurl.cn/test-ticket"
QR_IMAGE = "data:image/png;base64,AA=="


@override_settings(
    WECHAT_BRIDGE_WEB_ENABLED=True,
    WECHAT_BRIDGE_APP_ENABLED=True,
    APP_ID="configured-mini-program",
    APP_SECRET="configured-secret",
)
class WechatBridgeTests(TestCase):
    def setUp(self):
        cache.clear()

    def start(self, channel="web"):
        with (
            patch("user.view.wechat_bridge.launch_url", return_value=LAUNCH_URL),
            patch("user.view.wechat_bridge.mini_program_code", return_value=QR_IMAGE),
        ):
            response = self.client.post(
                BASE_URL + "start",
                {"channel": channel},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def post(self, action, **kwargs):
        return self.client.post(
            BASE_URL + action, kwargs, content_type="application/json"
        )

    def confirm(self, attempt, openid, action="confirm", owner=None, **data):
        headers = (
            {"HTTP_AUTHORIZATION": f"Bearer {generate_token(owner)}"} if owner else {}
        )
        with patch.object(OpenId, "get_openid", return_value=openid):
            return self.client.post(
                BASE_URL + action,
                {"request_id": attempt["request_id"], "jscode": "wx-code", **data},
                content_type="application/json",
                **headers,
            )

    def redeem(self, attempt):
        return self.post(
            "exchange",
            request_id=attempt["request_id"],
            exchange_key=attempt["exchange_key"],
        )

    def test_existing_binding_is_reused_and_only_the_initiator_can_redeem(self):
        user = User.objects.create_user(username="existing")
        UserInfo.objects.create(user=user, wechat="already-linked")
        attempt = self.start("app")
        self.assertEqual(attempt["launch_url"], LAUNCH_URL)
        self.assertNotIn(attempt["exchange_key"], attempt["launch_url"])
        login = WechatLoginRequest.objects.get(pk=attempt["request_id"])
        self.assertNotEqual(login.exchange_digest, attempt["exchange_key"])
        response = self.client.get(BASE_URL + "details", {"request_id": login.pk})
        self.assertEqual(
            response.json(), {"channel": "app", "reference": attempt["reference"]}
        )
        self.assertEqual(self.redeem(attempt).status_code, 202)

        self.assertEqual(self.confirm(attempt, "already-linked").status_code, 200)
        self.assertEqual(self.post("exchange", request_id=login.pk).status_code, 410)
        self.assertEqual(
            self.post(
                "exchange", request_id=login.pk, exchange_key="x" * 43
            ).status_code,
            410,
        )
        response = self.redeem(attempt)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["id"], user.pk)
        self.assertFalse(payload["isNew"])
        self.assertEqual(token_user(payload["token"]), user)
        self.assertEqual(self.redeem(attempt).status_code, 410)

    def test_first_confirmation_creates_one_account_across_web_app_and_qr(self):
        qr_attempt = self.start("web_qr")
        self.assertEqual(qr_attempt["qr_image"], QR_IMAGE)
        self.assertTrue(re.fullmatch("[0-9a-f]{32}", qr_attempt["request_id"]))
        self.assertEqual(self.confirm(qr_attempt, "new-openid").status_code, 200)
        self.assertEqual(self.confirm(qr_attempt, "different-openid").status_code, 410)
        new = self.redeem(qr_attempt).json()
        self.assertTrue(new["isNew"])
        self.assertFalse(User.objects.get(pk=new["id"]).has_usable_password())
        for channel in ("web", "app"):
            with self.subTest(channel=channel):
                attempt = self.start(channel)
                self.assertEqual(self.confirm(attempt, "new-openid").status_code, 200)
                existing = self.redeem(attempt).json()
                self.assertEqual(existing["id"], new["id"])
                self.assertFalse(existing["isNew"])
        self.assertEqual(User.objects.count(), 1)

    def test_cancel_and_expiry_invalidate_requests_before_registration(self):
        attempt = self.start()
        self.post("cancel", request_id=attempt["request_id"], exchange_key="x" * 43)
        self.assertEqual(self.redeem(attempt).status_code, 202)
        self.post(
            "cancel",
            request_id=attempt["request_id"],
            exchange_key=attempt["exchange_key"],
        )
        self.assertEqual(self.confirm(attempt, "new-openid").status_code, 410)
        self.assertEqual(self.redeem(attempt).status_code, 410)

        another = self.start()
        WechatLoginRequest.objects.filter(pk=another["request_id"]).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.confirm(another, "new-openid").status_code, 410)
        self.assertEqual(self.redeem(another).status_code, 410)
        self.assertFalse(User.objects.exists())

    def test_unbound_user_can_verify_and_bind_the_original_account(self):
        owner = User.objects.create_user(username="collector")
        UserInfo.objects.create(user=owner)
        dialect = Dialect.objects.create(name="测试方言", code="测试方言")
        entry = Entry.objects.create(created_by=owner)
        bookmark = EntryBookmark.objects.create(user=owner, entry=entry)
        recording = Recording.objects.create(recorder=owner, usage_dialect=dialect)
        attempt = self.start("web_qr")
        self.assertEqual(
            self.confirm(attempt, "wx-a", "confirm-bound").json(),
            {"status": "needs_binding"},
        )
        self.assertEqual(self.redeem(attempt).status_code, 202)
        self.assertEqual(self.confirm(attempt, "wx-a", "bind-confirm").status_code, 401)
        self.assertEqual(
            self.confirm(
                attempt, "wx-a", "bind-confirm", owner, account_id=0
            ).status_code,
            409,
        )
        self.assertEqual(
            self.confirm(
                attempt, "wx-a", "bind-confirm", owner, account_id=owner.pk
            ).status_code,
            200,
        )
        result = self.redeem(attempt).json()
        self.assertEqual(result["id"], owner.pk)
        self.assertFalse(result["isNew"])
        self.assertEqual(User.objects.count(), 1)
        self.assertTrue(
            Recording.objects.filter(pk=recording.pk, recorder_id=result["id"]).exists()
        )
        self.assertTrue(
            EntryBookmark.objects.filter(pk=bookmark.pk, user_id=result["id"]).exists()
        )

    def test_register_requires_explicit_choice_and_binding_conflicts_preserve_owners(
        self,
    ):
        attempt = self.start()
        self.assertEqual(
            self.confirm(attempt, "wx-a", "confirm-bound").json()["status"],
            "needs_binding",
        )
        self.assertFalse(User.objects.exists())
        self.assertEqual(
            self.confirm(attempt, "wx-a", "confirm-register").status_code, 200
        )
        new_account = self.redeem(attempt).json()
        self.assertTrue(new_account["isNew"])
        owner = User.objects.create_user(username="existing")
        info = UserInfo.objects.create(user=owner, wechat="wx-b")
        attempt = self.start()
        for openid in ("wx-a", "wx-c"):
            with self.subTest(openid=openid):
                self.assertEqual(
                    self.confirm(
                        attempt, openid, "bind-confirm", owner, account_id=owner.pk
                    ).status_code,
                    409,
                )
        self.assertEqual(
            self.confirm(attempt, "wx-a", "confirm-register").status_code, 409
        )
        self.assertEqual(self.redeem(attempt).status_code, 202)
        info.refresh_from_db()
        self.assertEqual(info.wechat, "wx-b")
        self.assertEqual(UserInfo.objects.get(wechat="wx-a").user_id, new_account["id"])
        self.assertEqual(
            self.confirm(attempt, "wx-a", "confirm-bound").status_code, 200
        )
        self.assertEqual(self.redeem(attempt).json()["id"], new_account["id"])

    def test_expired_binding_never_changes_the_verified_account(self):
        owner = User.objects.create_user(username="existing")
        info = UserInfo.objects.create(user=owner)
        attempt = self.start()
        WechatLoginRequest.objects.filter(pk=attempt["request_id"]).update(
            expires_at=timezone.now()
        )
        self.assertEqual(
            self.confirm(
                attempt, "wx-a", "bind-confirm", owner, account_id=owner.pk
            ).status_code,
            410,
        )
        info.refresh_from_db()
        self.assertEqual(info.wechat, "")

    def test_rejects_approval_if_binding_was_removed_before_exchange(self):
        user = User.objects.create_user(username="existing")
        info = UserInfo.objects.create(user=user, wechat="already-linked")
        attempt = self.start()
        self.assertEqual(self.confirm(attempt, info.wechat).status_code, 200)
        info.wechat = ""
        info.save(update_fields=["wechat"])
        self.assertEqual(self.redeem(attempt).status_code, 410)

    @override_settings(WECHAT_BRIDGE_APP_ENABLED=False)
    def test_web_and_qr_can_be_enabled_without_app(self):
        flags = self.client.get(BASE_URL + "availability")
        self.assertEqual(flags.json(), {"web": True, "app": False})
        self.assertEqual(self.post("start", channel="app").status_code, 503)
        self.assertEqual(self.start("web")["launch_url"], LAUNCH_URL)
        self.assertEqual(self.start("web_qr")["qr_image"], QR_IMAGE)

    @override_settings(WECHAT_BRIDGE_WEB_ENABLED=False)
    def test_flags_are_independent(self):
        flags = self.client.get(BASE_URL + "availability")
        self.assertEqual(flags.json(), {"web": False, "app": True})
        self.assertEqual(self.post("start", channel="web").status_code, 503)
        self.assertEqual(self.post("start", channel="web_qr").status_code, 503)
        self.assertEqual(self.start("app")["launch_url"], LAUNCH_URL)

    def test_wechat_launch_failure_leaves_no_usable_request(self):
        with patch(
            "user.view.wechat_bridge.launch_url", side_effect=WechatLaunchUnavailable
        ):
            response = self.post("start", channel="web")
        self.assertEqual(response.status_code, 502)
        self.assertIn("无法打开微信小程序", response.json()["message"])
        self.assertFalse(WechatLoginRequest.objects.exists())

    def test_uses_wechat_link_and_qr_apis_with_the_public_request_id(self):
        request_id = "9" * 32
        with patch("user.wechat_launch.requests.post") as post:
            token, link, qr = [post.return_value] * 3
            token.json.side_effect = [
                {"access_token": "test-access-token", "expires_in": 7200},
                {"url_link": LAUNCH_URL},
            ]
            qr.content = b"\xff\xd8\xffdummy-jpeg"
            expires = timezone.now() + timedelta(minutes=5)
            self.assertEqual(launch_url(request_id, expires), LAUNCH_URL)
            self.assertTrue(
                mini_program_code(request_id).startswith("data:image/jpeg;base64,")
            )

        token_call, link_call, qr_call = post.call_args_list
        self.assertTrue(token_call.args[0].endswith("/cgi-bin/stable_token"))
        self.assertEqual(token_call.kwargs["json"]["appid"], "configured-mini-program")
        self.assertTrue(link_call.args[0].endswith("/wxa/generate_urllink"))
        self.assertEqual(link_call.kwargs["json"]["query"], f"request_id={request_id}")
        self.assertEqual(
            link_call.kwargs["json"]["expire_time"], int(expires.timestamp())
        )
        self.assertTrue(qr_call.args[0].endswith("/wxa/getwxacodeunlimit"))
        self.assertEqual(qr_call.kwargs["json"]["scene"], request_id)
        self.assertTrue(qr_call.kwargs["json"]["check_path"])
        self.assertEqual(qr_call.kwargs["json"]["env_version"], "release")
        self.assertEqual(link_call.kwargs["json"]["env_version"], "release")
        self.assertEqual(
            qr_call.kwargs["json"]["page"], link_call.kwargs["json"]["path"]
        )

    @override_settings(WECHAT_BRIDGE_MINI_VERSION="trial")
    def test_trial_bridge_never_launches_the_existing_release_program(self):
        request_id = "1" * 32
        with patch("user.wechat_launch._wechat_request") as send:
            send.return_value.json.return_value = {"url_link": LAUNCH_URL}
            send.return_value.content = b"\xff\xd8\xfftrial"
            launch_url(request_id, timezone.now() + timedelta(minutes=5))
            mini_program_code(request_id)
        link, qr = [call.args[1] for call in send.call_args_list]
        self.assertFalse(qr["check_path"])
        self.assertEqual(link["env_version"], "trial")
        self.assertEqual(qr["env_version"], "trial")
        self.assertEqual(link["path"], qr["page"])
