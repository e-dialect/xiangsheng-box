from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import IntegrityError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from audit.models import ObjectChangeLog
from guantou.models import Collection, Entry, EntryBookmark
from user.models import PhoneChallenge, SmsWindow, UserInfo
from user.tokens import generate_token, token_user

PHONE = "13800000000"
JSON = "application/json"
settings = override_settings(
    PHONE_CODE_DEMO_MODE=True,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)


class PhoneFixture:
    def setUp(self):
        self.old = User.objects.create_user(
            username="prior", password="previous-secret", email="prior@example.invalid"
        )
        self.profile = UserInfo.objects.create(
            user=self.old,
            telephone=PHONE,
            nickname="private-old",
            wechat="private-wechat",
            xhs="private-xhs",
            qq="private-qq",
            points_sum=99,
        )

    def issue(self, user=None):
        SmsWindow.objects.update(resets_at=timezone.now())
        data = {"phone": PHONE}
        headers = {}
        if user:
            data["purpose"] = "bind"
            headers["HTTP_AUTHORIZATION"] = f"Bearer {generate_token(user)}"
        result = self.client.post(
            "/users/phone-code", data, content_type=JSON, **headers
        )
        self.assertEqual(result.status_code, 200)
        return result.json()["demo_code"]

    def verify(self):
        result = self.client.post(
            "/login/phone", {"phone": PHONE, "code": self.issue()}, content_type=JSON
        )
        self.assertEqual(set(result.json()), {"ticket", "step"})
        self.assertEqual(result.json()["step"], "choose")
        self.assertIn("no-store", result["Cache-Control"])
        return result.json()["ticket"]

    def decide(self, ticket, **options):
        body = {
            "phone": PHONE,
            "ticket": ticket,
            "action": "renew",
            "confirmed": True,
            "password": "replacement-secret",
            **options,
        }
        return Client().post("/login/phone", body, content_type=JSON)


