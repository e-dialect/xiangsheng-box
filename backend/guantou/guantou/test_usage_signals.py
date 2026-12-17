from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from siteconfig.models import RegionalGrant, StationRule
from user.models import UserInfo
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


class SignalTests(TestCase):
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
            self.assertEqual(self.fetch(entries=True)["results"], [])
        self.assertEqual(UsageSignal.objects.count(), 5)
