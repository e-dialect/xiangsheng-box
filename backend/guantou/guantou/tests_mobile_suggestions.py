from django.contrib.auth.models import User
from django.test import override_settings
from inbox.models import Notification
from lexicon.models import RegisterSuggestion
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase
from siteconfig.models import ProductProfile, StationRule

from .models import (
    CurationAction,
    CuratorGrant,
    Dialect,
    Entry,
    EntrySuggestion,
    EntryWriting,
    PronunciationVariant,
)
from .orthography import shared_form
from .pronunciation_register import reading_register_annotations


class MobileSuggestionTests(APITestCase):
    def setUp(self):
        self.reader = User.objects.create_user("mobile-reader")
        self.reviewer = User.objects.create_user("mobile-reviewer")
        self.root = Dialect.objects.create(name="测试片", code="mobile")
        self.point = Dialect.objects.create(
            name="测试点", code="point", parent=self.root
        )
        self.other = Dialect.objects.create(name="另一片", code="elsewhere")
        CuratorGrant.objects.create(
            user=self.reviewer, role=CuratorGrant.Role.REGIONAL, dialect=self.root
        )
        self.entry = Entry.objects.create(
            summary="走路", usage_dialect=self.point, status="reviewed"
        )
        self.primary = EntryWriting.objects.create(
            entry=self.entry,
            writing=shared_form("行路"),
            relation_type="primary",
            status="reviewed",
        )
        self.path = f"/entries/{self.entry.pk}/suggestions/"
        self.payload = {
            "dialect_id": self.point.pk,
            "field": "summary",
            "entry_version": self.entry.updated_at.isoformat(),
            "original_value": "走路",
            "proposed_value": "步行",
            "source": "本人日常用语",
            "explanation": "补充释义",
        }
        self.client.force_authenticate(self.reader)
        self.mobile = APIClient()
        self.mobile.force_authenticate(self.reviewer)

    def submit(self, **changes):
        result = self.client.post(self.path, {**self.payload, **changes}, format="json")
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(result.data["status"], "pending")
        return result.data["id"]

    def queue(self, kind):
        result = self.mobile.get("/curation/suggestions/", {"kind": kind})
        self.assertEqual(result.status_code, 200, result.content)
        return [item["id"] for item in result.data["results"]]

    def review(self, pk, kind="entry", status="accepted", reason="核对意见"):
        return self.mobile.post(
            f"/curation/suggestions/{kind}/{pk}/",
            {"status": status, "reason": reason},
            format="json",
        )

    def assert_receipt(self, status):
        action = CurationAction.objects.get(actor=self.reviewer)
        self.assertNotIn("核对意见", action.reason)
        self.assertEqual(action.after_snapshot["suggestion_status"], status)
        notice = Notification.objects.get(verb="curation.review")
        self.assertFalse(notice.public)
        self.assertEqual(notice.recipient, self.reader)
        self.assertEqual(notice.metadata["status"], status)
        self.assertEqual(notice.metadata["reason"], "核对意见")

    @override_settings(
        BOX_STATION_HOSTS={"testserver": "local"},
        BOX_STATION_ROOTS={"local": "mobile"},
    )
    def test_local_station_guards_dialect_and_ancestor_switch(self):
        self.assertIn(
            self.client.post(
                self.path, {**self.payload, "dialect_id": self.other.pk}, format="json"
            ).status_code,
            (400, 403, 404),
        )
        profile, _ = ProductProfile.objects.get_or_create(key="local")
        rule = StationRule.objects.create(
            profile=profile,
            dialect=self.root,
            platform="h5",
            action="correction",
            enabled=False,
        )
        self.assertEqual(
            self.client.post(self.path, self.payload, format="json").status_code, 403
        )
        self.assertFalse(EntrySuggestion.objects.exists())
        rule.delete()
        self.submit()

    def test_private_receipt_duplicate_and_single_review(self):
        self.assertIn(APIClient().get(self.path).status_code, (401, 403))
        pk = self.submit()
        self.assertEqual(
            self.client.post(self.path, self.payload, format="json").status_code, 400
        )
        self.assertEqual(self.queue("entry"), [pk])
        self.assertIn(
            self.client.post(
                f"/curation/suggestions/entry/{pk}/",
                {"status": "accepted", "reason": "尝试自审"},
                format="json",
            ).status_code,
            (403, 404),
        )
        self.assertEqual(self.review(pk, reason=" ").status_code, 400)
        self.assertEqual(self.review(pk).status_code, 200)
        self.assertEqual(self.review(pk).status_code, 409)
        self.assertEqual(self.queue("entry"), [])
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, "步行")
        self.assert_receipt("accepted")
        self.assertEqual(self.mobile.get(self.path).data["results"], [])
        receipt = self.client.get(self.path).data["results"][0]
        self.assertEqual(receipt["id"], pk)
        self.assertEqual(receipt["review_reason"], "核对意见")
        self.assertEqual(receipt["status"], "accepted")

    def test_summary_card_identifies_entry_using_current_visible_writing(self):
        self.submit()
        path = "/curation/suggestions/"

        def card():
            return self.mobile.get(path, {"kind": "entry"}).data["results"][0]

        self.assertEqual(card()["writing"], "行路")
        self.primary.writing = shared_form("走路")
        self.primary.save(update_fields=["writing"])
        self.assertEqual(card()["writing"], "走路")
        self.primary.is_current = False
        self.primary.save(update_fields=["is_current"])
        self.assertEqual(card()["writing"], "")
        self.assertNotIn("writing", self.client.get(self.path).data["results"][0])

    def test_region_must_cover_both_target_and_suggestion(self):
        pk = self.submit()
        EntrySuggestion.objects.filter(pk=pk).update(dialect=self.other)
        self.assertEqual(self.queue("entry"), [])
        self.assertIn(self.review(pk).status_code, (403, 404))
        EntrySuggestion.objects.filter(pk=pk).update(dialect=self.point)
        Entry.objects.filter(pk=self.entry.pk).update(usage_dialect=self.other)
        self.assertEqual(self.queue("entry"), [])
        self.assertIn(self.review(pk).status_code, (403, 404))
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_timestamp_change_blocks_acceptance_but_allows_return(self):
        pk = self.submit()
        self.entry.identity_note = "已核对词义"
        self.entry.save()
        self.assertEqual(self.review(pk).status_code, 409)
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.review(pk, status="returned").status_code, 200)
        self.assert_receipt("returned")
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, "走路")

    def test_writing_changed_without_advancing_entry_timestamp(self):
        pk = self.submit(field="writing", original_value="行路", proposed_value="行走")
        self.primary.writing = shared_form("走路")
        self.primary.save(update_fields=["writing"])
        self.assertEqual(self.review(pk).status_code, 409)
        self.assertEqual(EntrySuggestion.objects.get(pk=pk).status, "pending")

    def test_writing_acceptance_keeps_shared_spelling_intact(self):
        pk = self.submit(field="writing", original_value="行路", proposed_value="行走")
        old = self.primary.writing
        self.assertEqual(self.review(pk).status_code, 200)
        old.refresh_from_db()
        self.assertEqual(old.text, "行路")
        current = (
            self.entry.entry_writings.filter(is_current=True, relation_type="primary")
            .exclude(status="rejected")
            .get()
        )
        self.assertEqual(current.writing.text, "行走")
        self.assertEqual(current.status, "reviewed")

    def register_suggestion(self):
        self.variant = PronunciationVariant.objects.create(
            entry=self.entry, dialect=self.point, ipa="a33 b33", status="reviewed"
        )
        result = self.client.post(
            f"/pronunciation-variants/{self.variant.pk}/register-suggestions/",
            {
                "writing": "行路",
                "units": [
                    {"character": "行", "stratum": "colloquial"},
                    {"character": "路", "stratum": "literary"},
                ],
                "reason": "私人说明",
            },
            format="json",
        )
        self.assertEqual(result.status_code, 201, result.content)
        return result.data["id"]

    def test_regional_non_staff_can_review_register(self):
        pk = self.register_suggestion()
        self.assertEqual(self.queue("register"), [pk])
        self.assertEqual(self.review(pk, "register").status_code, 200)
        self.assertEqual(self.review(pk, "register").status_code, 409)
        self.assert_receipt("accepted")
        row = RegisterSuggestion.objects.get(pk=pk)
        self.assertEqual(row.reviewer, self.reviewer)
        public = reading_register_annotations([self.variant])[self.variant.pk]
        self.assertEqual(public["units"], row.units)
        self.assertNotIn("私人说明", str(public))

    def test_register_reading_snapshot_prevents_stale_acceptance(self):
        pk = self.register_suggestion()
        self.variant.ipa = "a33 c33"
        self.variant.save(update_fields=["ipa"])
        self.assertEqual(self.review(pk, "register").status_code, 409)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.review(pk, "register", "returned").status_code, 200)
        self.assert_receipt("returned")
        self.assertEqual(reading_register_annotations([self.variant]), {})

    def test_register_scope_cannot_be_bypassed_by_guessing_id(self):
        pk = self.register_suggestion()
        PronunciationVariant.objects.filter(pk=self.variant.pk).update(
            dialect=self.other
        )
        self.assertEqual(self.queue("register"), [])
        self.assertIn(self.review(pk, "register", "returned").status_code, (403, 404))
        self.assertEqual(RegisterSuggestion.objects.get(pk=pk).status, "pending")
        self.assertFalse(Notification.objects.exists())

    @override_settings(BOX_STATION_ROOTS={"local": "mobile"})
    def check_reassignment(self, field):
        from django.core.exceptions import PermissionDenied
        from django.test import Client
        from django.urls import reverse
        from .register_review import review_suggestion

        pk = self.register_suggestion()
        old = RegisterSuggestion.objects.get(pk=pk)
        writing = "行路"
        if field == "entry":
            writing = "步行"
            entry = Entry.objects.create(usage_dialect=self.point, status="reviewed")
            EntryWriting.objects.create(
                entry=entry,
                writing=shared_form(writing),
                relation_type="primary",
                status="reviewed",
            )
            self.variant.entry = entry
        else:
            self.variant.dialect = self.other
        self.variant.save(update_fields=[field])
        path = reverse("admin:lexicon_registersuggestion_changelist")
        admin = Client()
        decline = {"action": "decline", "_selected_action": [pk]}
        self.reviewer.is_staff = True
        self.reviewer.save(update_fields=["is_staff"])
        manager = User.objects.create_user("destination", is_staff=True)
        CuratorGrant.objects.create(
            user=manager, role="regional_curator", dialect=self.other
        )
        root = User.objects.create_superuser("global")
        for user, headers in (
            (self.reviewer, {}),
            (manager, {}),
            (root, {"HTTP_X_BOX_STATION": "local"}),
        ):
            admin.force_login(user)
            self.assertNotContains(admin.get(path, **headers), "私人说明")
            admin.post(path, decline, **headers)
            self.mobile.force_authenticate(user)
            self.assertEqual(self.queue("register"), [])
            for status in ("accepted", "returned"):
                self.assertEqual(self.review(pk, "register", status).status_code, 404)
            with self.assertRaises(PermissionDenied):
                review_suggestion(
                    pk,
                    user,
                    False,
                    scope={self.point.pk, self.other.pk} if headers else None,
                    allow_reassigned_return=True,
                )

        admin.force_login(root)
        self.assertContains(admin.get(path), "归属已变更，仅可选择不采纳")
        admin.post(path, {**decline, "action": "approve"})
        old.refresh_from_db()
        self.assertEqual(old.status, "pending")
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(reading_register_annotations([self.variant]), {})

        self.assertEqual(admin.post(path, decline).status_code, 302)
        admin.post(path, decline)
        old.refresh_from_db()
        self.assertEqual((old.status, old.reviewer_id), ("returned", root.pk))
        self.assertIsNotNone(old.reviewed_at)
        self.assertEqual(old.reason, "私人说明")
        action = CurationAction.objects.get()
        self.assertEqual(action.actor, root)
        self.assertEqual(action.target_id, self.variant.pk)
        for snapshot, status in (
            (action.before_snapshot, "pending"),
            (action.after_snapshot, "returned"),
        ):
            self.assertEqual(snapshot["status"], status)
            self.assertEqual(snapshot["suggestion_id"], pk)
            self.assertEqual(snapshot["dialect"]["id"], self.point.pk)
            self.assertEqual(snapshot["entry_id"], self.entry.pk)
            self.assertNotIn("私人说明", str(snapshot))
        notice = Notification.objects.get()
        self.assertFalse(notice.public)
        self.assertEqual(notice.recipient, self.reader)
        self.assertEqual(notice.metadata["target_id"], self.entry.pk)
        self.assertIn("已变更", notice.description)
        self.assertNotIn("私人说明", notice.description)
        url = f"/pronunciation-variants/{self.variant.pk}/register-suggestions/"
        payload = {
            "writing": writing,
            "units": [{"character": c, "stratum": "literary"} for c in writing],
            "reason": "新建议",
        }
        result = self.client.post(url, payload, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 400)
        new = RegisterSuggestion.objects.get(status="pending")
        self.assertEqual(new.author, self.reader)
        self.assertEqual(new.reading["entry_id"], self.variant.entry_id)
        self.assertEqual(new.reading["dialect_id"], self.variant.dialect_id)
        self.mobile.force_authenticate(manager if field == "dialect" else self.reviewer)
        self.assertEqual(self.queue("register"), [new.pk])
        self.assertNotContains(
            self.mobile.get("/curation/suggestions/?kind=register"), "私人说明"
        )
        self.assertEqual(self.review(new.pk, "register").status_code, 200)
        self.assertEqual(self.review(pk, "register").status_code, 404)

    def test_global_admin_can_only_return_reassigned_entry_suggestion(self):
        self.check_reassignment("entry")

    def test_global_admin_can_only_return_reassigned_dialect_suggestion(self):
        self.check_reassignment("dialect")

    def test_failed_reassignment_notice_rolls_back_private_decision(self):
        from unittest.mock import patch
        from .register_review import review_suggestion

        pk = self.register_suggestion()
        PronunciationVariant.objects.filter(pk=self.variant.pk).update(
            dialect=self.other
        )
        with patch.object(Notification.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                review_suggestion(
                    pk,
                    User.objects.create_superuser("global"),
                    False,
                    allow_reassigned_return=True,
                )
        self.assertEqual(RegisterSuggestion.objects.get(pk=pk).status, "pending")
        self.assertFalse(CurationAction.objects.exists())

    def test_peer_history_has_scope_and_status_without_reader_content(self):
        peer = User.objects.create_user("same-region")
        grant = CuratorGrant.objects.create(
            user=peer, role="regional_curator", dialect=self.root
        )
        viewer = APIClient()
        viewer.force_authenticate(peer)
        pk = self.submit()
        self.assertEqual(self.review(pk, status="returned").status_code, 200)
        suggestion = self.register_suggestion()
        self.assertEqual(self.review(suggestion, "register").status_code, 200)

        def history(entry_id):
            response = viewer.get("/curation/actions/", {"entry_id": entry_id})
            self.assertEqual(response.status_code, 200)
            return response.json()["results"]

        actions = history(self.entry.pk)
        self.assertEqual(len(actions), 2)
        for item in actions:
            scope = (
                "dialect" if item["target_type"] == "pronunciation" else "usage_dialect"
            )
            for name in ("before_snapshot", "after_snapshot"):
                row = item[name]
                self.assertEqual(row[scope], {"id": self.point.pk})
                self.assertEqual(row["entry_id"], self.entry.pk)
                self.assertEqual(row["status"], row["suggestion_status"])
            self.assertEqual(item["before_snapshot"]["status"], "pending")
            for private in (
                "核对意见",
                "本人日常用语",
                "私人说明",
                "mobile-reader",
                "步行",
                "补充释义",
                "proposed_value",
                "author_id",
                "contributor_id",
            ):
                self.assertNotIn(private, str(item))
        self.assertEqual(history(self.entry.pk + 999), [])
        grant.dialect = self.other
        grant.save()
        self.assertEqual(history(self.entry.pk), [])
        viewer.force_authenticate(self.reader)
        self.assertEqual(history(self.entry.pk), [])

    @override_settings(BOX_STATION_ROOTS={"local": "elsewhere"})
    def test_access_check_matches_scope_without_disclosing_queue(self):
        from datetime import timedelta
        from django.utils import timezone
        from siteconfig.models import RegionalGrant, SiteSettings

        path = "/curation/suggestions/"
        self.submit()

        def check(allowed, **headers):
            r = self.mobile.get(path, {"access_only": "1"}, **headers)
            self.assertEqual(r.json(), {"allowed": allowed})
            self.assertIn("no-store", r["Cache-Control"])
            self.assertEqual(
                self.mobile.get(path, **headers).status_code, 200 if allowed else 403
            )

        check(True)
        check(False, HTTP_X_BOX_STATION="local")
        staff = User.objects.create_user("staff", is_staff=True)
        self.mobile.force_authenticate(staff)
        check(False)
        RegionalGrant.objects.create(
            user=staff,
            role="manager",
            dialect=self.root,
            valid_until=timezone.now() + timedelta(days=1),
        )
        check(False)
        self.mobile.force_authenticate(User.objects.create_superuser("boss"))
        check(True)
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"remote_capabilities": {"curation_workbench": False}}
        )
        check(False)

    def test_queue_focus_and_drift(self):
        self.submit(field="writing", original_value="行路", proposed_value="行走")
        self.register_suggestion()
        self.primary.writing = shared_form("走路")
        self.primary.save(update_fields=["writing"])
        for kind in ("entry", "register"):

            def rows(pk):
                return self.mobile.get(
                    "/curation/suggestions/", {"kind": kind, "entry_id": pk}
                ).json()["results"]

            self.assertEqual(rows(self.entry.pk + 999), [])
            self.assertTrue(rows(self.entry.pk)[0]["version_changed"])

    def test_switch_primary_preserves_verified_links_without_duplicate(self):
        self.primary.verified_form_type = "popular"
        self.primary.type_note = "原写法考据"
        self.primary.save()
        alt = EntryWriting.objects.create(
            entry=self.entry,
            writing=shared_form("行走"),
            relation_type="alternate",
            status="reviewed",
            verified_form_type="loan",
            type_note="异体考据",
        )
        pk = self.submit(field="writing", original_value="行路", proposed_value="行走")
        self.assertEqual(self.review(pk).status_code, 200)
        self.primary.refresh_from_db()
        alt.refresh_from_db()
        self.assertEqual(
            (
                self.primary.relation_type,
                self.primary.type_note,
                self.primary.is_current,
            ),
            ("alternate", "原写法考据", True),
        )
        self.assertEqual(
            (alt.relation_type, alt.verified_form_type, alt.type_note),
            ("primary", "loan", "异体考据"),
        )
        self.assertEqual(self.entry.entry_writings.count(), 2)

    def test_previously_rejected_primary_does_not_replace_or_raise_integrity_error(
        self,
    ):
        EntryWriting.objects.create(
            entry=self.entry,
            writing=shared_form("行走"),
            relation_type="primary",
            status="rejected",
        )
        pk = self.submit(field="writing", original_value="行路", proposed_value="行走")
        self.assertEqual(self.review(pk).status_code, 409)
        self.primary.refresh_from_db()
        self.assertTrue(self.primary.is_current)
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_anonymous_book_credit_snapshot_does_not_rewrite_archive(self):
        from lexicon.models import BookDisplay
        from lexicon.sources import DICTIONARY

        BookDisplay.objects.create(source=DICTIONARY, scope=self.root, anonymous=True)
        raw = "引自《莆仙方言大词典》"
        Entry.objects.filter(pk=self.entry.pk).update(summary=raw)
        visible = self.client.get(f"/entries/{self.entry.pk}/").json()["summary"]
        self.assertNotIn("大词典", visible)
        pk = self.submit(original_value=visible)
        response = self.review(pk)
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("大词典", str(response.data))
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, raw)
        self.assertEqual(EntrySuggestion.objects.get(pk=pk).status, "pending")
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.review(pk, status="returned").status_code, 200)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, raw)

    def test_busy_writer_rolls_back_target_suggestion_and_history(self):
        import sqlite3
        from unittest.mock import patch
        from django.db import OperationalError

        pk = self.submit()
        error = OperationalError("busy")
        error.__cause__ = sqlite3.OperationalError()
        error.__cause__.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with patch.object(Notification.objects, "create", side_effect=error):
            self.assertEqual(self.review(pk).status_code, 409)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, "走路")
        self.assertEqual(EntrySuggestion.objects.get(pk=pk).status, "pending")
        self.assertFalse(CurationAction.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.review(pk).status_code, 200)
        self.assert_receipt("accepted")

    @override_settings(BOX_STATION_ROOTS={"local": "elsewhere"})
    def test_station_hides_foreign_admin_suggestions_and_decision_details(self):
        from django.urls import reverse
        from django.test import Client

        root = User.objects.create_superuser("station-admin")
        admin = Client()
        admin.force_login(root)
        path = reverse("admin:lexicon_registersuggestion_changelist")
        headers = {"HTTP_X_BOX_STATION": "local"}
        pk = self.register_suggestion()
        self.assertContains(admin.get(path), "私人说明")
        self.assertNotContains(admin.get(path, **headers), "私人说明")
        admin.post(path, {"action": "approve", "_selected_action": [pk]}, **headers)
        self.assertEqual(RegisterSuggestion.objects.get(pk=pk).status, "pending")
        self.assertEqual(self.review(pk, "register").status_code, 200)
        action = CurationAction.objects.get()
        self.mobile.force_authenticate(root)
        url = f"/curation/actions/{action.pk}/"
        self.assertEqual(self.mobile.get(url).status_code, 200)
        self.assertEqual(self.mobile.get(url, **headers).status_code, 404)

    def test_admin_does_not_show_original_private_reason_after_reassignment(self):
        from django.urls import reverse
        from django.test import Client

        self.register_suggestion()
        PronunciationVariant.objects.filter(pk=self.variant.pk).update(
            dialect=self.other
        )
        manager = User.objects.create_user("new-manager", is_staff=True)
        CuratorGrant.objects.create(
            user=manager, role="regional_curator", dialect=self.other
        )
        admin = Client()
        admin.force_login(manager)
        self.assertNotContains(
            admin.get(reverse("admin:lexicon_registersuggestion_changelist")),
            "私人说明",
        )


