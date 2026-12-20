from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission, User
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from guantou.models import Entry

from .models import ProductProfile, ProductProfileRevision
from .product_profiles import publish_revision
from .stations import root_for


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
            "base_version": "0",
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

    def edit(self, name):
        page = self.client.get(self.url)
        return dict(
            self.values,
            name=name,
            base=page.context["base"],
            base_version=page.context["base_version"],
        )

    def confirm(self, revision, action="publish", *, preview=None):
        url = self.preview(revision)
        if preview is None:
            preview = self.client.get(url)
        return self.client.post(
            url,
            {"action": action, "confirmation": preview.context["confirmation"]},
            follow=True,
        )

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
        self.confirm(first)
        payload = self.public(HTTP_ORIGIN="https://legacy.test")
        self.assertEqual(payload["name"], self.values["name"])
        self.assertEqual(self.public("mini.test"), payload)
        self.assertEqual(payload["enabled_tools"], ["quiz"])
        self.assertEqual(payload["home_sections"], ["tools"])
        self.assertEqual(self.client.get(self.api + "/hill").json()["profile"], payload)
        self.assertContains(self.client.get(self.url), self.values["credit"])
        self.client.post(self.url, self.edit("新版"))
        second = self.hill.revisions.latest("pk")
        self.assertNotEqual(first.pk, second.pk)
        self.confirm(second)
        self.assertEqual(self.public()["name"], "新版")
        self.confirm(first, "restore")
        self.assertEqual(self.public(), payload)
        self.assertEqual(LogEntry.objects.filter(user=self.editor).count(), 5)

    def test_open_form_needs_a_fresh_base_even_when_same_revision_is_restored(self):
        original = self.hill.revisions.create(name="原版")
        self.confirm(original)
        old = self.edit("编辑中")
        self.assertEqual(old["base_version"], "1")
        other = self.hill.revisions.create(name="新版")
        self.confirm(other)
        self.confirm(original, "restore")
        before = LogEntry.objects.count()
        self.assertEqual(self.public()["version"], original.pk)
        for values in (old, {k: v for k, v in old.items() if k != "base_version"}):
            response = self.client.post(self.url, values)
            self.assertContains(response, "线上版本已更改")
            self.assertContains(response, 'value="编辑中"')
            self.assertEqual(
                response.context["base_version"], values.get("base_version", "")
            )
        self.assertEqual(self.hill.revisions.count(), 2)
        self.assertEqual(LogEntry.objects.count(), before)
        self.assertEqual(self.public()["name"], original.name)

        fresh = self.edit("恢复后再编辑")
        self.assertEqual(fresh["base"], old["base"])
        self.assertEqual(fresh["base_version"], "3")
        self.client.post(self.url, fresh)
        draft = self.hill.revisions.get(name=fresh["name"])
        self.assertEqual(draft.base_version, 3)
        self.assertEqual(self.public()["version"], original.pk)
        self.confirm(draft)
        self.hill.refresh_from_db()
        self.assertEqual(self.hill.publication_version, 4)
        self.assertEqual(self.public()["version"], draft.pk)
        self.assertEqual(self.public()["name"], fresh["name"])
        self.assertEqual(LogEntry.objects.count(), before + 2)

    def test_two_editors_must_preview_the_same_content_they_publish(self):
        self.client.post(self.url, self.values)
        draft = self.hill.revisions.get()
        old = self.client.get(self.preview(draft))
        self.assertContains(old, 'name="confirmation"')
        colleague = User.objects.create_user("other-editor", is_staff=True)
        colleague.user_permissions.set(self.editor.user_permissions.all())
        self.hill.editors.add(colleague)
        second = Client()
        second.force_login(colleague)
        edits = dict(self.values, name="另一位编辑的修改", _save="保存")
        edits.pop("base")
        edits.pop("base_version")
        change = reverse(
            "admin:siteconfig_productprofilerevision_change", args=[draft.pk]
        )
        self.assertEqual(second.post(change, edits).status_code, 302)
        before = LogEntry.objects.count()
        with self.assertRaisesMessage(ValidationError, "请重新预览"):
            publish_revision(draft)
        self.assertContains(self.confirm(draft, preview=old), "预览已失效")
        self.client.post(self.preview(draft), {"action": "publish"})
        self.assertEqual(self.public()["key"], "general")
        self.assertEqual(LogEntry.objects.count(), before)
        draft.refresh_from_db()
        self.assertIsNone(draft.first_published_at)
        self.confirm(draft)
        self.assertEqual(self.public()["name"], edits["name"])

    def test_old_draft_cannot_replace_new_publication_even_after_restoring_base(self):
        self.client.post(self.url, self.values)
        original = self.hill.revisions.get()
        self.confirm(original)
        for name in ("较早草稿", "较晚草稿"):
            self.client.post(self.url, self.edit(name))
        earlier = self.hill.revisions.get(name="较早草稿")
        later = self.hill.revisions.get(name="较晚草稿")
        preview = self.client.get(self.preview(earlier))
        self.confirm(later)
        before = LogEntry.objects.count()
        self.assertContains(self.confirm(earlier, preview=preview), "线上版本已更改")
        self.assertNotContains(self.client.get(self.preview(earlier)), "发布此版本")
        with self.assertRaises(ValidationError):
            publish_revision(earlier)
        self.confirm(original, "publish")
        self.assertEqual(self.public()["version"], later.pk)
        self.assertEqual(LogEntry.objects.count(), before)
        self.confirm(original, "restore")
        self.assertEqual(self.public()["version"], original.pk)
        self.assertContains(self.confirm(earlier, preview=preview), "线上版本已更改")
        self.assertEqual(LogEntry.objects.count(), before + 1)
        self.assertEqual(self.public()["version"], original.pk)
        self.client.post(self.preview(earlier), {"action": "copy"})
        fresh = self.hill.revisions.latest("pk")
        self.assertNotEqual(fresh.pk, earlier.pk)
        self.confirm(fresh)
        self.assertEqual(self.public()["version"], fresh.pk)

    def test_history_restore_cannot_reuse_confirmation_after_another_publication(self):
        first = self.hill.revisions.create(name="一")
        self.confirm(first)
        second = self.hill.revisions.create(name="二")
        self.confirm(second)
        preview = self.client.get(self.preview(first))
        self.assertContains(preview, 'value="restore"')
        third = self.hill.revisions.create(name="三")
        self.confirm(third)
        before = LogEntry.objects.count()
        self.assertContains(
            self.confirm(first, "restore", preview=preview), "预览已失效"
        )
        self.assertEqual(self.public()["version"], third.pk)
        self.assertEqual(LogEntry.objects.count(), before)
        self.confirm(first, "restore")
        self.assertEqual(self.public()["version"], first.pk)

    def test_pre_migration_draft_requires_reviewed_copy(self):
        draft = self.hill.revisions.create(name="旧稿")
        self.hill.revisions.filter(pk=draft.pk).update(base_version=None)
        self.assertNotContains(self.client.get(self.preview(draft)), "发布此版本")
        with self.assertRaises(ValidationError):
            publish_revision(draft)
        self.assertEqual(self.public()["key"], "general")

    def test_feature_title_change_requires_a_new_preview_even_if_ids_match(self):
        entry = Entry.objects.create(
            summary="最初的释义",
            usage_dialect=root_for("hill"),
            status=Entry.Status.REVIEWED,
            visibility=True,
        )
        saved = self.client.post(
            self.url, dict(self.values, featured=f"词条 {entry.pk}")
        )
        draft = self.hill.revisions.get()
        self.assertRedirects(saved, self.preview(draft))
        preview = self.client.get(self.preview(draft))
        self.assertContains(preview, entry.summary)
        Entry.objects.filter(pk=entry.pk).update(summary="修订的释义")
        before = LogEntry.objects.count()
        self.assertContains(self.confirm(draft, preview=preview), "预览已失效")
        self.assertEqual(self.public()["key"], "general")
        self.assertEqual(LogEntry.objects.count(), before)
        self.confirm(draft)
        self.assertEqual(self.public()["featured"][0]["title"], "修订的释义")

    def test_draft_preview_shows_effective_dialects_and_rechecks_station_root(self):
        self.client.post(self.url, dict(self.values, default_dialect=""))
        draft = self.hill.revisions.get()
        preview = self.client.get(self.preview(draft))
        self.assertContains(preview, "<dd>闽.莆仙</dd>", count=2, html=True)
        for roots in ({}, {"hill": "无效根"}):
            with self.subTest(roots=roots), override_settings(BOX_STATION_ROOTS=roots):
                self.assertContains(
                    self.client.post(self.url, dict(self.values, default_dialect="")),
                    "方言根",
                )
                self.assertNotContains(
                    self.client.get(self.preview(draft)), "发布此版本"
                )
                self.confirm(draft, preview=preview)
        self.assertEqual(self.hill.revisions.count(), 1)
        self.assertEqual(LogEntry.objects.count(), 1)
        self.assertEqual(self.public()["key"], "general")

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
        invalid = {**self.edit("新版"), "default_dialect": "闽"}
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
