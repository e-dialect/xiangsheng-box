from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command, CommandError
from django.db import transaction
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import (
    Dialect,
    Entry,
    EvidenceLink,
    EvidenceRecord,
    LegacyImportRecord,
    Recording,
)
from heritage.models import Article
from user.archive_settings import archive_media_host
from user.dto.user_all import user_all
from user.forms import UserFormByWechat
from user.models import UserInfo
from user.preview_identity_projection import FORMAT
from user.preview_wechat import SYSTEM, digest, mini_program_identity
from user.tokens import generate_token, get_request_user, token_check, token_user
from utils.exceptions.types.unauthorized import InvalidTokenException
from user.view.wechat import OpenId, WechatWebAuth, bind_verified_wechat
from user.test_wechat_bridge import BASE_URL, LAUNCH_URL, QR_IMAGE

APP = "wx" + "a" * 16
NEXT_APP = "wx" + "b" * 16
IDENTITY = "o" + "A" * 27
WEB_API = "api.pxm.test.example.invalid"
TEST_API = f"https://{WEB_API}"
MINI_API = "mp-api.pxm.test.example.invalid"
ORIGIN = "https://pxm.test.example.invalid"
ORIGINAL = "/login/hinghwa"
PREVIEW = dict(
    HINGHWA_ORIGINAL_LOGIN=True,
    HINGHWA_PREVIEW_WEB_ORIGIN=ORIGIN,
    HINGHWA_PREVIEW_MINI_HOST=MINI_API,
    HINGHWA_ORIGINAL_LOGIN_HOST="original.example.invalid",
    DEBUG=False,
    ALLOWED_HOSTS=[WEB_API, MINI_API],
    BOX_STATION_HOSTS={WEB_API: "pxm"},
    BOX_MINI_API_HOSTS={MINI_API: "pxm"},
    BOX_STATION_ROOTS={"pxm": "闽.莆仙"},
)


class ArchiveMediaHostTests(SimpleTestCase):
    def test_canonical_and_alias_hosts_are_separate(self):
        with patch.dict(
            os.environ,
            HINGHWA_ARCHIVE_MEDIA_HOST="CDN.example.invalid",
            HINGHWA_ARCHIVE_MEDIA_ALIAS="old.example.invalid",
        ):
            self.assertEqual(archive_media_host(), "cdn.example.invalid")
            self.assertEqual(archive_media_host(alias=True), "old.example.invalid")

    def test_only_bare_hosts_are_accepted(self):
        for host in (
            "http://site.test",
            "site.test:80",
            "bad@site.test",
            "site.test/x",
        ):
            with self.subTest(host=host), patch.dict(
                os.environ, HINGHWA_ARCHIVE_MEDIA_HOST=host
            ):
                with self.assertRaises(ValueError):
                    archive_media_host()


