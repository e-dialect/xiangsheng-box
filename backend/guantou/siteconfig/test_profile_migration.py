from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission, User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import ProductProfile
from .product_profiles import profile_payload


@override_settings(BOX_STATION_ROOTS={})
class ProfilePublicationMigrationTests(TransactionTestCase):
    def test_existing_draft_requires_copy_and_new_preview(self):
        executor = MigrationExecutor(connection)
        leaves = executor.loader.graph.leaf_nodes()
        try:
            old = executor.migrate([("siteconfig", "0010_recording_places")]).apps
            profile, _ = old.get_model(
                "siteconfig", "ProductProfile"
            ).objects.get_or_create(key="box")
            live = profile.revisions.create(
                name="已上线", first_published_at=timezone.now()
            )
            profile.active_revision = live
            profile.save(update_fields=["active_revision"])
            old_draft = profile.revisions.create(name="迁移前草稿")
        finally:
            MigrationExecutor(connection).migrate(leaves)

        station = ProductProfile.objects.get(pk="box")
        self.assertEqual(profile_payload(station)["version"], live.pk)
        self.assertEqual(station.publication_version, 0)
        self.assertIsNone(station.revisions.get(pk=old_draft.pk).base_version)
        editor = User.objects.create_user("station-editor", is_staff=True)
        editor.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="siteconfig",
                codename__in=[
                    "add_productprofilerevision",
                    "change_productprofilerevision",
                ],
            )
        )
        station.editors.add(editor)
        self.client.force_login(editor)
        preview = "admin:siteconfig_revision_preview"
        old_url = reverse(preview, args=[old_draft.pk])
        page = self.client.get(old_url)
        self.assertContains(page, "复制为新草稿")
        self.assertNotContains(page, "发布此版本")
        self.assertFalse(LogEntry.objects.filter(user=editor).exists())
        self.client.post(old_url, {"action": "copy"})
        copy = station.revisions.latest("pk")
        self.assertNotEqual(copy.pk, old_draft.pk)
        self.assertEqual(copy.base_version, 0)
        url = reverse(preview, args=[copy.pk])
        page = self.client.get(url)
        self.assertContains(page, "迁移前草稿")
        self.assertContains(page, "发布此版本")
        station.refresh_from_db()
        self.assertEqual(station.active_revision_id, live.pk)
        self.client.post(
            url, {"action": "publish", "confirmation": page.context["confirmation"]}
        )
        station.refresh_from_db()
        self.assertEqual(station.publication_version, 1)
        self.assertEqual(profile_payload(station)["version"], copy.pk)
        self.assertIsNone(station.revisions.get(pk=old_draft.pk).first_published_at)
        self.assertEqual(LogEntry.objects.filter(user=editor).count(), 2)
