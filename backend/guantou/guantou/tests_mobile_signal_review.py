import sqlite3
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from siteconfig.models import SiteSettings
from .models import CuratorGrant, Recording
from .test_usage_signals import SignalFixture, SOUND
from .v2_signal_review import log_change
from .usage_signal_review import accent_counts

URL = "/curation/usage-signals/"


class MobileSignalReviewTests(SignalFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.group = self.dispute()
        self.mobile = APIClient()
        self.editor = User.objects.create_user(username="local-phone")
        self.grant = CuratorGrant.objects.create(
            user=self.editor, role=CuratorGrant.Role.REGIONAL, dialect=self.area
        )
        self.mobile.force_authenticate(self.editor)

    def card(self, **params):
        response = self.mobile.get(URL, params)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        body = response.json()
        self.assertEqual(set(body), {"count", "page", "has_next", "results"})
        self.assertEqual(body["count"], 1)
        return body["results"][0]

    def payload(self, decision="audio", **params):
        return {
            "group_id": self.group.pk,
            "decision": decision,
            "revision": self.card(**params)["revision"],
        }

    def submit(self, payload, status=200, **headers):
        response = self.mobile.post(URL, payload, format="json", **headers)
        self.assertEqual(response.status_code, status, response.content[:500])
        return response.json()

    def test_only_anonymous_aggregates_and_still_public_clip_ids(self):
        extra = self.add_clip()
        self.vote(0, SOUND, link=extra)
        card = self.card(recording_id=extra.recording_id)
        self.assertEqual(
            card,
            {
                "group_id": self.group.pk,
                "entry_id": self.entry.pk,
                "summary": self.entry.summary,
                "area": {"id": self.area.pk, "name": self.area.name},
                "decision": "open",
                "agree": 2,
                "dissent": 3,
                "accents": [
                    {
                        "id": self.primary.pk,
                        "name": self.primary.name,
                        "agree": 2,
                        "dissent": 3,
                    }
                ],
                "recording_ids": [self.link.recording_id, extra.recording_id],
                "revision": self.review_form(self.group)["revision"],
            },
        )
        Recording.objects.filter(pk=extra.recording_id).update(publication_consent="")
        self.assertEqual(
            self.mobile.get(URL, {"recording_id": extra.recording_id}).json()["count"],
            0,
        )
        fresh = self.card(entry_id=self.entry.pk)
        self.assertEqual(fresh["recording_ids"], [self.link.recording_id])
        self.assertEqual(fresh["agree"], 3)
        self.assertNotEqual(fresh["revision"], card["revision"])
        self.submit(
            {
                "group_id": self.group.pk,
                "decision": "audio",
                "revision": card["revision"],
            },
            409,
        )

    def test_vote_during_card_assembly_fails_closed(self):
        def new_vote(signals):
            self.vote(5)
            return accent_counts(signals)

        with patch("guantou.v2_signal_review.accent_counts", side_effect=new_vote):
            response = self.mobile.get(URL)
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("results", response.json())

    def test_new_vote_stale_revision_and_cross_surface_audit(self):
        stale = self.payload()
        self.vote(5)
        self.assertIn("刷新", self.submit(stale, 409)["message"])
        self.assertFalse(LogEntry.objects.filter(user=self.editor).exists())
        posted = self.payload()
        self.assertEqual(
            self.submit(posted), {"group_id": self.group.pk, "decision": "audio"}
        )
        self.submit({**posted, "decision": "dismiss"}, 409)
        self.assertEqual(self.mobile.get(URL).json()["count"], 0)
        self.assertEqual(self.card(closed=1)["decision"], "audio")
        self.group.refresh_from_db()
        self.assertEqual(self.group.reviewed_by, self.editor)
        self.assertEqual(
            LogEntry.objects.filter(
                user=self.editor, object_id=str(self.group.pk)
            ).count(),
            1,
        )
        self.submit(self.payload("open", closed=1))
        self.assertEqual(self.card()["decision"], "open")

    def test_unauthorized_expired_and_disabled_workbench(self):
        payload = self.payload()
        self.assertIn(APIClient().get(URL).status_code, (401, 403))
        self.grant.revoked_at = timezone.now()
        self.grant.save()
        self.assertEqual(self.mobile.get(URL).status_code, 403)
        self.submit(payload, 403)
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"remote_capabilities": {"curation_workbench": False}}
        )
        self.mobile.force_authenticate(User.objects.create_superuser("boss"))
        self.assertEqual(self.mobile.get(URL).status_code, 403)
        self.submit(payload, 403)

    @override_settings(BOX_STATION_ROOTS={"pxm": "signal-foreign"})
    def test_station_boundary_applies_even_for_superuser(self):
        self.mobile.force_authenticate(User.objects.create_superuser("boss"))
        payload = self.payload()
        headers = {"HTTP_X_BOX_STATION": "pxm"}
        self.assertEqual(self.mobile.get(URL, **headers).json()["count"], 0)
        self.submit(payload, 403, **headers)

    def test_unrelated_grant_cannot_review_or_see_other_region(self):
        payload = self.payload()
        self.grant.dialect = self.outside
        self.grant.save()
        self.assertEqual(self.mobile.get(URL).json()["results"], [])
        self.submit(payload, 403)

    def test_invalid_revision_or_decision_cannot_change_status(self):
        payload = self.payload()
        for extra in (
            {"revision": ""},
            {"revision": "1234"},
            {"decision": "hold"},
            {"group_id": -1},
        ):
            self.submit({**payload, **extra}, 400)
        self.submit({**payload, "revision": "0" * 64}, 409)
        self.group.refresh_from_db()
        self.assertIsNone(self.group.reviewed_at)

    def test_sqlite_contention_after_audit_rolls_back_both_writes(self):
        payload = self.payload()

        def busy(*args):
            log_change(*args)
            cause = sqlite3.OperationalError("locked")
            cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise OperationalError("locked") from cause

        with patch("guantou.v2_signal_review.log_change", side_effect=busy) as audit:
            self.submit(payload, 409)
            audit.assert_called_once()
        self.group.refresh_from_db()
        self.assertEqual(self.group.revision, payload["revision"])
        self.assertFalse(LogEntry.objects.filter(user=self.editor).exists())

    def test_call_for_recordings_disappears_after_withdrawal(self):
        self.submit(self.payload("subregions"))
        row = self.fetch(entries=True)["results"][0]
        self.assertEqual(
            row["requests"],
            [
                {
                    "dialect": {"id": self.area.pk, "name": self.area.name},
                    "kind": "subregions",
                }
            ],
        )
        self.assertEqual(row["regions"], [])
        self.assertEqual(self.fetch()["results"][0]["public_count"], 0)
        self.vote(0, "withdraw")
        self.assertFalse(self.fetch(entries=True)["results"])

    @override_settings(BOX_STATION_ROOTS={"local": "signal-foreign"})
    def test_access_only_matches_existing_manager_and_curator_rules(self):
        from datetime import timedelta
        from siteconfig.models import RegionalGrant

        def check(expected, **headers):
            response = self.mobile.get(URL, {"access_only": "1"}, **headers)
            self.assertEqual(response.json(), {"allowed": expected})
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(
                self.mobile.get(URL, **headers).status_code, 200 if expected else 403
            )

        check(True)
        check(False, HTTP_X_BOX_STATION="local")
        user = User.objects.create_user("manager", is_staff=True)
        self.mobile.force_authenticate(user)
        check(False)
        RegionalGrant.objects.create(
            user=user,
            role="manager",
            dialect=self.area,
            valid_until=timezone.now() + timedelta(days=1),
        )
        check(True)
        check(False, HTTP_X_BOX_STATION="local")
        user.is_staff = False
        user.save()
        check(False)
        self.mobile.force_authenticate(User.objects.create_superuser("super"))
        check(True)
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"remote_capabilities": {"curation_workbench": False}}
        )
        check(False)
