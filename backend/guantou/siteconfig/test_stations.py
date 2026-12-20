from datetime import timedelta
from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APITestCase
from guantou.models import Entry, Dialect, Recording, CuratorGrant
from guantou.v2_views import visible_entries_for_user, visible_recordings_for_user
from .models import ProductProfile, RegionalGrant, StationRule
from .stations import role_ids, root_for


class RegionTests(APITestCase):
    def setUp(self):
        self.root = root_for("pxm")
        self.far = Dialect.objects.create(name="异地", code="other-region")
        self.local = root_for("pxm").children.first()
        self.staff = User.objects.create_user("staff-test", is_staff=True)
        self.editor = User.objects.create_user("local-editor", is_staff=True)
        self.owner = User.objects.create_user("ordinary")
        self.profile = ProductProfile.objects.get_or_create(pk="pxm")[0]
        self.end = timezone.now() + timedelta(days=2)

    def test_staff_flag_does_not_open_private_items(self):
        row = Entry.objects.create(
            usage_dialect=self.far,
            summary="hidden",
            visibility=False,
            created_by=self.owner,
        )
        rec = Recording.objects.create(
            usage_dialect=self.far,
            recorder=self.owner,
            audio_url="https://example.test/audio.mp3",
            original_gloss="hidden",
            visibility=False,
        )
        self.assertFalse(
            visible_entries_for_user(self.staff).filter(pk=row.pk).exists()
        )
        self.assertFalse(
            visible_recordings_for_user(self.staff).filter(pk=rec.pk).exists()
        )
        self.assertTrue(visible_entries_for_user(self.owner).filter(pk=row.pk).exists())
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.get(f"/recordings/{rec.pk}/").status_code, 404)

    def test_pinned_station_and_mini_ceiling(self):
        self.client.credentials(
            HTTP_HOST="mp-api.pxm.example.invalid",
            HTTP_X_BOX_STATION="box",
            HTTP_X_BOX_PLATFORM="h5",
        )
        StationRule.objects.create(
            dialect=self.root,
            profile=self.profile,
            action="recording",
            platform="mp-weixin",
            enabled=False,
        )
        data = self.client.get("/site-settings/capabilities").json()["actions"]
        for action in ("recording", "comment_write", "article_write"):
            self.assertFalse(data[action])
        self.assertTrue(data["entry_create"])
        row = Entry.objects.create(
            usage_dialect=self.far, summary="other", visibility=True
        )
        self.assertEqual(self.client.get(f"/entries/{row.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/dialects/{self.far.pk}/").status_code, 404)
        self.client.credentials(HTTP_HOST="api.pxm.example.invalid")
        self.assertTrue(
            self.client.get("/site-settings/capabilities").json()["actions"][
                "recording"
            ]
        )

    def test_subdelegation_is_limited_and_revocable(self):
        parent = RegionalGrant.objects.create(
            dialect=self.root,
            role="manager",
            user=self.staff,
            reason="地区维护",
            valid_until=self.end,
        )
        request = RequestFactory().post("/admin/")
        request.user = self.staff
        manager = admin.site._registry[RegionalGrant]

        def issue(node, role, until):
            obj = RegionalGrant(
                user=self.editor,
                dialect=node,
                role=role,
                reason="测试",
                valid_until=until,
            )
            manager.save_model(request, obj, None, False)
            return obj

        for params in [
            (self.far, "tools", self.end),
            (self.local, "issuer", self.end),
            (self.root, "editor", self.end + timedelta(hours=1)),
        ]:
            with self.assertRaises(PermissionDenied):
                issue(*params)
        delegated = issue(self.local, "recording", self.end)
        self.assertEqual(delegated.parent_id, parent.pk)
        self.assertIn(self.local.pk, role_ids(self.editor, "recording"))
        self.assertNotIn(self.far.pk, role_ids(self.editor, "recording"))
        parent.delete()
        self.assertIsNotNone(
            CuratorGrant.objects.get(pk=delegated.curator_id).revoked_at
        )
        self.assertFalse(role_ids(self.editor, "recording"))

    def test_audio_widget_uses_moderated_source(self):
        recording = Recording(
            status="published",
            visibility=True,
            audio_url="https://example.test/audio.mp3",
        )
        widget = admin.site._registry[Recording].player(recording)
        self.assertIn("<audio controls", widget)
        recording.visibility = False
        self.assertNotIn("audio.mp3", admin.site._registry[Recording].player(recording))
