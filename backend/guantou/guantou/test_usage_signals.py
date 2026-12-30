import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.admin import ModelAdmin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from siteconfig.models import RegionalGrant, SiteSettings, StationRule
from user.models import UserInfo
from .usage_signals import signal_totals
from .models import (
    CuratorGrant,
    Dialect,
    Entry,
    Recording,
    RecordingEntryLink,
    UsageAttestation,
    UsageSignal,
    UsageSignalGroup,
)

SAME = UsageSignal.Kind.SAME
SOUND = UsageSignal.Kind.SOUND
WORD = UsageSignal.Kind.WORD
URL = "/usage-signals/"


class SignalFixture:
    def setUp(self):
        self.client = APIClient()
        self.root = Dialect.objects.get(code="莆仙", parent__code="闽")
        self.area = Dialect.objects.create(
            code="test-area",
            name="公开口音",
            parent=self.root,
            external_refs={"taxonomy_v2": {"level": "micro"}},
        )
        self.primary = Dialect.objects.create(
            code="test-child", name="细分选点", parent=self.area
        )
        self.outside = Dialect.objects.create(code="signal-foreign", name="异地区域")
        self.entry = Entry.objects.create(
            usage_dialect=self.root,
            visibility=True,
            status="reviewed",
            summary="测试词",
        )
        self.link = self.add_clip()
        self.voters = [
            User.objects.create_user(username=f"voter-{i}") for i in range(8)
        ]
        for voter in self.voters:
            UserInfo.objects.update_or_create(
                user=voter, defaults={"primary_dialect": self.primary}
            )

    def add_clip(self):
        clip = Recording.objects.create(
            usage_dialect=self.root,
            visibility=True,
            status="published",
            audio_url="https://example.test/synthetic.wav",
            publication_consent="public-display-v1",
        )
        return RecordingEntryLink.objects.create(
            recording=clip, entry=self.entry, status="accepted"
        )

    def vote(self, i, kind=SAME, expected=200, *, link=None, headers=None, **extras):
        link = link or self.link
        self.client.force_authenticate(self.voters[i] if i is not None else None)
        payload = {
            "entry_id": self.entry.pk,
            "recording_id": link.recording_id,
            "kind": kind,
        }
        if kind != "withdraw":
            payload["dialect_id"] = self.primary.pk
        response = self.client.post(
            URL, {**payload, **extras}, format="json", **(headers or {})
        )
        self.assertEqual(response.status_code, expected, response.content[:250])
        return response.json()

    def fetch(self, i=None, *, entries=False, **headers):
        self.client.force_authenticate(self.voters[i] if i is not None else None)
        params = (
            {"entry_ids": self.entry.pk}
            if entries
            else {"recording_ids": self.link.recording_id}
        )
        response = self.client.get(URL, params, **headers)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response.json()

    def dispute(self):
        for i, kind in enumerate((SAME, SAME, SAME, SOUND, WORD)):
            self.vote(i, kind)
        editor = User.objects.create_user(username="reviewer", is_staff=True)
        CuratorGrant.objects.create(
            user=editor, role="regional_curator", dialect=self.area
        )
        self.reviewer = APIClient()
        self.reviewer.force_login(editor)
        self.queue = reverse("admin:guantou_usagesignalgroup_changelist")
        return UsageSignalGroup.objects.get()

    def review_form(self, group):
        page = self.reviewer.get(self.queue)
        self.assertContains(page, self.entry.summary)
        token = re.search(r'name="revision" value="([^"]+)"', page.content.decode())
        self.assertIsNotNone(token)
        return {"group_id": group.pk, "decision": "coexist", "revision": token[1]}