@override_settings(
    APP_ID=APP,
    PUBLIC_BACKEND_URL=TEST_API,
    HINGHWA_PREVIEW_API_ORIGIN=TEST_API,
    WECHAT_BRIDGE_WEB_ENABLED=True,
    WECHAT_BRIDGE_APP_ENABLED=True,
    APP_SECRET="synthetic-secret",
)
class PreviewLegacyIdentityTests(TestCase):
    def setUp(self):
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
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "private.json"
        self.anon = User.objects.create_user(
            username="archive-placeholder", is_active=False
        )
        self.book = User.objects.create_user(
            username="book-placeholder", is_active=False
        )
        self.test_user = User.objects.create_user(
            username="preview-existing", email="synthetic@example.invalid"
        )
        UserInfo.objects.create(user=self.test_user, nickname="现有测试资料")
        self.ledger("auth_user", 1, self.anon, locked=True, book_source=False)
        self.ledger("auth_user", 2, self.book, locked=True, book_source=True)
        self.dialect = Dialect.objects.create(name="方言", code="方言")
        self.word = self.legacy_entry(10, self.anon)
        self.book_word = self.legacy_entry(11, self.book)
        self.existing_word = self.legacy_entry(12, self.test_user)
        self.no_evidence_word = self.legacy_entry(13, self.anon, has_evidence=False)
        self.audio = self.legacy_audio(20)
        self.private_audio = self.legacy_audio(21, visibility=False)
        self.article = Article.objects.create(
            author=self.anon,
            dialect=self.dialect,
            visible=True,
            title="示例",
            content="正文",
        )
        self.ledger("article_article", 30, self.article)
        self.payload = {
            "format": FORMAT,
            "source_app_id": APP,
            "snapshot_sha256": "1" * 64,
            "accounts": [
                {
                    "source_id": 77,
                    "openid": IDENTITY,
                    "nickname": "公开昵称",
                    "nickname_visibility": "public",
                }
            ],
            "contributions": [
                *(
                    {"table": "word_word", "source_id": i, "creator_source_id": 77}
                    for i in [10, 11, 12, 13]
                ),
                *(
                    {
                        "table": "word_pronunciation",
                        "source_id": i,
                        "creator_source_id": 77,
                    }
                    for i in [20, 21]
                ),
                {"table": "article_article", "source_id": 30, "creator_source_id": 77},
            ],
        }

    def ledger(self, table, source, obj, **metadata):
        LegacyImportRecord.objects.create(
            source_system=SOURCE_SYSTEM,
            source_table=table,
            source_id=source,
            target_model=obj._meta.label,
            target_id=obj.pk,
            metadata=metadata,
        )

    def legacy_entry(self, source, owner, has_evidence=True):
        table = "word_word"
        obj = Entry.objects.create(
            created_by=owner,
            visibility=True,
            metadata={
                "legacy": {"system": SOURCE_SYSTEM, "table": table, "id": source}
            },
        )
        self.ledger(table, source, obj)
        if has_evidence:
            self.evidence(table, source, entry=obj)
        return obj

    def legacy_audio(self, source, visibility=True):
        table = "word_pronunciation"
        obj = Recording.objects.create(
            recorder=self.anon,
            usage_dialect=self.dialect,
            visibility=visibility,
            status=Recording.Status.PUBLISHED,
            audio_url="https://cos.example.invalid/example.wav",
            metadata={
                "legacy": {"system": SOURCE_SYSTEM, "table": table, "id": source}
            },
        )
        self.ledger(table, source, obj)
        self.evidence(table, source, visibility=visibility, recording=obj)
        return obj

    def evidence(self, table, source, visibility=True, **target):
        evidence = EvidenceRecord.objects.create(
            source_type=EvidenceRecord.SourceType.LEGACY,
            citation=f"{SOURCE_SYSTEM}:{table}:{source}",
            source_metadata={"visibility": visibility},
            contributor=self.anon,
        )
        EvidenceLink.objects.create(
            evidence=evidence,
            relation_type=EvidenceLink.RelationType.SUBMITTED,
            **target,
        )

    def run_import(self, *args):
        self.path.write_text(json.dumps(self.payload))
        self.path.chmod(0o600)
        stdout = StringIO()
        call_command(
            "import_hinghwa_test_identities",
            "--projection",
            str(self.path),
            *args,
            stdout=stdout,
        )
        self.assertNotIn(IDENTITY, stdout.getvalue())
        return json.loads(stdout.getvalue())

    def apply(self):
        preview = self.run_import()
        return self.run_import("--apply", "--expect", preview["sha256"])

    def test_unbound_projection_cannot_silently_skip_or_claim_an_archived_account(self):
        self.ledger("auth_user", 77, self.test_user)
        self.payload["accounts"].append(
            {"source_id": 78, "binding": "unbound", "nickname_visibility": "private"}
        )
        account = self.payload["accounts"][0]
        account.pop("openid")
        account["binding"] = "unbound"
        preview = self.run_import()
        self.assertEqual(preview["archive_owner_conflicts"], 1)
        self.assertEqual(preview["account_conflicts"], 1)
        with self.assertRaisesMessage(CommandError, "核对归档映射"):
            self.run_import("--apply", "--expect", preview["sha256"])
        self.assertFalse(
            LegacyImportRecord.objects.filter(source_system=SYSTEM).exists()
        )
        self.test_user.refresh_from_db()
        self.assertEqual(self.test_user.username, "preview-existing")

    def test_profile_update_can_echo_an_unchanged_generated_handle(self):
        self.apply()
        info = mini_program_identity(IDENTITY)[0]
        handle = info.user.username
        self.assertGreater(len(handle), 20)
        data = user_all(info.user, private=True)
        data.update(nickname="新昵称", primary_dialect_id=self.dialect.pk)
        path = f"/users/{info.pk}"
        auth = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(info.user)}"}
        response = self.client.put(
            path, {"user": data}, content_type="application/json", **auth
        )
        self.assertEqual(response.status_code, 200, response.content)
        info.refresh_from_db()
        self.assertEqual(info.user.username, handle)
        self.assertEqual(info.nickname, "新昵称")
        self.assertEqual(info.primary_dialect_id, self.dialect.pk)
        data.update(username="x" * 21, nickname="不可提交")
        self.assertEqual(
            self.client.put(
                path, {"user": data}, content_type="application/json", **auth
            ).status_code,
            400,
        )
        info.refresh_from_db()
        self.assertEqual(info.nickname, "新昵称")

    def post_original(self, *, host=WEB_API, origin=ORIGIN, fields=None, secure=True):
        return self.client.post(
            ORIGINAL,
            (
                fields
                if fields is not None
                else {"username": "original", "password": "synthetic-only"}
            ),
            content_type="application/json",
            HTTP_HOST=host,
            secure=secure,
            **({"HTTP_ORIGIN": origin} if origin else {}),
        )

    @override_settings(**PREVIEW)
    @patch("user.view.hinghwa_login._authenticate", return_value=77)
    def test_original_password_and_existing_wechat_reach_same_profile(self, upstream):
        cache.clear()
        self.apply()
        identity = mini_program_identity(IDENTITY)[0]
        response = self.post_original()
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.json()["id"], identity.pk)
        self.assertEqual(token_user(response.json()["token"]), identity.user)
        upstream.assert_called_once_with("original", "synthetic-only")
        self.assertEqual(
            self.post_original(host=MINI_API, origin=None).json()["id"], identity.pk
        )
        self.assertNotIn("synthetic-only", response.content.decode())
        self.assertFalse(identity.user.has_usable_password())
        self.assertFalse(identity.user.is_staff)
        self.assertTrue(user_all(identity.user, private=True)["original_account"])
        self.assertNotIn("original_account", user_all(identity.user))
        self.assertNotIn("original_account", user_all(self.test_user, private=True))
        self.assertEqual(self.apply()["accounts_existing"], 1)

    @override_settings(**PREVIEW)
    @patch("user.view.hinghwa_login._authenticate", return_value=None)
    def test_original_activation_is_owned_idempotent_and_can_later_gain_wechat(
        self, upstream
    ):
        cache.clear()
        account = self.payload["accounts"][0]
        account.pop("openid")
        account["binding"] = "unbound"
        self.apply()
        alias = LegacyImportRecord.objects.get(source_system=SYSTEM)
        user = User.objects.get(pk=alias.target_id)
        self.assertFalse(user.is_active)
        for value in (None, 2, 78):
            upstream.return_value = value
            self.assertEqual(self.post_original().status_code, 401)
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertIsNone(user.last_login)
        upstream.return_value = 77
        for _ in range(2):
            self.assertEqual(self.post_original().json()["id"], user.pk)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.last_login)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user_all(user, private=True)["wechat"])
        self.assertNotIn(
            "synthetic-only", str(LegacyImportRecord.objects.get(pk=alias.pk).metadata)
        )
        self.assertEqual(self.apply()["accounts_existing"], 1)
        self.audio.refresh_from_db()
        self.assertEqual(self.audio.recorder_id, user.pk)
        account.update(binding="wechat", openid=IDENTITY)
        self.assertEqual(self.run_import()["accounts_activation_required"], 1)
        expected = self.run_import("--activate-locked")
        self.run_import("--activate-locked", "--apply", "--expect", expected["sha256"])
        self.assertEqual(mini_program_identity(IDENTITY)[0].pk, user.pk)
        self.assertEqual(self.apply()["accounts_existing"], 1)

    @override_settings(**PREVIEW)
    @patch("user.view.hinghwa_login._authenticate", return_value=77)
    def test_no_password_reactivation_of_blocked_or_elevated_accounts(self, upstream):
        cache.clear()
        self.apply()
        alias = LegacyImportRecord.objects.get(source_system=SYSTEM)
        owner = User.objects.filter(pk=alias.target_id)
        for values in (
            {"is_active": False},
            {"is_active": True, "is_staff": True},
            {"is_staff": False, "is_superuser": True},
        ):
            owner.update(**values)
            self.assertEqual(self.post_original().status_code, 401)
        owner.update(is_superuser=False)
        with self.settings(APP_ID=NEXT_APP):
            self.assertEqual(self.post_original().status_code, 401)
        alias.metadata["disabled"] = True
        alias.save()
        self.assertEqual(self.post_original().status_code, 401)
        self.assertIsNone(owner.get().last_login)

    @override_settings(**PREVIEW)
    @patch("user.view.hinghwa_login._authenticate")
    def test_original_login_only_by_explicit_request_from_test_clients(self, upstream):
        cache.clear()
        endpoint = ORIGINAL + "/availability"
        self.assertEqual(
            self.client.get(
                endpoint, HTTP_HOST=WEB_API, HTTP_ORIGIN=ORIGIN, secure=True
            ).json(),
            {"enabled": True},
        )
        self.assertFalse(
            self.client.get(
                endpoint,
                HTTP_HOST=WEB_API,
                HTTP_ORIGIN="https://else.invalid",
                secure=True,
            ).json()["enabled"]
        )
        for conditions in (
            {"HINGHWA_ORIGINAL_LOGIN": False},
            {"PUBLIC_BACKEND_URL": "https://api.example.invalid"},
            {"DEBUG": True},
        ):
            with self.settings(**conditions):
                self.assertEqual(self.post_original().status_code, 404)
        self.assertEqual(self.post_original(origin=None).status_code, 404)
        self.assertEqual(self.post_original(secure=False).status_code, 404)
        self.assertEqual(
            self.post_original(
                host=MINI_API, origin="https://else.invalid"
            ).status_code,
            404,
        )
        for bad in (
            {},
            {"username": "old", "password": ""},
            {"password": "a", "username": 4},
            {"username": "original", "password": "a", "id": 77},
        ):
            self.assertEqual(self.post_original(fields=bad).status_code, 400)
        upstream.assert_not_called()

    @override_settings(**PREVIEW)
    @patch("user.view.hinghwa_login._authenticate", return_value=77)
    def test_owner_unbinding_wechat_keeps_original_account_and_stops_reimport(
        self, upstream
    ):
        cache.clear()
        self.apply()
        info = mini_program_identity(IDENTITY)[0]
        info.user.email = "claimed@example.invalid"
        info.user.save(update_fields=["email"])
        response = self.client.delete(
            f"/users/{info.pk}/wechat",
            HTTP_HOST=WEB_API,
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {generate_token(info.user)}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mini_program_identity(IDENTITY), (None, False))
        self.assertEqual(self.apply()["account_conflicts"], 1)
        self.assertEqual(self.post_original().json()["id"], info.pk)
        self.assertFalse(user_all(info.user, private=True)["wechat"])

    @override_settings(**PREVIEW)
    @patch("user.view.hinghwa_login.time", autospec=True)
    @patch("user.view.hinghwa_login._authenticate", return_value=None)
    def test_original_login_limits_retries_without_creating_a_local_user(
        self, upstream, clock
    ):
        clock.time.return_value = 240
        cache.clear()
        initial = User.objects.count()
        for _ in range(6):
            self.assertEqual(self.post_original().status_code, 401)
        self.assertEqual(self.post_original().status_code, 429)
        self.assertEqual(upstream.call_count, 6)
        self.assertEqual(User.objects.count(), initial)
        cache.clear()

    def test_preview_then_apply_preserves_other_owners_and_evidence(self):
        preview = self.run_import()
        self.assertEqual(preview["accounts_created"], 1)
        self.assertEqual(preview["contributions_to_link"], 3)
        self.assertEqual(preview["contribution_owner_conflicts"], 2)
        self.assertEqual(preview["contributions_unavailable"], 2)
        self.assertFalse(
            LegacyImportRecord.objects.filter(source_system=SYSTEM).exists()
        )
        with self.assertRaisesMessage(CommandError, "已变化"):
            self.run_import("--apply", "--expect", "f" * 64)
        self.run_import("--apply", "--expect", preview["sha256"])
        binding = LegacyImportRecord.objects.get(source_system=SYSTEM)
        self.assertEqual(binding.fingerprint, digest(APP, IDENTITY))
        info = UserInfo.objects.select_related("user").get(pk=binding.target_id)
        self.assertEqual(info.nickname, "公开昵称")
        self.assertEqual(info.wechat, "")
        self.assertFalse(info.user.has_usable_password())
        self.assertFalse(info.user.is_staff)
        self.assertNotIn("wechat", user_all(info.user))
        self.assertTrue(user_all(info.user, private=True)["wechat"])
        for obj, field, expected_owner in [
            (self.word, "created_by_id", info.pk),
            (self.book_word, "created_by_id", self.book.pk),
            (self.existing_word, "created_by_id", self.test_user.pk),
            (self.no_evidence_word, "created_by_id", self.anon.pk),
            (self.audio, "recorder_id", info.pk),
            (self.private_audio, "recorder_id", self.anon.pk),
            (self.article, "author_id", info.pk),
        ]:
            obj.refresh_from_db()
            self.assertEqual(getattr(obj, field), expected_owner)
        self.assertEqual(
            EvidenceRecord.objects.filter(contributor=self.anon).count(), 5
        )
        again = self.apply()
        self.assertEqual(again["accounts_existing"], 1)
        self.assertEqual(again["contributions_existing"], 3)
        self.assertEqual(
            LegacyImportRecord.objects.filter(source_system=SYSTEM).count(), 1
        )

    def test_strict_projection_and_test_scope(self):
        with patch.dict(
            os.environ, BOX_STATION_ENV="production"
        ), self.assertRaisesMessage(CommandError, "仅允许"):
            self.run_import()
        self.payload["source_app_id"] = NEXT_APP
        with self.assertRaisesMessage(CommandError, "同一微信应用"):
            self.run_import()
        self.payload["source_app_id"] = APP
        self.payload["accounts"][0]["password"] = "synthetic-hash"
        with self.assertRaisesMessage(CommandError, "不允许"):
            self.run_import()
        self.path.chmod(0o644)
        with self.assertRaisesMessage(CommandError, "0600"):
            call_command(
                "import_hinghwa_test_identities", "--projection", str(self.path)
            )
        self.assertFalse(
            LegacyImportRecord.objects.filter(source_system=SYSTEM).exists()
        )

    def test_mini_login_bridge_and_unbind_respect_app_id(self):
        self.apply()
        info, imported = mini_program_identity(IDENTITY)
        self.assertTrue(imported)
        with patch.object(OpenId, "get_openid", return_value=IDENTITY):
            response = self.client.post(
                "/users/wechat", {"jscode": "wx-code"}, content_type="application/json"
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["id"], info.pk)
            with override_settings(APP_ID=NEXT_APP):
                response = self.client.post(
                    "/users/wechat",
                    {"jscode": "wx-code"},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 404)
        attempt = self.confirm_bridge()
        self.assertEqual(self.redeem(attempt).json()["id"], info.pk)
        attempt = self.confirm_bridge()
        with override_settings(APP_ID=NEXT_APP):
            self.assertEqual(self.redeem(attempt).status_code, 410)
        info.user.email = "claimed@example.invalid"
        info.user.save(update_fields=["email"])
        response = self.client.delete(
            f"/users/{info.pk}/wechat",
            HTTP_AUTHORIZATION=f"Bearer {generate_token(info.user)}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mini_program_identity(IDENTITY), (None, False))
        self.assertEqual(self.apply()["account_conflicts"], 1)

    def confirm_bridge(self):
        with (
            patch("user.view.wechat_bridge.launch_url", return_value=LAUNCH_URL),
            patch("user.view.wechat_bridge.mini_program_code", return_value=QR_IMAGE),
            patch.object(OpenId, "get_openid", return_value=IDENTITY),
        ):
            response = self.client.post(
                BASE_URL + "start", {"channel": "app"}, content_type="application/json"
            )
            self.assertEqual(response.status_code, 201, response.content)
            attempt = response.json()
            confirmation = self.client.post(
                BASE_URL + "confirm",
                {"request_id": attempt["request_id"], "jscode": "wx-code"},
                content_type="application/json",
            )
            self.assertEqual(confirmation.status_code, 200, confirmation.content)
        return attempt

    def redeem(self, attempt):
        return self.client.post(
            BASE_URL + "exchange",
            {
                "request_id": attempt["request_id"],
                "exchange_key": attempt["exchange_key"],
            },
            content_type="application/json",
        )

    def test_native_existing_account_is_kept_and_staff_collision_skipped(self):
        info = self.test_user.user_info
        info.wechat = IDENTITY
        info.save(update_fields=["wechat"])
        self.test_user.is_staff = True
        self.test_user.save(update_fields=["is_staff"])
        self.assertEqual(self.run_import()["account_conflicts"], 1)
        self.test_user.is_staff = False
        self.test_user.save(update_fields=["is_staff"])
        old_attempt = self.confirm_bridge()
        self.assertEqual(self.apply()["accounts_linked"], 1)
        self.assertEqual(self.redeem(old_attempt).status_code, 410)
        self.assertEqual(self.redeem(self.confirm_bridge()).json()["id"], info.pk)
        self.assertEqual(mini_program_identity(IDENTITY), (info, True))
        info.refresh_from_db()
        self.assertEqual(info.nickname, "现有测试资料")
        self.assertEqual(info.wechat, IDENTITY)

    def test_locked_archive_requires_separate_same_app_activation_and_preserves_owner(
        self,
    ):
        account = self.payload["accounts"][0]
        account.pop("openid")
        account["binding"] = "unbound"
        self.assertEqual(self.apply()["accounts_created_locked"], 1)
        self.assertEqual(self.apply()["accounts_existing_locked"], 1)
        binding = LegacyImportRecord.objects.get(source_system=SYSTEM)
        owner_id = binding.target_id
        self.assertTrue(binding.metadata["locked"])
        self.assertEqual(binding.metadata["binding"], "unbound")
        self.assertEqual(binding.fingerprint, "")
        user = User.objects.get(pk=owner_id)
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.user_info.wechat, "")
        self.assertFalse(user_all(user, private=True)["wechat"])
        self.audio.refresh_from_db()
        self.assertEqual(self.audio.recorder_id, owner_id)
        self.assertEqual(mini_program_identity(IDENTITY), (None, False))
        with self.assertRaisesMessage(CommandError, "单一同源"):
            self.run_import("--activate-locked")
        account.update(binding="wechat", openid=IDENTITY)
        self.assertEqual(self.run_import()["accounts_activation_required"], 1)
        existing = self.test_user.user_info
        existing.wechat = IDENTITY
        existing.save(update_fields=["wechat"])
        with self.assertRaisesMessage(CommandError, "现有绑定冲突"):
            self.run_import("--activate-locked")
        existing.wechat = ""
        existing.save(update_fields=["wechat"])
        expected = self.run_import("--activate-locked")
        self.assertEqual(expected["accounts_activated"], 1)
        self.assertEqual(expected["contributions_existing"], 3)
        with self.assertRaisesMessage(CommandError, "已变化"):
            self.run_import("--apply", "--expect", expected["sha256"])
        self.run_import("--activate-locked", "--apply", "--expect", expected["sha256"])
        binding.refresh_from_db()
        user.refresh_from_db()
        self.assertEqual(binding.target_id, owner_id)
        self.assertEqual(binding.fingerprint, digest(APP, IDENTITY))
        self.assertTrue(user.is_active)
        self.assertEqual(mini_program_identity(IDENTITY), (user.user_info, True))
        self.assertEqual(self.run_import("--activate-locked")["accounts_existing"], 1)
        self.audio.refresh_from_db()
        self.assertEqual(self.audio.recorder_id, owner_id)
        token = generate_token(user)
        self.assertEqual(token_user(token), user)
        user.is_active = False
        user.save(update_fields=["is_active"])
        with self.assertRaisesMessage(CommandError, "现有绑定冲突"):
            self.run_import("--activate-locked")
        with self.assertRaises(InvalidTokenException):
            token_user(token)
        self.assertEqual(token_check(token), 0)
        request = RequestFactory().get(
            "/", headers={"Authorization": f"Bearer {token}"}
        )
        self.assertTrue(get_request_user(request).is_anonymous)

    def test_deactivated_native_web_credential_is_rejected_at_login(self):
        info = self.test_user.user_info
        info.wechat = IDENTITY
        info.save(update_fields=["wechat"])
        self.test_user.is_active = False
        self.test_user.save(update_fields=["is_active"])
        with patch.object(WechatWebAuth, "get_openid", return_value=IDENTITY):
            response = self.client.post(
                "/users/wechat/web",
                {"code": "synthetic"},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("token", response.json())

    def test_mini_registration_rechecks_alias_written_after_preflight(self):
        validate = UserFormByWechat.is_valid

        def validate_after_import(form):
            self.apply()
            return validate(form)

        with (
            patch.object(OpenId, "get_openid", return_value=IDENTITY),
            patch.object(
                UserFormByWechat,
                "is_valid",
                autospec=True,
                side_effect=validate_after_import,
            ),
        ):
            response = self.client.post(
                "/users/wechat/register",
                {"jscode": "synthetic", "username": "conflicting-registration"},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(
            User.objects.filter(username="conflicting-registration").exists()
        )
        self.assertFalse(UserInfo.objects.filter(wechat=IDENTITY).exists())
        self.assertTrue(mini_program_identity(IDENTITY)[1])

    def test_direct_binding_rechecks_alias_written_before_its_transaction(self):
        atomic = transaction.atomic
        imported = False

        def begin_after_import(*args, **kwargs):
            nonlocal imported
            if not imported:
                imported = True
                self.apply()
            return atomic(*args, **kwargs)

        with patch.object(transaction, "atomic", side_effect=begin_after_import):
            conflict = bind_verified_wechat(self.test_user, IDENTITY)
        self.assertEqual(conflict, "该微信已绑定其他账号")
        self.assertFalse(UserInfo.objects.filter(wechat=IDENTITY).exists())
        self.assertTrue(mini_program_identity(IDENTITY)[1])