@settings
class PhoneIdentityTests(PhoneFixture, TestCase):
    def test_create_and_renew_hide_generated_login_from_other_users(self):
        self.profile.telephone = ""
        self.profile.save(update_fields=["telephone"])
        viewer = User.objects.create_user(username="other-viewer")
        UserInfo.objects.create(user=viewer)
        auth = {"HTTP_AUTHORIZATION": "Bearer " + generate_token(viewer)}
        handles = {}
        for action in ("create", "renew"):
            with self.subTest(action=action):
                proof = self.client.post(
                    "/login/phone",
                    {"phone": PHONE, "code": self.issue()},
                    content_type=JSON,
                ).json()
                self.assertEqual(
                    proof["step"], "create" if action == "create" else "choose"
                )
                result = self.decide(proof["ticket"], action=action)
                self.assertEqual(result.status_code, 200)
                user = token_user(result.json()["token"])
                profile = self.client.get(f"/users/{user.pk}", **auth)
                self.assertEqual(profile.status_code, 200)
                self.assertNotIn(user.username, str(profile.json()))
                query = self.client.get(
                    "/users", {"search": user.username[:10]}, **auth
                )
                self.assertEqual(query.json()["users"], [])
                self.assertRegex(user.username, r"^phone_[0-9a-f]{32}$")
                own = self.client.get(
                    f"/users/{user.pk}",
                    HTTP_AUTHORIZATION="Bearer " + result.json()["token"],
                )
                handles[user.pk] = own.json()["user"]["username"]
                self.assertEqual(handles[user.pk], user.username)

        self.assertEqual(len(handles), 2)
        for pk, handle in handles.items():
            restored = Client().post(
                "/login",
                {"username": handle, "password": "replacement-secret"},
                content_type=JSON,
            )
            self.assertEqual(restored.status_code, 200)
            self.assertEqual(token_user(restored.json()["token"]).pk, pk)

    def test_renew_keeps_old_identity_content_and_credentials_separate(self):
        entry = Entry.objects.create(created_by=self.old, visibility=False)
        EntryBookmark.objects.create(user=self.old, entry=entry)
        Collection.objects.create(owner=self.old, title="private-list")
        ticket = self.verify()
        for invalid in [False, 1, "true"]:
            self.assertEqual(self.decide(ticket, confirmed=invalid).status_code, 400)
        self.assertEqual(self.decide(ticket, phone="13900000000").status_code, 409)
        self.assertEqual(self.decide(ticket, password="bad").status_code, 400)
        result = self.decide(ticket)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["is_new"])
        new = token_user(result.json()["token"])
        self.assertNotEqual(new.pk, self.old.pk)
        self.assertEqual(new.user_info.telephone, PHONE)
        self.assertTrue(new.user_info.phone_verified_at)
        self.assertFalse(
            new.user_info.wechat
            or new.user_info.xhs
            or new.user_info.qq
            or new.email
            or new.user_info.points_sum
        )
        self.assertFalse(new.entry_bookmarks.exists() or new.collections.exists())
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.telephone, "")
        self.assertEqual(self.profile.xhs, "private-xhs")
        self.assertEqual(self.profile.wechat, "private-wechat")
        self.assertEqual(self.old.entry_bookmarks.get().entry.created_by, self.old)
        self.assertEqual(self.old.collections.get().title, "private-list")
        restored = self.client.post(
            "/login",
            {"username": "prior", "password": "previous-secret"},
            content_type=JSON,
        )
        self.assertEqual(token_user(restored.json()["token"]), self.old)
        self.assertEqual(self.decide(ticket).status_code, 409)
        records = list(
            ObjectChangeLog.objects.filter(actor_user=new).values(
                "object_id", "before", "after", "object_label"
            )
        )
        self.assertEqual(
            {x["after"]["event"] for x in records}, {"phone_released", "phone_renewed"}
        )
        for private in [
            PHONE,
            ticket,
            "private-",
            "previous-secret",
            "replacement-secret",
        ]:
            self.assertNotIn(private, str(records))

    def test_renewal_isolates_claimed_history_drafts_and_withdrawn_receipt(self):
        from urllib.parse import urlsplit
        from files.recording_media import media_url
        from guantou.models import Dialect, Recording, RecordingMedia

        owner = Client(HTTP_AUTHORIZATION=f"Bearer {generate_token(self.old)}")
        visit = self.client.post("/visitor-sessions/").json()
        self.client.get(
            "/recordings/",
            HTTP_X_VISITOR_ID=visit["visitor_id"],
            HTTP_X_VISITOR_PROOF=visit["proof"],
        )
        claim = "/visitor-sessions/claim/"
        self.assertEqual(owner.post(claim, visit, content_type=JSON).status_code, 200)
        dialect = Dialect.objects.create(code="r2", name="合成地区")
        media = RecordingMedia.objects.create(
            owner=self.old, content=b"fixture", duration_ms=300
        )
        audio = media_url(media.pk)
        draft = owner.post(
            "/recordings/",
            {
                "audio_url": audio,
                "usage_dialect_id": dialect.pk,
                "original_gloss": "合成回执",
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
            },
            content_type=JSON,
        )
        self.assertEqual(draft.status_code, 201, draft.content)
        pk = draft.json()["id"]
        detail = f"/recordings/{pk}/"
        Recording.objects.filter(pk=pk).update(
            status=Recording.Status.PUBLISHED, visibility=True
        )
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(owner.post(detail + "withdraw/").status_code, 200)
        private = Recording.objects.create(
            recorder=self.old,
            usage_dialect=dialect,
            status=Recording.Status.DRAFT,
            visibility=False,
        )
        draft_path = f"/recordings/{private.pk}/"

        ticket = self.verify()
        self.assertEqual(self.decide(ticket, confirmed=False).status_code, 400)
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)
        self.assertFalse(
            ObjectChangeLog.objects.filter(after__event="phone_released").exists()
        )
        result = self.decide(ticket).json()
        self.assertNotEqual(result["id"], self.old.pk)
        new = Client(HTTP_AUTHORIZATION="Bearer " + result["token"])
        self.assertEqual(new.get("/activity/me/").json()["visits"], [])
        self.assertEqual(new.post(claim, visit, content_type=JSON).status_code, 409)
        for reader in [new, self.client]:
            for path in (detail, draft_path, urlsplit(audio).path):
                self.assertEqual(reader.get(path).status_code, 404, path)
        restored = self.client.post(
            "/login",
            {"username": "prior", "password": "previous-secret"},
            content_type=JSON,
        ).json()
        original = Client(HTTP_AUTHORIZATION="Bearer " + restored["token"])
        self.assertEqual(restored["id"], self.old.pk)
        self.assertEqual(len(original.get("/activity/me/").json()["visits"]), 1)
        self.assertEqual(original.get(draft_path).json()["status"], "draft")
        receipt = original.get(detail).json()
        self.assertEqual(receipt["status"], "withdrawn")
        self.assertEqual(receipt["review_reason"], "投稿人已撤回")
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_profile_can_echo_an_unchanged_legacy_phone_but_never_edit_it(self):
        stored = "138 0000-0000"
        self.profile.telephone = stored
        self.profile.save(update_fields=["telephone"])
        auth = {"HTTP_AUTHORIZATION": f"Bearer {generate_token(self.old)}"}

        def edit(phone, nickname):
            return self.client.put(
                f"/users/{self.old.pk}",
                {"user": {"nickname": nickname, "telephone": phone}},
                content_type=JSON,
                **auth,
            )

        self.assertEqual(edit(stored, "保留号码").status_code, 200)
        self.assertEqual(edit("13900000000", "禁止换绑").status_code, 400)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.nickname, "保留号码")
        self.assertEqual(self.profile.telephone, stored)
        self.assertIsNone(self.profile.phone_verified_at)

    def test_normalization_and_ambiguous_historical_number(self):
        for bad in ["+8613800000000", "１３８００００００００", "1380000000x"]:
            self.assertEqual(
                self.client.post(
                    "/users/phone-code", {"phone": bad}, content_type=JSON
                ).status_code,
                400,
            )
        formatted = "138 0000-0000"
        self.assertEqual(
            self.decide(
                self.verify(),
                phone=formatted,
                action="login",
                password="previous-secret",
            ).json()["id"],
            self.old.pk,
        )
        self.profile.telephone = formatted
        self.profile.save()
        response = self.client.post(
            "/login/phone", {"phone": PHONE, "code": self.issue()}, content_type=JSON
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(UserInfo.objects.get(telephone=formatted).user, self.old)
        other = User.objects.create_user("other")
        UserInfo.objects.create(user=other)
        bound = self.client.put(
            f"/users/{other.pk}",
            {"user": {"telephone": PHONE, "phone_code": self.issue(other)}},
            content_type=JSON,
            HTTP_AUTHORIZATION=f"Bearer {generate_token(other)}",
        )
        self.assertEqual(bound.status_code, 409)
        self.assertFalse(UserInfo.objects.filter(telephone=PHONE).exists())
        self.assertEqual(User.objects.count(), 2)

    def test_wrong_password_spends_ticket_without_login_or_renew(self):
        ticket = self.verify()
        response = self.decide(ticket, action="login")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            set(response.json()), {"code", "message", "data", "request_id"}
        )
        self.assertEqual(response.json()["data"], {})
        self.assertEqual(self.decide(ticket).status_code, 409)
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)

    def test_no_phone_enumeration_before_proof(self):
        for url in ["/login/phone", "/users/phone"]:
            for phone in (PHONE, "13900000000"):
                response = self.client.post(
                    url, {"phone": phone, "code": "999999"}, content_type=JSON
                )
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["message"], "手机号或验证码错误")
                self.assertEqual(response.json()["data"], {})

    def test_reject_unexpected_creation_and_stale_or_expired_choice(self):
        self.assertEqual(self.decide(self.verify(), action="create").status_code, 409)
        ticket = self.verify()
        self.issue()
        self.assertEqual(self.decide(ticket).status_code, 409)
        ticket = self.verify()
        PhoneChallenge.objects.update(expires_at=timezone.now())
        self.assertEqual(self.decide(ticket).status_code, 409)
        ticket = self.verify()
        self.old.set_password("rotated")
        self.old.save()
        self.assertEqual(self.decide(ticket).status_code, 409)
        ticket = self.verify()
        self.profile.telephone = ""
        self.profile.save()
        other = User.objects.create_user("someone", password="other-password")
        UserInfo.objects.create(user=other, telephone=PHONE)
        self.assertEqual(self.decide(ticket).status_code, 409)
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, other)

    def test_passwordless_or_protected_owner_is_never_displaced(self):
        for flag in ("is_active", "is_superuser", "is_staff", "password"):
            with self.subTest(flag=flag):
                self.old.is_active = flag != "is_active"
                self.old.is_superuser = flag == "is_superuser"
                self.old.is_staff = flag == "is_staff"
                if flag == "password":
                    self.old.set_unusable_password()
                self.old.save()
                self.assertEqual(self.decide(self.verify()).status_code, 403)
                self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)
                self.assertEqual(User.objects.count(), 1)

    def test_logged_in_passwordless_owner_can_add_a_recovery_credential(self):
        self.old.set_unusable_password()
        self.old.save()
        self.assertEqual(self.decide(self.verify()).status_code, 403)
        response = self.client.put(
            f"/users/{self.old.pk}/password",
            {"newpassword": "independent-secret"},
            content_type=JSON,
            HTTP_AUTHORIZATION=f"Bearer {generate_token(self.old)}",
        )
        self.assertEqual(response.status_code, 200)
        restored = self.decide(
            self.verify(), action="login", password="independent-secret"
        )
        self.assertEqual(token_user(restored.json()["token"]), self.old)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.phone_verified_at)

    def test_withdrawn_managed_role_stays_protected(self):
        with patch("user.preview_staff.is_managed_staff", return_value=True):
            self.assertEqual(self.decide(self.verify()).status_code, 403)
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)

    def test_transaction_rolls_back_on_audit_error(self):
        ticket = self.verify()
        with patch("user.phone_identity.record_binding", side_effect=IntegrityError):
            self.assertEqual(self.decide(ticket).status_code, 409)
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(self.decide(ticket).status_code, 200)

    def test_profile_binding_is_person_and_purpose_scoped_and_never_replaces(self):
        def bind(person, code):
            return self.client.put(
                f"/users/{person.pk}",
                {"user": {"telephone": PHONE, "phone_code": code}},
                content_type=JSON,
                HTTP_AUTHORIZATION=f"Bearer {generate_token(person)}",
            )

        other = User.objects.create_user("other", password="secret")
        UserInfo.objects.create(user=other)
        self.assertEqual(bind(other, self.issue()).status_code, 400)
        self.assertEqual(bind(other, self.issue(other)).status_code, 409)
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)
        self.profile.telephone = ""
        self.profile.save()
        stale_code = self.issue(other)
        UserInfo.objects.filter(user=other).update(
            telephone="13900000000", updated_at=timezone.now()
        )
        self.assertEqual(bind(other, stale_code).status_code, 400)
        self.assertEqual(UserInfo.objects.get(user=other).telephone, "13900000000")
        code = self.issue(other)
        self.assertEqual(bind(self.old, code).status_code, 400)
        self.assertEqual(
            self.client.post(
                "/login/phone", {"phone": PHONE, "code": code}, content_type=JSON
            ).status_code,
            401,
        )
        result = bind(other, code)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["user"]["telephone"], PHONE)
        self.assertTrue(UserInfo.objects.get(telephone=PHONE).phone_verified_at)
        self.assertEqual(bind(self.old, code).status_code, 400)


