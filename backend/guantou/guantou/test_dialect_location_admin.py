from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from .models import Dialect


class LocationAdminTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("location-editor", is_staff=True)
        self.staff.user_permissions.add(
            Permission.objects.get(
                codename="view_dialect", content_type__app_label="guantou"
            )
        )
        self.client.force_login(self.staff)
        self.root = Dialect.objects.get(code="莆仙", parent__code="闽")
        self.micro = Dialect.objects.create(
            parent=self.root,
            code="荔城",
            name="荔城微片",
            external_refs={"taxonomy_v2": {"level": "micro", "micro_code": "I-1a"}},
        )
        self.directory = reverse("admin:guantou_dialect_changelist")
        self.create = reverse("admin:guantou_dialect_add")
        self.link = f"{self.create}?parent={self.micro.pk}&add_location=1"
        self.data = {
            "name": "地点评测",
            "code": "测点",
            "sort_order": "2",
            "_save": "保存",
        }

    def test_add_permission_required(self):
        self.assertNotContains(self.client.get(self.directory), "添加地点")
        self.assertEqual(self.client.post(self.link, self.data).status_code, 403)
        self.assertFalse(Dialect.objects.filter(code="测点").exists())

    def test_parent_is_prefilled_and_locked_only_for_micro_shortcut(self):
        self.staff.user_permissions.add(
            Permission.objects.get(
                codename="add_dialect", content_type__app_label="guantou"
            )
        )
        self.assertContains(self.client.get(self.directory), "添加地点", count=1)
        form = self.client.get(self.link)
        self.assertContains(form, "采录行政地址")
        self.assertTrue(form.context["adminform"].form.fields["parent"].disabled)
        self.assertEqual(
            self.client.post(
                self.link, {**self.data, "parent": self.root.pk}
            ).status_code,
            403,
        )
        invalid = f"{self.create}?parent={self.root.pk}&add_location=1"
        self.assertEqual(self.client.post(invalid, self.data).status_code, 403)
        response = self.client.post(
            self.link, {**self.data, "external_refs": '{"ignored":true}'}
        )
        self.assertEqual(response.status_code, 302)
        point = Dialect.objects.get(parent=self.micro, code="测点")
        self.assertEqual(point.external_refs, {})
        self.assertEqual(point.qualified_code, self.micro.qualified_code + ".测点")
        self.assertFalse(
            self.client.get(self.create)
            .context["adminform"]
            .form.fields["parent"]
            .disabled
        )

    def test_change_form_cannot_reparent_zone(self):
        self.staff.user_permissions.add(
            Permission.objects.get(
                codename="change_dialect", content_type__app_label="guantou"
            )
        )
        url = reverse("admin:guantou_dialect_change", args=[self.micro.pk])
        form = self.client.get(url).context["adminform"].form
        self.assertNotIn("parent", form.fields)
        self.assertNotIn("code", form.fields)
