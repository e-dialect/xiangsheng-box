from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import ProductProfile, ProductProfileRevision
from .product_profiles import publish_revision


@override_settings(
    BOX_STATION_ROOTS={"hill": "闽.莆仙", "bay": "闽.莆仙"},
    BOX_MINI_API_HOSTS={"mini.test": "hill"},
    BOX_STATION_HOSTS={"hill.test": "hill", "bay.test": "bay"},
    BOX_PRODUCT_PROFILE_ORIGINS={"https://legacy.test": "bay"},
    EMAIL_HOST_PASSWORD="synthetic-mail-marker",
    APP_SECRET="synthetic-application-marker",
)
class StationConfigurationTests(TestCase):
    def setUp(self):
        self.hill = ProductProfile.objects.create(key="hill")
        self.bay = ProductProfile.objects.create(key="bay")
        self.editor = User.objects.create_user("hill-editor", is_staff=True)
        self.editor.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="siteconfig",
                codename__in=[
                    "add_productprofilerevision",
                    "change_productprofilerevision",
                ],
            )
        )
        self.hill.editors.add(self.editor)
        self.client.force_login(self.editor)
        self.url = self.configure("hill")
        self.list_url = reverse("admin:siteconfig_productprofilerevision_changelist")
        self.api = "/site-settings/product-profile"
        self.values = {
            "base": "",
            "name": "山间乡音",
            "credit": "山间编辑组",
            "default_dialect": "闽.莆仙.仙游",
            "local_tools_dialect": "",
            "enabled_tools": ["quiz"],
            "home_sections": "地方工具",
            "featured": "",
        }

    def configure(self, key):
        return reverse("admin:siteconfig_station_configure", args=[key])

    def preview(self, revision):
        return reverse("admin:siteconfig_revision_preview", args=[revision.pk])

    def public(self, host="hill.test", **headers):
        return self.client.get(self.api, HTTP_HOST=host, secure=True, **headers).json()[
            "profile"
        ]

    def test_create_preview_publish_edit_restore_without_environment_changes(self):
        self.assertContains(self.client.get(self.list_url), self.url)
        self.assertContains(self.client.get(self.url), "保存草稿并预览")
        self.assertEqual(self.public()["key"], "general")
        response = self.client.post(self.url, self.values)
        first = self.hill.revisions.get()
        self.assertRedirects(response, self.preview(first))
        self.assertEqual(self.public()["key"], "general")
        self.client.post(response.url, {"action": "publish"})
        payload = self.public(HTTP_ORIGIN="https://legacy.test")
        self.assertEqual(payload["name"], self.values["name"])
        self.assertEqual(self.public("mini.test"), payload)
        self.assertEqual(payload["enabled_tools"], ["quiz"])
        self.assertEqual(payload["home_sections"], ["tools"])
        self.assertEqual(self.client.get(self.api + "/hill").json()["profile"], payload)
        self.assertContains(self.client.get(self.url), self.values["credit"])
        self.client.post(self.url, {**self.values, "name": "新版", "base": first.pk})
        second = self.hill.revisions.latest("pk")
        self.assertNotEqual(first.pk, second.pk)
        self.client.post(self.preview(second), {"action": "publish"})
        self.assertEqual(self.public()["name"], "新版")
        self.client.post(self.preview(first), {"action": "publish"})
        self.assertEqual(self.public(), payload)
        self.assertEqual(LogEntry.objects.filter(user=self.editor).count(), 5)

    def test_another_station_same_root_and_revoked_access(self):
        other = ProductProfileRevision.objects.create(profile=self.bay, name="海湾")
        publish_revision(other)
        self.assertEqual(self.public("legacy.test")["name"], "海湾")
        self.assertEqual(
            self.public("unregistered.test", HTTP_X_BOX_STATION="bay")["key"], "general"
        )
        self.assertNotContains(self.client.get(self.list_url), self.configure("bay"))
        for url in (self.configure("bay"), self.preview(other)):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, self.values).status_code, 404)
        self.assertEqual(Client().get(self.url).status_code, 302)
        self.assertEqual(
            self.client.post(self.url, {**self.values, "profile": "bay"}).status_code,
            400,
        )
        self.hill.editors.remove(self.editor)
        self.assertEqual(self.client.post(self.url, self.values).status_code, 404)
        self.assertFalse(self.hill.revisions.exists())
        self.assertEqual(self.bay.revisions.count(), 1)

    def test_stale_base_invalid_dialect_and_unexpected_credentials_do_not_write(self):
        active = ProductProfileRevision.objects.create(profile=self.hill, name="现行")
        publish_revision(active)
        self.assertContains(self.client.post(self.url, self.values), "线上版本已更改")
        invalid = {**self.values, "base": active.pk, "default_dialect": "闽"}
        self.assertContains(
            self.client.post(self.url, invalid), "请选择本站范围内的方言"
        )
        rejected = self.client.post(
            self.url, {**self.values, "APP_SECRET": "synthetic-input-marker"}
        )
        self.assertEqual(rejected.status_code, 400)
        invalid_base = self.client.post(
            self.url, {**self.values, "base": "synthetic-input-marker"}
        )
        self.assertEqual(invalid_base.status_code, 400)
        for response in (
            rejected,
            invalid_base,
            self.client.get(self.url),
            self.client.get(self.api, HTTP_HOST="hill.test"),
        ):
            self.assertNotIn(b"synthetic-", response.content)
        self.assertFalse(LogEntry.objects.filter(user=self.editor).exists())
        self.assertEqual(self.hill.revisions.count(), 1)

    def test_staff_without_model_permission_cannot_configure(self):
        self.editor.user_permissions.clear()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.values).status_code, 403)
        self.assertFalse(self.hill.revisions.exists())
