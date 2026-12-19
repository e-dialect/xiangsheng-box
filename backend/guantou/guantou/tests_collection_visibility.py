from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APITestCase
from siteconfig.stations import root_for

from .models import (
    Collection,
    CollectionEntry,
    CollectionRecording,
    CuratorGrant,
    Dialect,
    Entry,
    Recording,
    RecordingEntryLink,
    RecordingMedia,
)


class CollectionVisibilityTests(APITestCase):
    """The collection, its members and the viewer have independent permissions."""

    def setUp(self):
        self.owner = User.objects.create_user("collector")
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.admin = User.objects.create_user("admin", is_superuser=True, is_staff=True)
        self.local = root_for("pxm")
        self.away = Dialect.objects.create(name="异地方言", code="remote-box")
        self.entry = Entry.objects.create(
            summary="私有词",
            usage_dialect=self.local,
            created_by=self.owner,
            visibility=False,
        )
        self.audio = Recording.objects.create(
            original_gloss="私有录音",
            usage_dialect=self.local,
            recorder=self.owner,
            audio_url="https://example.invalid/private.mp3",
            visibility=False,
        )
        self.box = Collection.objects.create(owner=self.owner, title="个人目录")
        self.url = f"/collections/{self.box.pk}/"
        self.client.force_authenticate(self.owner)

    def detail(self, viewer):
        self.client.force_authenticate(viewer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_author_can_reopen_and_manage_private_only_collections(self):
        self.client.credentials(HTTP_X_BOX_STATION="pxm")
        for action, payload, key in (
            ("entries", {"entry_id": self.entry.pk}, "sections"),
            ("recordings", {"recording_id": self.audio.pk}, "pending"),
        ):
            with self.subTest(item=action):
                item = self.client.post(self.url + action + "/", payload)
                self.assertEqual(item.status_code, 200, item.data)
                for station in ("box", "pxm"):
                    self.client.credentials(HTTP_X_BOX_STATION=station)
                    mine = self.client.get("/collections/", {"mine": "true"})
                    self.assertEqual(
                        [row["id"] for row in mine.data["results"]], [self.box.pk]
                    )
                    detail = self.detail(self.owner)
                    self.assertTrue(detail["editable"])
                    member = "entry" if key == "sections" else "recording"
                    self.assertEqual(
                        detail[key][0][member]["publication_state"], "private"
                    )
                self.assertEqual(
                    self.client.patch(self.url, {"title": action}).status_code, 200
                )
                remove = self.client.delete(f"{self.url}{action}/{item.data['id']}/")
                self.assertEqual(remove.status_code, 204)
        self.client.post(self.url + "entries/", {"entry_id": self.entry.pk})
        self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertTrue(Entry.objects.filter(pk=self.entry.pk).exists())

    def test_public_box_respects_item_authority_and_revocation(self):
        self.box.is_public = True
        self.box.save()
        public = Entry.objects.create(summary="公开词", usage_dialect=self.local)
        RecordingEntryLink.objects.create(entry=public, recording=self.audio)
        self.client.post(self.url + "entries/", {"entry_id": self.entry.pk})
        self.client.post(
            self.url + "recordings/",
            {"entry_id": public.pk, "recording_id": self.audio.pk},
        )
        grant = CuratorGrant.objects.create(
            user=self.staff, dialect=self.local, role=CuratorGrant.Role.REGIONAL
        )
        for station in ("pxm", "box"):
            self.client.credentials(HTTP_X_BOX_STATION=station)
            for viewer in (self.owner, self.admin, self.staff):
                detail = self.detail(viewer)
                self.assertEqual(detail["editable"], viewer == self.owner)
                hidden, shown = detail["sections"]
                self.assertEqual(hidden["entry"]["publication_state"], "private")
                self.assertEqual(shown["entry"]["publication_state"], "public")
                self.assertEqual(
                    shown["recordings"][0]["recording"]["publication_state"], "private"
                )
            self.assertEqual(
                self.client.patch(self.url, {"is_public": False}).status_code, 403
            )
        grant.revoked_at = timezone.now()
        grant.save()
        for viewer in (self.staff, None):
            for station in ("box", "pxm"):
                self.client.credentials(HTTP_X_BOX_STATION=station)
                detail = self.detail(viewer)
                self.assertEqual(
                    (detail["entry_count"], detail["recording_count"]), (1, 0)
                )
                self.assertEqual(detail["sections"][0]["recordings"], [])
                self.assertNotIn("unavailable_count", detail)
                self.assertNotIn("私有词", str(detail))
                self.assertNotIn(self.audio.audio_url, str(detail))

    def test_private_submission_controls_generated_entry_and_pending_recording(self):
        media = RecordingMedia.objects.create(
            owner=self.owner,
            generated_entry=self.entry,
            content=b"test",
            duration_ms=100,
        )
        self.entry.visibility = True
        self.entry.save()
        self.audio.media = media
        self.audio.publication_consent = "public-display-v1"
        self.audio.save()
        self.box.is_public = True
        self.box.save()
        CollectionEntry.objects.create(collection=self.box, entry=self.entry)
        CollectionRecording.objects.create(collection=self.box, recording=self.audio)
        self.client.credentials(HTTP_X_BOX_STATION="pxm")
        for user in (self.owner, self.admin):
            detail = self.detail(user)
            self.assertEqual(
                detail["sections"][0]["entry"]["publication_state"], "pending"
            )
            self.assertEqual(
                detail["pending"][0]["recording"]["publication_state"], "pending"
            )
        for state in (Recording.Status.REJECTED, Recording.Status.WITHDRAWN):
            self.audio.status = state
            self.audio.save(update_fields=["status"])
            detail = self.detail(self.owner)
            self.assertEqual(detail["sections"][0]["entry"]["publication_state"], state)
            self.assertEqual(
                detail["pending"][0]["recording"]["publication_state"], state
            )
        CuratorGrant.objects.create(user=self.staff, role=CuratorGrant.Role.LEXICAL)
        for user in (None, self.staff):
            detail = self.detail(user)
            self.assertEqual(detail["sections"], [])
            self.assertEqual(detail["pending"], [])

    def test_public_recording_does_not_make_another_regions_private_entry_visible(self):
        self.box.is_public = True
        self.box.save()
        self.audio.visibility = True
        self.audio.save()
        self.entry.usage_dialect = self.away
        self.entry.save()
        public = Entry.objects.create(usage_dialect=self.local, summary="本地词")
        RecordingEntryLink.objects.create(
            recording=self.audio, entry=public, review_reason="内部核查意见"
        )
        RecordingEntryLink.objects.create(
            recording=self.audio, entry=self.entry, role=RecordingEntryLink.Role.MENTION
        )
        CollectionEntry.objects.create(collection=self.box, entry=self.entry)
        section = CollectionEntry.objects.create(collection=self.box, entry=public)
        CollectionRecording.objects.create(
            collection=self.box, section=section, recording=self.audio
        )
        CuratorGrant.objects.create(
            user=self.staff, dialect=self.local, role=CuratorGrant.Role.REGIONAL
        )
        for viewer in (None, self.staff):
            detail = self.detail(viewer)
            self.assertEqual(detail["entry_count"], 1)
            recording = detail["sections"][0]["recordings"][0]
            self.assertEqual(recording["recording"]["publication_state"], "public")
            self.assertNotIn("私有词", str(recording))
            self.assertNotIn("内部核查意见", str(recording))
            self.assertNotIn("私有词", str(detail))
            relations = self.client.get(
                "/recording-entry-links/", {"recording_id": self.audio.pk}
            ).data["results"]
            self.assertEqual(len(relations), 1)
            self.assertNotIn("review_reason", relations[0])
            self.assertNotIn("私有词", str(relations))
        self.assertIn("no-store", self.client.get(self.url)["Cache-Control"])

    def test_picker_includes_an_authorized_submission_only_for_its_visible_entry(self):
        self.audio.media = RecordingMedia.objects.create(
            owner=self.owner,
            generated_entry=self.entry,
            content=b"test",
            duration_ms=100,
        )
        self.audio.publication_consent = "public-display-v1"
        self.audio.save()
        RecordingEntryLink.objects.create(entry=self.entry, recording=self.audio)
        options = {"entry_id": self.entry.pk, "for_collection": "true"}
        self.assertFalse(self.client.get("/recordings/").data["results"])
        for user in (self.owner, self.admin, self.staff, None):
            self.client.force_authenticate(user)
            entries = self.client.get(
                "/entries/", {"for_collection": "true", "search": self.entry.summary}
            ).data["results"]
            clips = self.client.get("/recordings/", options).data["results"]
            if user in (self.owner, self.admin):
                self.assertEqual(entries[0]["publication_state"], "pending")
                self.assertEqual(clips[0]["publication_state"], "pending")
                self.assertEqual(
                    clips[0]["entry_links"][0]["publication_state"], "pending"
                )
            else:
                self.assertEqual(entries, [])
                self.assertEqual(clips, [])
        self.audio.status = Recording.Status.PUBLISHED
        self.audio.visibility = True
        self.audio.save()
        self.entry.visibility = True
        self.entry.save()
        result = self.client.get("/recordings/", options).data["results"]
        self.assertEqual(result[0]["publication_state"], "public")
        self.assertEqual(result[0]["entry_links"][0]["publication_state"], "public")

    def test_collection_ownership_never_grants_access_to_another_users_hidden_material(
        self,
    ):
        self.entry.created_by = self.staff
        self.entry.save()
        self.audio.recorder = self.staff
        self.audio.save()
        CollectionEntry.objects.create(collection=self.box, entry=self.entry)
        CollectionRecording.objects.create(collection=self.box, recording=self.audio)
        self.client.credentials(HTTP_X_BOX_STATION="pxm")
        result = self.detail(self.owner)
        self.assertTrue(result["editable"])
        self.assertEqual(result["unavailable_count"], 2)
        self.assertEqual(result["sections"], [])
        self.assertEqual(result["pending"], [])
        self.assertEqual(
            self.client.post(
                self.url + "entries/", {"entry_id": self.entry.pk}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                self.url + "recordings/", {"recording_id": self.audio.pk}
            ).status_code,
            404,
        )
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(
            self.client.get("/collections/", {"mine": "true"}).data["results"], []
        )

    def test_hidden_entry_cannot_be_inferred_from_recording_search(self):
        self.audio.visibility = True
        self.audio.save()
        RecordingEntryLink.objects.create(recording=self.audio, entry=self.entry)
        for user in (None, self.staff):
            self.client.force_authenticate(user)
            for params in (
                {"entry_id": self.entry.pk},
                {"entry_id": self.entry.pk, "for_collection": "true"},
                {"role": "primary"},
                {"search": self.entry.summary},
                {"has_entry": "true"},
            ):
                self.assertEqual(
                    self.client.get("/recordings/", params).data["count"], 0, params
                )
            rows = self.client.get("/recordings/", {"has_entry": "false"}).data[
                "results"
            ]
            self.assertEqual(rows[0]["entry_links"], [])
        self.client.force_authenticate(self.owner)
        params = {
            "entry_id": self.entry.pk,
            "search": self.entry.summary,
            "has_entry": "true",
        }
        self.assertEqual(self.client.get("/recordings/", params).data["count"], 1)
        self.assertEqual(
            self.client.get("/recordings/", {"entry_id": "invalid"}).status_code, 400
        )