class RegisterResubmissionTests(APITransactionTestCase):
    setUp = MobileSuggestionTests.setUp
    register_suggestion = MobileSuggestionTests.register_suggestion

    def test_parallel_resubmission_after_admin_return(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import patch

        from django.db import connection, connections
        from django.urls import resolve
        from rest_framework.test import APIRequestFactory, force_authenticate
        from . import register_review

        pk = self.register_suggestion()
        PronunciationVariant.objects.filter(pk=self.variant.pk).update(
            dialect=self.other
        )
        old = register_review.review_suggestion(
            pk,
            User.objects.create_superuser("global"),
            False,
            allow_reassigned_return=True,
        )
        url = f"/pronunciation-variants/{old.variant_id}/register-suggestions/"
        endpoint = resolve(url)
        payload = {"writing": old.writing, "units": old.units}
        barrier = Barrier(2, timeout=15)
        validate = register_review._combined

        def checked(*args):
            result = validate(*args)
            # Only SQLite permits both readers to reach this point under lock.
            if connection.vendor == "sqlite":
                barrier.wait()
            return result

        def submit():
            try:
                request = APIRequestFactory().post(url, payload, format="json")
                force_authenticate(request, self.reader)
                return endpoint.func(request, **endpoint.kwargs).status_code
            finally:
                connections.close_all()

        with patch.object(register_review, "_combined", side_effect=checked):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.submit(submit), pool.submit(submit)
                statuses = sorted([first.result(timeout=25), second.result(timeout=25)])
        self.assertIn(statuses, ([201, 400], [201, 409]))
        new = RegisterSuggestion.objects.get(status="pending")
        self.assertEqual(
            (new.author_id, new.variant_id), (old.author_id, old.variant_id)
        )
        self.assertEqual(new.reading["dialect_id"], self.other.pk)
        self.assertEqual(CurationAction.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), 1)
