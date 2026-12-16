from datetime import timedelta

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from files.recording_media import media_url
from rest_framework.test import APIClient

from siteconfig.models import RegionalGrant

from .legacy_import import resolve_dialect
from .models import (
    AdministrativePlace,
    Dialect,
    LocationAccess,
    Recording,
    RecordingLocation,
    RecordingMedia,
)

LOCATION = {
    "latitude": 0.123456,
    "longitude": 0.654321,
    "accuracy_m": 12.5,
    "crs": "WGS84",
}


@override_settings(
    RECORDING_LOCATION_KEY="19" * 32, BOX_STATION_ROOTS={"pxm": "闽.莆仙"}
)
class RecordingPlacePrivacyTests(TestCase):
    def setUp(self):
        self.scope = resolve_dialect("闽.莆仙")
        self.putian = resolve_dialect("闽.莆仙.莆田")
        self.city = Dialect.objects.create(name="合成点", code="合成点", parent=self.putian)
        self.xianyou = resolve_dialect("闽.莆仙.仙游")
        self.owner = User.objects.create_user(username="location-owner")
        self.place = AdministrativePlace.objects.create(
            code="privacy-test-town",
            name="合成镇",
            full_name="合成县合成镇",
            level=AdministrativePlace.Level.TOWN,
            coverage=self.scope,
            latitude=0.1,
            longitude=0.6,
        )
        self.place.dialects.add(self.xianyou)
        self.owner_api = self.api(self.owner)

    @staticmethod
    def api(user=None):
        client = APIClient()
        if user:
            client.force_authenticate(user)
        return client

    def payload(self, **overrides):
        media = RecordingMedia.objects.create(
            owner=self.owner, duration_ms=800, content=b"fake-audio"
        )
        return {
            "audio_url": media_url(media.pk),
            "usage_dialect_id": self.city.pk,
            "recorded_place_id": self.place.pk,
            "publication_consent": "public-display-v1",
            "speaker_consent_source": "self",
            "original_gloss": "测试乡音",
            "private_location": {**LOCATION, "consent": True},
            **overrides,
        }

    def submit(self, **overrides):
        response = self.owner_api.post(
            "/recordings/", self.payload(**overrides), format="json"
        )
        self.assertEqual(response.status_code, 201, response.json())
        return Recording.objects.get(pk=response.json()["id"]), response

    @staticmethod
    def private_url(recording):
        return f"/recordings/{recording.pk}/private-location/"

    def grant(self, user, region, role=RegionalGrant.Role.LOCATION, *, expired=False):
        return RegionalGrant.objects.create(
            user=user,
            dialect=region,
            role=role,
            reason="精确位置权限回归测试",
            valid_until=timezone.now() + timedelta(days=-1 if expired else 1),
        )

    def assert_no_coordinates(self, response):
        data = response.content.decode("utf-8")
        for unwanted in (
            "private_location",
            "private_observation",
            "has_location",
            "ciphertext",
            "latitude",
            "longitude",
            "accuracy_m",
            str(LOCATION["latitude"]),
            str(LOCATION["longitude"]),
        ):
            self.assertNotIn(unwanted, data)

    def test_owner_submission_encrypts_location_and_only_admin_place_is_public(self):
        recording, response = self.submit()
        self.assert_no_coordinates(response)
        self.assertEqual(recording.usage_dialect_id, self.city.pk)
        self.assertEqual(recording.recorded_place_id, self.place.pk)
        self.assertEqual(
            response.json()["recorded_place"]["full_name"], self.place.full_name
        )

        stored = RecordingLocation.objects.get(recording=recording)
        self.assertEqual(stored.owner_id, self.owner.pk)
        encrypted = bytes(stored.ciphertext)
        self.assertGreater(len(encrypted), 28)
        self.assertNotIn(b"WGS84", encrypted)
        self.assertNotIn(str(LOCATION["latitude"]).encode(), encrypted)
        duplicate, _ = self.submit()
        self.assertNotEqual(encrypted, bytes(duplicate.private_observation.ciphertext))

        read = self.owner_api.get(self.private_url(recording))
        self.assertEqual(read.status_code, 200)
        self.assertEqual(read.json(), LOCATION)
        self.assertIn("no-store", read["Cache-Control"])
        self.assertEqual(
            LocationAccess.objects.get(recording=recording).actor, self.owner
        )

        Recording.objects.filter(pk=recording.pk).update(
            status=Recording.Status.PUBLISHED, visibility=True
        )
        public = self.api()
        for url in ("/recordings/", f"/recordings/{recording.pk}/"):
            result = public.get(url)
            self.assertEqual(result.status_code, 200)
            self.assert_no_coordinates(result)
            self.assertIn(self.place.full_name.encode(), result.content)
            self.assert_no_coordinates(self.owner_api.get(url))
        self.assertIn(public.get(self.private_url(recording)).status_code, (401, 403))

    def test_revoke_and_withdraw_erase_location_without_erasing_administrative_place(
        self,
    ):
        recording, _ = self.submit()
        self.assertEqual(
            self.owner_api.delete(self.private_url(recording)).status_code, 204
        )
        self.assertEqual(
            self.owner_api.get(self.private_url(recording)).status_code, 404
        )
        recording.refresh_from_db()
        self.assertEqual(recording.recorded_place_id, self.place.pk)
        self.assertEqual(recording.status, Recording.Status.DRAFT)
        self.assertFalse(RecordingLocation.objects.filter(recording=recording).exists())
        self.assertEqual(LocationAccess.objects.get(recording=recording).event, "erase")

        recording, _ = self.submit()
        result = self.owner_api.post(f"/recordings/{recording.pk}/withdraw/")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["status"], Recording.Status.WITHDRAWN)
        self.assertFalse(RecordingLocation.objects.filter(recording=recording).exists())
        self.assertEqual(
            self.owner_api.get(self.private_url(recording)).status_code, 404
        )
        self.assertEqual(LocationAccess.objects.get(recording=recording).event, "erase")

    def test_sensitive_role_is_scoped_expiring_and_read_only(self):
        recording, _ = self.submit()
        url = self.private_url(recording)
        reviewer = User.objects.create_user(username="ordinary-reviewer", is_staff=True)
        manager = User.objects.create_user(username="ordinary-manager", is_staff=True)
        superuser = User.objects.create_superuser(username="ordinary-root")
        guest = User.objects.create_user(username="location-nonstaff")
        authorized = User.objects.create_user(
            username="location-authorized", is_staff=True
        )
        misplaced = User.objects.create_user(
            username="location-other-region", is_staff=True
        )
        expired = User.objects.create_user(username="location-expired", is_staff=True)
        self.grant(reviewer, self.putian, RegionalGrant.Role.RECORDING)
        self.grant(manager, self.putian, RegionalGrant.Role.MANAGER)
        self.grant(guest, self.putian)
        live_grant = self.grant(authorized, self.putian)
        self.grant(misplaced, self.xianyou)
        self.grant(expired, self.putian, expired=True)
        for unauthorized in (reviewer, manager, superuser, guest, misplaced, expired):
            with self.subTest(user=unauthorized.username):
                self.assertEqual(self.api(unauthorized).get(url).status_code, 404)
        self.assertFalse(LocationAccess.objects.exists())
        self.assertEqual(self.api(authorized).get(url).json(), LOCATION)
        self.assertEqual(self.api(authorized).delete(url).status_code, 403)
        self.assertEqual(LocationAccess.objects.count(), 1)
        self.assertTrue(RecordingLocation.objects.filter(recording=recording).exists())
        live_grant.valid_until = timezone.now() - timedelta(seconds=1)
        live_grant.save(update_fields=["valid_until"])
        self.assertEqual(self.api(authorized).get(url).status_code, 404)

    def test_rejects_malformed_consent_coordinates_and_out_of_station_place(self):
        for override in (
            {"consent": False},
            {"consent": "true"},
            {"crs": "GCJ02"},
            {"latitude": 90.1},
            {"longitude": -180.1},
            {"latitude": True},
            {"longitude": "0.654321"},
            {"accuracy_m": -1},
        ):
            with self.subTest(override=override):
                response = self.owner_api.post(
                    "/recordings/",
                    self.payload(
                        private_location={**LOCATION, "consent": True, **override}
                    ),
                    format="json",
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("private_location", response.json()["data"])
        other_place = AdministrativePlace.objects.create(
            code="privacy-test-outside",
            full_name="莆仙站外行政地",
            name="站外",
            level="town",
            coverage=self.scope.parent,
        )
        response = self.owner_api.post(
            "/recordings/",
            self.payload(recorded_place_id=other_place.pk),
            format="json",
            HTTP_X_BOX_STATION="pxm",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("recorded_place_id", response.json()["data"])
        self.assertFalse(RecordingLocation.objects.exists())
        self.assertFalse(Recording.objects.filter(recorder=self.owner).exists())

        optional = self.payload(recorded_place_id=None)
        optional.pop("private_location")
        response = self.owner_api.post("/recordings/", optional, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["recorded_place"])
        self.assertFalse(RecordingLocation.objects.exists())

    def test_django_admin_only_decrypts_audited_authorized_detail(self):
        recording, _ = self.submit()
        observation = recording.private_observation
        detail = reverse(
            "admin:guantou_recordinglocation_change", args=[observation.pk]
        )
        index = reverse("admin:guantou_recordinglocation_changelist")
        staff = User.objects.create_user(username="location-auditor", is_staff=True)
        self.grant(staff, self.putian)
        superuser = User.objects.create_superuser(username="ungranted-root")
        client = Client()

        client.force_login(superuser)
        self.assertEqual(client.get(detail).status_code, 403)
        self.assertFalse(LocationAccess.objects.exists())
        client.force_login(staff)
        self.assertNotContains(client.get(index), str(LOCATION["latitude"]))
        self.assertFalse(LocationAccess.objects.exists())
        read = client.get(detail)
        self.assertContains(read, str(LOCATION["latitude"]))
        self.assertIn("no-store", read["Cache-Control"])
        self.assertEqual(LocationAccess.objects.get(recording=recording).actor, staff)
