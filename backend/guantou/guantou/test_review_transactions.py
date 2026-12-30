from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.db import OperationalError, connection, connections
from django.test import TransactionTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from user.models import UserInfo
from .models import (
    CuratorGrant,
    Dialect,
    Entry,
    Recording,
    RecordingEntryLink,
    UsageSignal,
    UsageSignalGroup,
)
from .review_transactions import sqlite_write_conflict
from .usage_signals import review_revisions


@skipUnless(connection.vendor == "sqlite", "SQLite snapshot and writer-lock semantics")
class DisputeTransactionTests(TransactionTestCase):
    """Interleave an outside writer with the real SQLite admin POST."""

    def setUp(self):
        self.area = Dialect.objects.create(code="race-area", name="合成")
        self.entry = Entry.objects.create(
            usage_dialect=self.area,
            summary="合成词",
            visibility=True,
            status="reviewed",
        )
        self.group = UsageSignalGroup.objects.create(entry=self.entry, area=self.area)
        staff = User.objects.create_user("local-curator", is_staff=True)
        CuratorGrant.objects.create(
            user=staff, dialect=self.area, role="regional_curator"
        )
        self.client.force_login(staff)
        self.mobile = APIClient()
        self.mobile.force_authenticate(staff)
        self.url = reverse("admin:guantou_usagesignalgroup_changelist")
        same = UsageSignal.Kind.SAME
        for index, kind in enumerate(
            (same, same, same, UsageSignal.Kind.SOUND, UsageSignal.Kind.WORD, same)
        ):
            if index in (0, 5):
                self.clip = Recording.objects.create(
                    usage_dialect=self.area,
                    visibility=True,
                    status="published",
                    publication_consent="public-display-v1",
                    audio_url="https://example.test/fixture.wav",
                )
                self.link = RecordingEntryLink.objects.create(
                    entry=self.entry, recording=self.clip, status="accepted"
                )
            self.voter = User.objects.create_user(f"race-{index}")
            self.profile, _ = UserInfo.objects.update_or_create(
                user=self.voter, defaults={"primary_dialect": self.area}
            )
            UsageSignal.objects.create(
                group=self.group,
                link=self.link,
                user=self.voter,
                dialect=self.area,
                kind=kind,
            )

    def assert_interleaving(self, rows, changes, *, mobile=False):
        (row,) = self.client.get(self.url).context_data["page"]
        posted = {
            "group_id": row.pk,
            "revision": row.form_revision,
            "decision": "coexist",
        }

        def submit():
            if mobile:
                return self.mobile.post(
                    "/curation/usage-signals/", posted, format="json"
                )
            return self.client.post(self.url, posted)

        reserved, verified, attempted, finished = (Event() for _ in range(4))
        with connection.cursor() as cursor:
            mode = cursor.execute("PRAGMA journal_mode").fetchone()[0]

        def writer():
            # A second physical connection has the writer slot before the reader
            # verifies the old form. Only change the evidence after verification.
            db = connections["default"]
            try:
                with db.cursor() as cursor:
                    cursor.execute("BEGIN IMMEDIATE")
                reserved.set()
                if not verified.wait(10):
                    raise AssertionError("review did not verify its snapshot")
                try:
                    rows.update(**changes)
                except OperationalError as exc:
                    # In-memory shared cache holds table read locks. Keep the
                    # writer reservation and retry after the review rolls back.
                    if not sqlite_write_conflict(exc) or mode != "memory":
                        raise
                    attempted.set()
                    if not finished.wait(10):
                        raise AssertionError("review did not release its read lock")
                    rows.update(**changes)
                if mode != "wal":
                    # A rollback-journal COMMIT may need the reader to exit.
                    attempted.set()
                db.commit()
                attempted.set()
            finally:
                db.close()

        def interleave(*args, **kwargs):
            current = review_revisions(*args, **kwargs)
            self.assertEqual(current[row.pk], posted["revision"])
            verified.set()
            self.assertTrue(attempted.wait(10), "external write did not run")
            return current

        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(writer)
            try:
                self.assertTrue(reserved.wait(10))
                with patch(
                    "guantou.usage_signal_review.review_revisions",
                    side_effect=interleave,
                ) as compare:
                    response = submit()
                compare.assert_called_once()
                self.assertEqual(response.status_code, 409 if mobile else 302)
            finally:
                finished.set()
                pending.result(timeout=15)
        self.assertTrue(rows.filter(**changes).exists())
        if mobile:
            self.assertIn("刷新", response.json()["message"])
            self.assertEqual(submit().status_code, 409)
        else:
            self.assertIn(
                "反馈正被更新，请重新核对。",
                [str(m) for m in get_messages(response.wsgi_request)],
            )
            # Resubmitting the same form against the new committed evidence also fails.
            response = self.client.post(self.url, posted, follow=True)
            self.assertIn(
                "反馈有变化，请重新核对。",
                [str(m) for m in get_messages(response.wsgi_request)],
            )
        self.group.refresh_from_db()
        self.assertEqual(self.group.decision, UsageSignalGroup.Decision.OPEN)
        self.assertIsNone(self.group.reviewed_at)
        self.assertIsNone(self.group.reviewed_by_id)
        self.assertEqual(self.group.evidence_version, row.evidence_version)
        self.assertFalse(LogEntry.objects.exists())

    def test_mobile_review_conflicts_with_external_publication_change(self):
        self.assert_interleaving(
            Recording.objects.filter(pk=self.clip.pk),
            {"status": Recording.Status.WITHDRAWN, "visibility": False},
            mobile=True,
        )

    def test_external_evidence_changes_cannot_commit_an_old_decision(self):
        for obj, changes in (
            (self.profile, {"primary_dialect_id": None}),
            (self.voter, {"is_active": False}),
            (self.clip, {"status": Recording.Status.WITHDRAWN, "visibility": False}),
            (self.link, {"is_current": False}),
        ):
            with self.subTest(model=obj._meta.label):
                rows = type(obj).objects.filter(pk=obj.pk)
                before = rows.values(*changes).get()
                self.assert_interleaving(rows, changes)
                rows.update(**before)
