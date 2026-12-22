from datetime import datetime, time, timedelta
from io import StringIO
import json

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import ProductEvent, ProductEventDailySummary


class JourneyFunnelTests(TestCase):
    def setUp(self):
        self.day = timezone.localdate() - timedelta(days=1)
        self.midnight = datetime.combine(
            self.day, time.min, tzinfo=timezone.get_current_timezone()
        )

    def event(
        self,
        event,
        result,
        session="synthetic-one",
        *,
        platform="h5",
        site="",
        offset=0
    ):
        row = ProductEvent.objects.create(
            event_name=event,
            result=result,
            session_hash=session,
            platform=platform,
            site=site,
            metadata={"tab": "following"},
        )
        ProductEvent.objects.filter(pk=row.pk).update(
            received_at=self.midnight + timedelta(seconds=offset)
        )

    def export(self, *args, start=None, end=None, fmt="json"):
        target = StringIO()
        call_command(
            "export_journey_funnel",
            "--start",
            str(start or self.day),
            "--end",
            str(end or self.day),
            "--format",
            fmt,
            *args,
            stdout=target,
        )
        output = target.getvalue()
        self.assertNotIn("synthetic-", output)
        self.assertNotIn("following", output)
        return json.loads(output) if fmt == "json" else output

    def test_ordered_daily_funnel_separates_retries_and_does_not_modify_events(self):
        self.event("listen_feed_view", "view")
        self.event("entry_search", "empty")
        self.event("recording_submit", "error")
        self.event("recording_submit", "success")
        self.event("recording_submit", "success")
        self.event("recording_submit", "success", "synthetic-two")
        self.event("entry_search", "success", "synthetic-two")
        self.event("recording_submit", "error", "synthetic-two")
        self.event("recording_submit", "success", platform="mp-weixin")
        self.event("listen_feed_view", "view", offset=-1)
        self.event("recording_submit", "error", offset=86400)
        data = self.export()
        result = data["metrics"]
        self.assertEqual(result["submit"]["sessions"], 3)
        self.assertEqual(result["submitted"]["sessions"], 3)
        self.assertEqual(result["submit_error"]["sessions"], 2)
        self.assertEqual(result["success_after_error"]["sessions"], 1)
        self.assertEqual(result["success_after_browse"]["sample"], 2)
        self.assertEqual(result["success_after_browse"]["rate"], 0.5)
        self.assertEqual(result["search_empty"]["rate"], 0.5)
        self.assertEqual(
            self.export("--platform", "mp-weixin")["metrics"]["browse"]["sessions"],
            None,
        )
        self.assertEqual(self.export(), data)
        self.assertEqual(ProductEvent.objects.count(), 11)
        self.assertFalse(ProductEventDailySummary.objects.exists())
        self.assertIn("50.0%", self.export(fmt="markdown"))

    def test_daily_sessions_never_link_senders_to_visitors_or_mix_sites(self):
        for offset in (-10, 0, 1):
            self.event("share_system", "attempt", site="a", offset=offset)
        self.event("share_opened", "success", site="b")
        self.event("share_clipboard", "success", site="a")
        self.event("recording_submit", "success")
        result = self.export("--site", "a", start=self.day - timedelta(days=1))
        self.assertEqual(result["days_observed"], 2)
        self.assertEqual(result["metrics"]["share_attempt"]["sessions"], 2)
        self.assertEqual(result["metrics"]["copied"]["sessions"], 1)
        for key in ("share_opened", "shared", "submitted"):
            self.assertIsNone(result["metrics"][key]["sessions"])
        self.assertEqual(
            self.export("--site", "b")["metrics"]["share_opened"]["sessions"], 1
        )

    def test_received_time_precedes_primary_key_and_outcomes_can_overlap(self):
        self.event("recording_submit", "success", offset=240)
        self.event("recording_submit", "error", offset=120)
        self.event("listen_feed_view", "view")
        result = self.export()["metrics"]
        for key in (
            "success_after_browse",
            "submitted",
            "submit_error",
            "success_after_error",
        ):
            self.assertEqual(result[key]["rate"], 1)

    def test_distinguishes_unobserved_from_no_conversion_and_rejects_incomplete_history(
        self,
    ):
        data = self.export(end=timezone.localdate())
        self.assertTrue(data["warnings"])
        self.assertIn("有效 Candidate", data["unmeasured"])
        self.assertIsNone(data["metrics"]["submit_after_browse"]["rate"])
        self.event("listen_feed_view", "view")
        self.assertIsNone(self.export()["metrics"]["submit_after_browse"]["sessions"])
        self.event("recording_submit", "error", "synthetic-unrelated")
        self.assertEqual(self.export()["metrics"]["submit_after_browse"]["sessions"], 0)
        with self.assertRaises(CommandError):
            self.export("--site", "invalid name")
        with self.assertRaises(CommandError):
            self.export(start=timezone.localdate())
        with self.assertRaises(CommandError):
            self.export(end=timezone.localdate() + timedelta(days=1))
        with override_settings(PRODUCT_EVENT_RETENTION_DAYS=1), self.assertRaises(
            CommandError
        ):
            self.export()