class SignalTests(SignalFixture, TestCase):
    def test_personal_edit_and_withdraw_do_not_touch_dictionary_or_pool_people(self):
        before = Entry.objects.values().get(pk=self.entry.pk)
        self.assertIsNone(self.fetch()["primary_dialect"])
        self.assertEqual(self.fetch(0)["primary_dialect"]["id"], self.primary.pk)
        self.assertEqual(self.vote(0)["mine"]["kind"], SAME)
        self.vote(0)
        self.assertEqual(UsageSignal.objects.count(), 1)
        self.assertEqual(self.vote(0, SOUND)["mine"]["kind"], SOUND)
        self.assertEqual(
            self.fetch(0, entries=True)["results"][0]["mine"][0]["kind"], SOUND
        )
        self.assertFalse(self.fetch(entries=True)["results"])
        self.assertIsNone(self.fetch()["results"][0]["mine"])
        self.vote(0)
        self.assertEqual(self.vote(1)["public_count"], 0)
        self.assertEqual(self.vote(2)["public_count"], 3)
        row = self.fetch(entries=True)["results"][0]
        self.assertEqual(row["regions"][0]["dialect"]["id"], self.area.pk)
        self.assertEqual(row["mine"], [])
        self.assertNotIn("voter-", str(row))
        self.assertNotIn(self.primary.name, str(row))
        self.assertIsNone(self.vote(2, "withdraw")["mine"])
        self.vote(2, "withdraw")
        self.assertFalse(self.fetch(entries=True)["results"])
        self.assertEqual(Entry.objects.values().get(pk=self.entry.pk), before)
        self.assertFalse(UsageAttestation.objects.exists())

    def test_invalid_query_or_wrong_target_profile_and_revoked_link_are_rejected(self):
        for params in (
            {},
            {"recording_ids": ""},
            {"entry_ids": "-1"},
            {"entry_ids": "1,2", "recording_ids": "3"},
            {"entry_ids": "9" * 19},
            {"recording_ids": ",".join(["1"] * 51)},
        ):
            self.assertEqual(self.client.get(URL, params).status_code, 400)
        self.vote(None, expected=401)
        self.vote(0, kind="invalid", expected=400)
        self.vote(0, expected=400, dialect_id=self.area.pk)
        self.vote(0, expected=404, entry_id=self.entry.pk + 999)
        UserInfo.objects.filter(user=self.voters[0]).update(primary_dialect=None)
        self.vote(0, expected=400)
        self.vote(1)
        self.link.is_current = False
        self.link.save()
        self.vote(1, expected=404)
        self.assertFalse(self.fetch()["results"])
        old = self.vote(1, "withdraw")
        self.assertEqual(old["public_count"], 0)
        self.assertFalse(UsageSignal.objects.exists())

    def test_private_unapproved_disallowed_and_withdrawn_media_are_not_eligible(self):
        for fields in (
            {"visibility": False},
            {"status": "draft"},
            {"publication_consent": ""},
            {"audio_url": "null"},
        ):
            link = self.add_clip()
            Recording.objects.filter(pk=link.recording_id).update(**fields)
            self.vote(0, link=link, expected=404)
        for fields in ({"role": "mention"}, {"status": "suggested"}):
            link = self.add_clip()
            RecordingEntryLink.objects.filter(pk=link.pk).update(**fields)
            self.vote(0, link=link, expected=404)
        for i in range(3):
            self.vote(i)
        Entry.objects.filter(pk=self.entry.pk).update(visibility=False)
        self.assertFalse(self.fetch(entries=True)["results"])
        self.assertFalse(self.fetch(0)["results"])
        self.vote(0, expected=404)

    def test_station_and_feature_controls_and_current_primary_are_enforced(self):
        headers = {"HTTP_X_BOX_STATION": "pxm"}
        for i in range(3):
            self.vote(i)
        UserInfo.objects.filter(user=self.voters[0]).update(
            primary_dialect=self.outside
        )
        self.assertEqual(self.fetch()["results"][0]["public_count"], 0)
        self.vote(0, expected=403, headers=headers, dialect_id=self.outside.pk)
        self.vote(0, dialect_id=self.outside.pk)
        self.assertIsNone(self.fetch(0, **headers)["results"][0]["mine"])
        self.assertEqual(UsageSignal.objects.count(), 3)
        StationRule.objects.create(
            profile_id="pxm",
            dialect=self.area,
            platform="h5",
            action="usage_attestation",
            enabled=False,
        )
        self.vote(3, expected=403, headers=headers)
        self.vote(1, "withdraw", headers=headers)
        self.assertFalse(UsageSignal.objects.filter(user=self.voters[1]).exists())

    def test_different_clips_count_each_person_once_and_relink_never_inherits(self):
        other = self.add_clip()
        for i in range(2):
            self.vote(i)
            self.vote(i, link=other)
        self.assertFalse(self.fetch(entries=True)["results"])
        self.vote(2, link=other)
        self.assertTrue(self.fetch(entries=True)["results"])
        self.assertEqual(self.fetch()["results"][0]["public_count"], 0)
        other.is_current = False
        other.save()
        replacement = RecordingEntryLink.objects.create(
            recording_id=other.recording_id, entry=self.entry, status="accepted"
        )
        self.assertFalse(self.fetch(entries=True)["results"])
        self.assertEqual(self.vote(0, link=replacement)["public_count"], 0)

    def test_activity_is_private_reversible_and_follows_the_current_public_link(self):
        self.vote(0, SOUND)

        def events(i):
            self.client.force_authenticate(self.voters[i])
            return self.client.get("/contributions/me/").json()

        self.assertEqual(events(1)["recent_activity"], [])
        mine = events(0)
        self.assertEqual(mine["summary"]["dialects"], 1)
        self.assertEqual(
            mine["recent_activity"][0]["target_id"], self.link.recording_id
        )
        self.assertIn("读音略不同", mine["recent_activity"][0]["label"])
        self.assertEqual(mine["summary"]["evidence"], 0)
        self.vote(0, "withdraw")
        self.assertEqual(events(0)["recent_activity"], [])

    def test_dispute_at_one_quarter_and_active_person_threshold(self):
        for i in range(6):
            self.vote(i)
        self.vote(6, WORD)
        self.assertTrue(self.fetch(entries=True)["results"])
        self.vote(7, SOUND)
        self.assertEqual(self.fetch()["results"][0]["public_count"], 0)
        self.assertFalse(self.fetch(entries=True)["results"])
        self.voters[7].is_active = False
        self.voters[7].save()
        self.assertEqual(self.fetch()["results"][0]["public_count"], 6)

    def test_plain_group_revision_matches_the_review_form(self):
        group = self.dispute()
        self.assertEqual(group.revision, self.review_form(group)["revision"])
        self.assertEqual(group.revision, signal_totals(None).get().revision)

    def test_h5_deep_links_match_the_reviewers_visible_object_and_scope(self):
        group = self.dispute()
        paths = {
            f"/recordings/{self.link.recording_id}/": f"recording_id={self.link.recording_id}",
            f"/entries/{self.entry.pk}/": f"entry_id={self.entry.pk}",
        }
        outside = User.objects.create_user(username="remote", is_staff=True)
        CuratorGrant.objects.create(
            user=outside, role="regional_curator", dialect=self.outside
        )
        for path, query in paths.items():
            for who in (None, self.voters[0], outside):
                self.client.force_authenticate(who)
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("admin_url", response.json())
            link = f"{self.queue}?{query}"
            local = self.reviewer.get(path)
            self.assertIn("no-store", local.headers["Cache-Control"])
            self.assertEqual(local.json()["admin_url"], link)
            self.assertContains(self.reviewer.get(link), self.entry.summary)
            mobile = self.reviewer.get(path, HTTP_X_BOX_PLATFORM="mp-weixin")
            self.assertNotIn("admin_url", mobile.json())
        self.assertNotContains(self.reviewer.get("/recordings/"), "admin_url")
        self.assertNotContains(self.reviewer.get("/entries/"), "admin_url")
        form = self.review_form(group)
        other = self.add_clip()
        wrong = f"{self.queue}?recording_id={other.recording_id}"
        self.assertNotContains(self.reviewer.get(wrong), self.entry.summary)
        self.assertEqual(self.reviewer.post(wrong, form).status_code, 403)
        for query in (
            "entry_id=x",
            "entry_id=1&entry_id=2",
            "entry_id=1&recording_id=1",
        ):
            self.assertEqual(
                self.reviewer.get(f"{self.queue}?{query}").status_code, 403
            )
        group.refresh_from_db()
        self.assertIsNone(group.reviewed_at)
        self.assertEqual(self.reviewer.post(link, form).url, link)
        self.assertContains(self.reviewer.get(link + "&closed=1"), self.entry.summary)
        # Pending feedback on an ancestor's entry never grants change-form access.
        for path in paths:
            self.assertNotIn("admin_url", self.reviewer.get(path).json())

    def test_direct_admin_links_require_model_access_and_feature_enabled(self):
        admin = User.objects.create_superuser("supervisor")
        self.client.force_login(admin)
        for kind, pk in (
            ("recording", self.link.recording_id),
            ("entry", self.entry.pk),
        ):
            path = f"/{'entries' if kind == 'entry' else 'recordings'}/{pk}/"
            target = reverse(f"admin:guantou_{kind}_change", args=[pk])
            self.assertEqual(self.client.get(path).json()["admin_url"], target)
            self.assertEqual(self.client.get(target).status_code, 200)
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"remote_capabilities": {"curation_workbench": False}}
        )
        self.assertNotIn("admin_url", self.client.get(path).json())
        self.assertEqual(
            self.client.get(
                reverse("admin:guantou_usagesignalgroup_changelist")
            ).status_code,
            403,
        )

    def test_workbench_dispute_link_uses_admin_permissions_and_local_pending_count(
        self,
    ):
        group = self.dispute()

        def links(client):
            response = client.get("/curation/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["Cache-Control"])
            return {
                item["path"]: item["label"] for item in response.json()["admin_links"]
            }

        self.assertEqual(links(self.reviewer)[self.queue], "乡音反馈分歧 · 待核对 1")
        self.assertContains(
            self.reviewer.get("/admin/"),
            '乡音反馈分歧 <span class="has-tasks">1</span>',
        )
        outside = User.objects.create_user(username="outside-reviewer", is_staff=True)
        CuratorGrant.objects.create(
            user=outside, role="regional_curator", dialect=self.outside
        )
        self.client.force_authenticate(outside)
        self.assertEqual(links(self.client)[self.queue], "乡音反馈分歧")
        self.client.force_authenticate(self.voters[0])
        CuratorGrant.objects.create(
            user=self.voters[0], role="regional_curator", dialect=self.area
        )
        self.assertNotIn(self.queue, links(self.client))
        self.reviewer.post(self.queue, self.review_form(group))
        self.assertEqual(links(self.reviewer)[self.queue], "乡音反馈分歧")

    def test_withdraw_older_clip_rejects_stale_decision_with_identical_totals(self):
        older = self.add_clip()
        self.vote(0, link=older)
        group = self.dispute()
        form = self.review_form(group)

        def summary():
            stats = signal_totals(None).get()
            return (
                stats.total,
                stats.dissent,
                group.signals.latest("updated_at").updated_at,
            )

        before = summary()
        self.vote(0, "withdraw", link=older)
        self.assertEqual(before, summary())
        response = self.reviewer.post(self.queue, form, follow=True)
        group.refresh_from_db()
        self.assertEqual(group.decision, "open")
        self.assertIsNone(group.reviewed_at)
        self.assertFalse(LogEntry.objects.filter(object_id=str(group.pk)).exists())
        self.assertIn(
            "反馈有变化，请重新核对。",
            [str(message) for message in get_messages(response.wsgi_request)],
        )
        fresh = self.review_form(group)
        self.assertNotEqual(fresh["revision"], form["revision"])
        self.assertEqual(self.reviewer.post(self.queue, fresh).status_code, 302)
        group.refresh_from_db()
        self.assertEqual(group.decision, "coexist")

    def test_snapshot_covers_edits_and_clip_eligibility_with_a_fixed_clock(self):
        group = self.dispute()
        extra = self.add_clip()
        clock = timezone.now()
        with patch("django.utils.timezone.now", return_value=clock):
            original = self.review_form(group)
            self.vote(4, WORD, link=extra)
            added = self.review_form(group)
            self.vote(4, SOUND, link=extra)
            edited = self.review_form(group)
        self.assertEqual(len({f["revision"] for f in (original, added, edited)}), 3)
        self.reviewer.post(self.queue, added)
        Recording.objects.filter(pk=extra.recording_id).update(visibility=False)
        self.reviewer.post(self.queue, edited)
        group.refresh_from_db()
        self.assertIsNone(group.reviewed_at)
        self.assertNotContains(
            self.reviewer.get(self.queue), f"录音 {extra.recording_id}　"
        )

    def test_switching_area_invalidates_source_and_destination_snapshots(self):
        source = self.dispute()
        target = UsageSignalGroup.objects.create(entry=self.entry, area=self.outside)
        original_source, original_target = source.revision, target.revision
        UserInfo.objects.filter(user=self.voters[0]).update(
            primary_dialect=self.outside
        )
        self.assertNotEqual(source.revision, original_source)
        old_version = source.evidence_version
        new_version = target.evidence_version
        self.vote(0, dialect_id=self.outside.pk)
        source.refresh_from_db()
        target.refresh_from_db()
        self.assertEqual(source.evidence_version, old_version + 1)
        self.assertEqual(target.evidence_version, new_version + 1)
        self.assertNotEqual(target.revision, original_target)
        self.assertFalse(source.signals.filter(user=self.voters[0]).exists())
        self.assertEqual(target.signals.get().user_id, self.voters[0].pk)

    def test_same_clock_round_trip_invalidates_the_review_and_rolls_back_failed_vote(
        self,
    ):
        group = self.dispute()
        with patch("django.utils.timezone.now", return_value=timezone.now()):
            self.vote(0, SAME)
            before = self.review_form(group)
            group.refresh_from_db()
            version = group.evidence_version
            self.vote(0, SOUND)
            self.vote(0, SAME)
        self.reviewer.post(self.queue, before)
        group.refresh_from_db()
        self.assertEqual(group.decision, "open")
        self.assertEqual(group.evidence_version, version + 2)
        with patch.object(
            UsageSignal, "save", side_effect=RuntimeError("write failed")
        ):
            with self.assertLogs("log", level="ERROR"):
                self.vote(0, SOUND, expected=500)
        group.refresh_from_db()
        self.assertEqual(group.evidence_version, version + 2)
        self.assertEqual(group.signals.get(user=self.voters[0]).kind, SAME)
        self.reviewer.post(self.queue, self.review_form(group))
        group.refresh_from_db()
        self.assertEqual(group.evidence_version, version + 3)

    def test_legacy_version_and_audit_failure_leave_group_unchanged(self):
        group = self.dispute()
        action = self.review_form(group)
        legacy = f"open:None:5:2:{group.signals.latest('updated_at').updated_at}"
        self.assertEqual(
            self.reviewer.post(self.queue, {**action, "revision": legacy}).status_code,
            302,
        )
        group.refresh_from_db()
        self.assertIsNone(group.reviewed_at)

        def fail_after_audit(admin, request, obj, message):
            ModelAdmin.log_change(admin, request, obj, message)
            self.assertTrue(LogEntry.objects.filter(object_id=str(group.pk)).exists())
            raise RuntimeError("synthetic failure after audit insert")

        with patch(
            "guantou.admin_usage_signals.SignalGroupAdmin.log_change",
            autospec=True,
            side_effect=fail_after_audit,
        ) as audit:
            with self.assertLogs("log", level="ERROR"):
                response = self.reviewer.post(self.queue, action)
            audit.assert_called_once()
            self.assertEqual(response.status_code, 500)
        group.refresh_from_db()
        self.assertEqual(group.decision, "open")
        self.assertIsNone(group.reviewed_by_id)
        self.assertIsNone(group.reviewed_at)
        self.assertEqual(group.revision, action["revision"])
        self.assertFalse(LogEntry.objects.filter(object_id=str(group.pk)).exists())

    def test_only_the_responsible_region_sees_one_dispute_and_actions_are_audited(self):
        path = reverse("admin:guantou_usagesignalgroup_changelist")
        local = User.objects.create_user(username="local-editor", is_staff=True)
        other = User.objects.create_user(username="elsewhere", is_staff=True)
        CuratorGrant.objects.create(
            user=local, role="regional_curator", dialect=self.area
        )
        RegionalGrant.objects.create(
            user=other,
            role="manager",
            dialect=self.outside,
            valid_until=timezone.now() + timedelta(days=1),
        )
        for i, kind in enumerate([SAME, SAME, SAME, SOUND]):
            self.vote(i, kind)
        self.client.force_authenticate(None)
        self.client.force_login(local)
        self.assertNotContains(self.client.get(path), self.entry.summary)
        self.vote(4, WORD)
        self.client.force_authenticate(None)
        group = UsageSignalGroup.objects.get()
        detail = reverse("admin:guantou_usagesignalgroup_change", args=[group.pk])
        action = {"decision": "coexist", "group_id": str(group.pk)}
        self.client.force_login(other)
        self.assertNotContains(self.client.get(path), self.entry.summary)
        self.assertEqual(self.client.post(path, action).status_code, 403)
        group.refresh_from_db()
        self.assertEqual(group.decision, "open")
        self.client.force_login(local)
        page = self.client.get(path)
        self.assertContains(page, self.entry.summary, count=1)
        action["revision"] = page.context_data["page"][0].revision
        response = self.client.get(detail)
        self.assertContains(response, "同音 3 人")
        self.assertContains(response, "<audio")
        self.assertNotContains(response, "voter-")
        self.assertEqual(self.client.post(path, action).status_code, 302)
        group.refresh_from_db()
        self.assertEqual(group.reviewed_by_id, local.pk)
        self.client.post(path, {**action, "decision": "dismiss"})
        group.refresh_from_db()
        self.assertEqual(
            group.decision, "coexist"
        )  # stale page cannot override a decision

        self.assertTrue(
            LogEntry.objects.filter(object_id=str(group.pk), user=local).exists()
        )
        self.assertEqual(
            self.fetch(entries=True)["results"][0]["regions"][0]["status"], "coexist"
        )
        for decision in ("subregions", "audio", "dismiss", "open"):
            self.client.force_login(local)
            page = self.client.get(path, {"closed": "1"})
            action["revision"] = page.context_data["page"][0].revision
            self.assertEqual(
                self.client.post(path, {**action, "decision": decision}).status_code,
                302,
            )
            results = self.fetch(entries=True)["results"]
            if decision in ("subregions", "audio"):
                self.assertEqual(
                    results,
                    [
                        {
                            "entry_id": self.entry.pk,
                            "regions": [],
                            "mine": [],
                            "requests": [
                                {
                                    "dialect": {
                                        "id": self.area.pk,
                                        "name": self.area.name,
                                    },
                                    "kind": decision,
                                }
                            ],
                        }
                    ],
                )
            else:
                self.assertEqual(results, [])
        self.assertEqual(UsageSignal.objects.count(), 5)
