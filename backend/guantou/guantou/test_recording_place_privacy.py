import sqlite3
from contextlib import closing
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import connection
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
    LocalPlace,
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
        self.city = Dialect.objects.create(
            name="合成点", code="合成点", parent=self.putian
        )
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
            self.assertNotIn(self.place.full_name.encode(), result.content)
            self.assert_no_coordinates(self.owner_api.get(url))
        detail = public.get(f"/recordings/{recording.pk}/", {"include_place": "true"})
        self.assertTrue(detail.json()["has_recorded_place"])
        self.assertEqual(
            detail.json()["recorded_place"]["full_name"], self.place.full_name
        )
        self.assert_no_coordinates(detail)
        self.assertNotIn(
            self.place.full_name.encode(),
            public.get("/recordings/", {"include_place": "true"}).content,
        )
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

    def local_places(self):
        village = LocalPlace.objects.create(
            town=self.place,
            code="internal-v",
            name="示范村",
            level="village",
            statistical_code="350322999201",
            source="村社名录",
            source_version="2026",
        )
        hamlet = LocalPlace.objects.create(
            town=self.place,
            parent=village,
            code="internal-n",
            name="小村",
            level="natural_village",
        )
        return village, hamlet

    def test_local_directory_lazy_scoped_and_independent_of_recordings(self):
        village, hamlet = self.local_places()
        village.dialects.add(self.city, self.xianyou, self.scope.parent)
        self.place.administrative_code = "350322999"
        self.place.administrative_source = "区划名录"
        self.place.administrative_source_version = "2026"
        self.place.latitude = self.place.longitude = None
        self.place.save()
        api = self.api()
        station = {"HTTP_X_BOX_STATION": "pxm"}
        places = api.get(
            "/lexicon/places/",
            {"include_mapping": "true", "dialect_id": self.xianyou.pk},
            **station,
        ).json()["results"]
        self.assertEqual(places[0]["administrative_code"], "350322999")
        self.assertEqual(places[0]["code"], "privacy-test-town")
        self.assertIsNone(places[0]["longitude"])
        path = "/recordings/local-places/"
        self.assertEqual(api.get(path).status_code, 400)
        rows = api.get(path, {"town_id": self.place.pk}, **station).json()
        self.assertTrue(rows["private_storage_enabled"])
        self.assertEqual(len(rows["results"]), 1)
        row = rows["results"][0]
        self.assertEqual(row["id"], village.pk)
        self.assertTrue(row["has_children"])
        self.assertNotIn("longitude", row)
        self.assertNotIn("code", row)
        self.assertCountEqual(row["dialect_ids"], [self.city.pk, self.xianyou.pk])
        self.assertEqual(
            api.get(path, {"dialect_id": self.city.pk}, **station).json()["results"],
            [row],
        )
        self.assertEqual(
            api.get(path, {"dialect_id": self.scope.parent_id}, **station).json()[
                "results"
            ],
            [],
        )
        params = {"town_id": self.place.pk, "parent_id": village.pk}
        self.assertEqual(
            api.get(path, params, **station).json()["results"][0]["id"], hamlet.pk
        )
        village.is_active = False
        village.save()
        self.assertEqual(api.get(path, params, **station).json()["results"], [])

    def test_private_village_without_gps_separate_from_public_town(self):
        village, hamlet = self.local_places()
        village.dialects.add(self.xianyou)
        rec, response = self.submit(
            recorded_place_id=None,
            private_location={"consent": True, "local_place_id": hamlet.pk},
        )
        self.assert_no_coordinates(response)
        self.assertNotIn("local_place", response.content.decode())
        self.assertFalse(response.json()["has_recorded_place"])
        self.assertIsNone(rec.recorded_place_id)
        self.assertEqual(rec.usage_dialect_id, self.city.pk)
        self.assertNotIn(
            hamlet.name.encode(), bytes(rec.private_observation.ciphertext)
        )
        Recording.objects.filter(pk=rec.pk).update(
            status=Recording.Status.PUBLISHED, visibility=True
        )
        detail = self.api().get(f"/recordings/{rec.pk}/", {"include_place": "true"})
        self.assertIsNone(detail.json()["recorded_place"])
        self.assertNotIn(hamlet.name.encode(), detail.content)
        self.assertNotIn(village.name.encode(), detail.content)
        self.assertFalse(LocationAccess.objects.exists())
        private = self.owner_api.get(self.private_url(rec)).json()
        self.assertEqual(private["local_place"]["full_name"], hamlet.full_name)
        self.assertNotIn("latitude", private)
        staff = User.objects.create_user("private-local", is_staff=True)
        self.grant(staff, self.putian)
        admin = Client()
        admin.force_login(staff)
        response = admin.get(
            reverse(
                "admin:guantou_recordinglocation_change",
                args=[rec.private_observation.pk],
            )
        )
        self.assertContains(response, hamlet.full_name)
        self.assertNotContains(response, "WGS84")
        self.assertEqual(LocationAccess.objects.count(), 2)
        self.assertEqual(self.owner_api.delete(self.private_url(rec)).status_code, 204)
        self.assertEqual(self.api(staff).get(self.private_url(rec)).status_code, 404)
        self.assertEqual(LocationAccess.objects.filter(event="erase").count(), 1)

    def test_local_observation_must_be_consented_active_consistent_and_in_scope(self):
        village, hamlet = self.local_places()
        payload = {"consent": True, "local_place_id": hamlet.pk}

        def submit_private(**extra):
            return self.owner_api.post(
                "/recordings/",
                self.payload(private_location={**payload, **extra}),
                format="json",
                HTTP_X_BOX_STATION="pxm",
            )

        self.assertEqual(submit_private(consent=False).status_code, 400)
        self.assertEqual(submit_private(latitude=12).status_code, 400)
        with self.settings(RECORDING_LOCATION_KEY=""):
            self.assertEqual(submit_private().status_code, 400)
        town = AdministrativePlace.objects.create(
            code="elsewhere",
            level="town",
            coverage=self.scope,
            name="其他镇",
            full_name="其他镇",
        )
        self.assertEqual(
            self.owner_api.post(
                "/recordings/",
                self.payload(recorded_place_id=town.pk, private_location=payload),
                format="json",
            ).status_code,
            400,
        )
        self.place.coverage = self.scope.parent
        self.place.save()
        self.assertEqual(
            self.owner_api.post(
                "/recordings/",
                self.payload(recorded_place_id=None, private_location=payload),
                format="json",
                HTTP_X_BOX_STATION="pxm",
            ).status_code,
            400,
        )
        self.place.coverage = self.scope
        self.place.save()
        village.is_active = False
        village.save()
        self.assertEqual(submit_private().status_code, 400)
        self.assertFalse(RecordingLocation.objects.exists())
        village.is_active = True
        village.save()
        self.assertEqual(submit_private(**LOCATION).status_code, 201)

    def test_source_required_for_official_codes(self):
        village, hamlet = self.local_places()
        village.source_version = ""
        with self.assertRaises(ValidationError):
            village.full_clean()
        self.place.administrative_code = "350322999"
        with self.assertRaises(ValidationError):
            self.place.full_clean()
        hamlet.parent = None
        with self.assertRaises(ValidationError):
            hamlet.full_clean()

    def test_local_name_search_resolves_homonyms_and_can_narrow_by_parent(self):
        village, hamlet = self.local_places()
        town = AdministrativePlace.objects.create(
            code="other-test-town",
            name="另一个镇",
            full_name="仙游县另一个镇",
            level="town",
            coverage=self.scope,
        )
        other = LocalPlace.objects.create(
            town=town,
            level="community",
            name=hamlet.name,
            code="other-hamlet",
        )

        def find(**params):
            data = (
                self.api()
                .get(
                    "/recordings/local-places/",
                    {"q": hamlet.name, **params},
                    HTTP_X_BOX_STATION="pxm",
                )
                .json()
            )
            return [(item["town_code"], item["full_name"]) for item in data["results"]]

        original = (self.place.code, hamlet.full_name)
        self.assertCountEqual(find(), [original, (town.code, other.full_name)])
        self.assertEqual(find(town_id=self.place.pk), [original])
        self.assertEqual(find(parent_id=village.pk), [original])
        self.assertEqual(find(parent_id=village.pk, town_id=town.pk), [])
        town.coverage = self.scope.parent
        town.save()
        self.assertEqual(find(), [original])
        village.is_active = False
        village.save()
        self.assertEqual(find(), [])

    def test_name_search_is_bounded_and_contains_no_recording_metadata(self):
        LocalPlace.objects.bulk_create(
            [
                LocalPlace(
                    town=self.place,
                    level="village",
                    name=f"测试村{i}",
                    code=f"internal-{i}",
                )
                for i in range(42)
            ]
        )
        path = "/recordings/local-places/"
        self.assertEqual(self.api().get(path, {"q": " 村 "}).status_code, 400)
        response = self.api().get(path, {"q": " 测试 "})
        self.assertEqual(len(response.json()["results"]), 40)
        for word in (
            "recording_id",
            "recorder",
            "recorded_place",
            "private_location",
            "latitude",
            "longitude",
        ):
            self.assertNotIn(word, response.content.decode())

    def test_standalone_sqlite_can_check_and_enforce_sourced_codes(self):
        village, _ = self.local_places()
        self.place.administrative_code = "350322999"
        self.place.administrative_source = "区划名录"
        self.place.administrative_source_version = "2026"
        self.place.full_clean()
        self.place.save()
        village.full_clean()
        with closing(
            sqlite3.connect(":memory:")
        ) as independent, connection.cursor() as cursor:
            # Copy just the two synthetic directory tables, without Django's connection hooks.
            for table in ("guantou_administrativeplace", "guantou_localplace"):
                cursor.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=%s",
                    [table],
                )
                independent.execute(cursor.fetchone()[0])
                cursor.execute(f"SELECT * FROM {table}")
                placeholders = ",".join("?" for _ in cursor.description)
                independent.executemany(
                    f"INSERT INTO {table} VALUES ({placeholders})", cursor.fetchall()
                )
            self.assertEqual(
                independent.execute("PRAGMA integrity_check").fetchall(), [("ok",)]
            )
            for code in ("350322", "35032299A", "３５０３２２９９９"):
                self.place.administrative_code = code
                with self.assertRaises(ValidationError):
                    self.place.full_clean(validate_constraints=False)
                with self.assertRaises(sqlite3.IntegrityError):
                    independent.execute(
                        "UPDATE guantou_administrativeplace SET administrative_code=?",
                        (code,),
                    )
            village.source_version = " 　	"
            with self.assertRaises(ValidationError):
                village.full_clean(validate_constraints=False)
            with self.assertRaises(sqlite3.IntegrityError):
                independent.execute(
                    "UPDATE guantou_localplace SET source_version=? WHERE id=?",
                    (village.source_version, village.pk),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                independent.execute(
                    "UPDATE guantou_localplace SET statistical_code='35032299920X' WHERE id=?",
                    (village.pk,),
                )