@settings
class PhoneRaceTests(PhoneFixture, TransactionTestCase):
    def test_duplicate_profile_submission_changes_binding_once(self):
        self.profile.telephone = ""
        self.profile.save()
        code = self.issue(self.old)
        token = generate_token(self.old)
        start = Barrier(2)

        def submit(_):
            try:
                start.wait(timeout=5)
                return (
                    Client()
                    .put(
                        f"/users/{self.old.pk}",
                        {"user": {"telephone": PHONE, "phone_code": code}},
                        content_type=JSON,
                        HTTP_AUTHORIZATION=f"Bearer {token}",
                    )
                    .status_code
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = sorted(workers.map(submit, range(2)))
        self.assertIn(results, ([200, 400], [200, 409]))
        self.assertEqual(
            ObjectChangeLog.objects.filter(after__event="phone_bound").count(), 1
        )
        self.assertEqual(UserInfo.objects.get(telephone=PHONE).user, self.old)

    def test_two_renewals_have_exactly_one_winner(self):
        ticket = self.verify()
        start = Barrier(2)

        def submit(_):
            try:
                start.wait(timeout=5)
                return self.decide(ticket).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(submit, range(2))), [200, 409])
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(UserInfo.objects.filter(telephone=PHONE).count(), 1)
        self.assertEqual(
            ObjectChangeLog.objects.filter(after__event="phone_renewed").count(), 1
        )
