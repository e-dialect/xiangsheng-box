from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from themes.models import ThemeEventLog
from user.tokens import generate_token

from .models import GuestVisit, VisitorEvent
from .visits import account_events

START = "/visitor-sessions/"
CLAIM = START + "claim/"
MINE = "/activity/me/"


class VisitTests(TestCase):
    def setUp(self):
        self.guest = APIClient()
        self.owner = User.objects.create_user("synthetic-a")
        self.other = User.objects.create_user("synthetic-b")
        self.member = APIClient(
            HTTP_AUTHORIZATION="Bearer " + generate_token(self.owner)
        )
        self.second = APIClient(
            HTTP_AUTHORIZATION="Bearer " + generate_token(self.other)
        )
        issued = self.guest.post(START)
        self.assertEqual(issued.status_code, 201)
        self.assertIn("no-store", issued["Cache-Control"])
        self.proof = issued.json()
        self.key = self.proof["visitor_id"]
        self.headers = {
            "HTTP_X_VISITOR_ID": self.key,
            "HTTP_X_VISITOR_PROOF": self.proof["proof"],
        }

    def claim(self, client=None, **changes):
        return (client or self.member).post(
            CLAIM, {**self.proof, **changes}, format="json"
        )

    def test_id_alone_neither_appends_nor_claims_and_legacy_records_remain_separate(
        self,
    ):
        guest = self.guest
        for proof in ("", "fake"):
            seen = guest.get(
                "/entries/", HTTP_X_VISITOR_ID=self.key, HTTP_X_VISITOR_PROOF=proof
            )
            self.assertNotEqual(seen["X-Visitor-ID"], self.key)
            self.assertEqual(self.claim(proof=proof).status_code, 404)
        self.assertEqual(self.claim(version="unknown").status_code, 400)
        self.assertEqual(self.claim(guest).status_code, 401)
        self.assertEqual(guest.get(MINE).status_code, 401)
        self.assertFalse(
            VisitorEvent.objects.filter(verified_visit_id=self.key).exists()
        )
        self.assertNotIn(
            self.proof["proof"], GuestVisit.objects.get(pk=self.key).proof_hash
        )

    def test_guest_journey_becomes_private_account_data_with_reversible_source(self):
        for _ in range(2):
            self.guest.get("/recordings/", **self.headers)
        self.guest.get("/entries/?q=private-text", **self.headers)
        self.guest.post(
            "/users/theme/events/",
            {"event": "theme_open"},
            format="json",
            **self.headers
        )
        # An unrelated guest and an unverified legacy row cannot come along.
        self.guest.get("/recordings/")
        VisitorEvent.objects.create(
            visitor_id=self.key, method="GET", path="/legacy/", activity="listen"
        )
        self.assertEqual(self.member.get(MINE).json()["results"], [])
        for _ in range(2):
            self.assertEqual(self.claim().status_code, 200)
        self.assertEqual(self.claim(self.second).status_code, 409)
        self.assertEqual(self.second.get(MINE).json()["results"], [])
        self.assertEqual(
            self.second.post(MINE, {"visitor_id": self.key}).status_code, 404
        )
        self.assertEqual(ThemeEventLog.objects.get().user, self.owner)
        response = self.member.get(MINE)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotIn(b"private-text", response.content)
        self.assertNotIn(self.proof["proof"].encode(), response.content)
        data = response.json()
        self.assertEqual(len(data["visits"]), 1)
        self.assertCountEqual(
            [row["activity"] for row in data["results"]],
            ["listen", "listen", "search", "theme"],
        )
        self.assertTrue(all(row["from_guest"] for row in data["results"]))
        self.assertEqual(account_events(self.owner, "general").count(), 4)
        self.assertNotEqual(
            self.guest.get("/entries/", **self.headers)["X-Visitor-ID"], self.key
        )
        self.member.get("/recordings/")
        self.assertEqual(
            self.member.post(MINE, {"visitor_id": self.key}).status_code, 204
        )
        self.assertIsNone(ThemeEventLog.objects.get().user)
        remaining = self.member.get(MINE).json()["results"]
        self.assertEqual(len(remaining), 1)
        self.assertFalse(remaining[0]["from_guest"])
        self.assertEqual(self.claim().status_code, 409)
        self.assertEqual(self.claim(self.second).status_code, 409)

    def test_private_markers_do_not_accept_result_text_or_unverified_activity(self):
        for body, expected in (
            ({"kind": "play", "input": "secret"}, 400),
            ({"kind": "admin"}, 400),
            ({"kind": "exam_submit"}, 204),
        ):
            response = self.guest.post(
                "/activity/", body, format="json", **self.headers
            )
            self.assertEqual(response.status_code, expected)
        self.assertEqual(
            self.guest.post("/activity/", {"kind": "play"}, format="json").status_code,
            404,
        )
        self.assertEqual(self.claim().status_code, 200)
        self.assertEqual(
            self.member.get(MINE).json()["results"][0]["activity"], "exam_submit"
        )
        self.assertFalse(VisitorEvent.objects.filter(path__contains="secret").exists())

    def test_expiry_logout_and_wrong_station(self):
        GuestVisit.objects.filter(pk=self.key).update(station="another")
        self.assertEqual(self.claim().status_code, 404)
        GuestVisit.objects.filter(pk=self.key).update(station="general")
        self.assertEqual(
            self.guest.post(START + "end/", self.proof, format="json").status_code, 204
        )
        self.assertEqual(self.claim().status_code, 409)
        GuestVisit.objects.filter(pk=self.key).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(self.claim().status_code, 410)
        self.assertNotEqual(
            self.guest.get("/entries/", **self.headers)["X-Visitor-ID"], self.key
        )

    def test_failed_transfer_rolls_back_the_complete_link(self):
        with patch(
            "audit.visits.ThemeEventLog.objects.filter",
            side_effect=RuntimeError("synthetic failure"),
        ):
            self.assertEqual(self.claim().status_code, 500)
        self.assertIsNone(GuestVisit.objects.get(pk=self.key).claimed_at)
        self.assertEqual(self.claim().status_code, 200)

    def test_account_pagination_and_delayed_guest_response(self):
        self.claim()
        VisitorEvent.objects.bulk_create(
            [
                VisitorEvent(
                    method="GET",
                    path="/entries/",
                    verified_visit_id=self.key,
                    activity="entry",
                )
                for _ in range(21)
            ]
        )
        first = self.member.get(MINE).json()
        self.assertEqual(len(first["results"]), 20)
        rest = self.member.get(MINE, {"before": first["next"]}).json()
        self.assertEqual(len(rest["results"]), 1)
        self.assertIsNone(rest["next"])
        self.assertEqual(self.member.get(MINE, {"before": "-1"}).status_code, 400)
