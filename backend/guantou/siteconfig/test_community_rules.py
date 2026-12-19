import uuid
from datetime import timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from guantou.models import Entry, Recording
from heritage.models import Article
from .models import ProductProfile, RegionalGrant, SiteSettings, StationRule
from .stations import root_for


class CommunityRuleTests(APITestCase):
    def setUp(self):
        self.profile = ProductProfile.objects.get_or_create(pk="pxm")[0]
        self.node = root_for("pxm")
        self.child, self.sibling = list(self.node.children.all()[:2])
        self.who = User.objects.create_user("reader")
        self.client.force_authenticate(self.who)
        self.client.credentials(
            HTTP_HOST="mp-api.pxm.example.invalid", HTTP_X_BOX_PLATFORM="h5"
        )
        self.article = Article.objects.create(
            author=self.who,
            dialect=self.node,
            title="乡音",
            content="莆仙",
            visible=True,
        )
        self.path = f"/heritage/articles/{self.article.pk}/"

    def rule(self, key, enabled, node=None, platform="mp-weixin"):
        return StationRule.objects.update_or_create(
            profile=self.profile,
            dialect=node or self.node,
            platform=platform,
            action=key,
            defaults={"enabled": enabled},
        )[0]

    def actions(self, node=None):
        response = self.client.get(
            "/site-settings/capabilities", {"dialect_id": node.pk} if node else {}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()["actions"]

    def test_read_only_switches_require_separate_permissions_and_close_live(self):
        def send():
            return self.client.post(
                "/heritage/articles/",
                {"title": "稿件", "content": "新文"},
                format="json",
            )

        def reply():
            return self.client.post(
                self.path + "comments/", {"body": "回应"}, format="json"
            )

        self.assertFalse(self.actions()["article_write"])
        self.assertFalse(self.actions()["comment_write"])
        self.assertEqual(send().status_code, 403)
        self.assertEqual(reply().status_code, 403)
        self.rule("article_write", True)
        self.assertEqual(send().status_code, 201)
        self.assertFalse(Article.objects.get(title="稿件").visible)
        self.assertEqual(reply().status_code, 403)
        self.rule("comment_write", True)
        response = reply()
        self.assertEqual(response.status_code, 201)
        like = self.path + f"comments/{response.json()['id']}/like/"
        self.assertEqual(self.client.put(like).status_code, 200)
        self.rule("comment_read", False)
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.assertFalse(self.actions()["comment_write"])
        self.assertEqual(reply().status_code, 403)
        self.assertEqual(self.client.get(self.path + "comments/").status_code, 403)
        self.assertEqual(self.client.put(like).status_code, 403)
        self.rule("comment_read", True)
        self.rule("article_read", False)
        self.assertFalse(self.actions()["article_write"])
        self.assertTrue(self.actions()["comment_write"])
        self.assertEqual(send().status_code, 403)
        for path in (
            "/heritage/articles/",
            self.path,
            self.path + "comments/",
            "/heritage/legacy/article/1/",
        ):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.put(self.path + "like/").status_code, 403)
        self.assertEqual(reply().status_code, 403)
        self.client.credentials(HTTP_HOST="api.pxm.example.invalid")
        self.assertTrue(self.actions()["article_write"])
        self.assertEqual(self.client.get(self.path).status_code, 200)
        self.rule("article_write", False, platform="h5")
        self.assertEqual(send().status_code, 403)
        self.assertEqual(reply().status_code, 201)

    def test_target_region_grants_and_parent_denials_for_entry_and_recording(self):
        self.rule("comment_write", True, self.child)
        self.assertFalse(self.actions()["comment_write"])
        self.assertTrue(self.actions(self.child)["comment_write"])
        self.assertFalse(self.actions(self.sibling)["comment_write"])
        for kind in ("entry", "recording"):
            if kind == "entry":
                obj = Entry.objects.create(
                    usage_dialect=self.child, summary="词", visibility=True
                )
            else:
                obj = Recording.objects.create(
                    usage_dialect=self.child,
                    recorder=self.who,
                    visibility=True,
                    original_gloss="词",
                    audio_url="https://example.test/voice.mp3",
                )
            path = f"/{kind}-comments/"
            query = {f"{kind}_id": obj.pk}

            def write():
                return self.client.post(
                    path,
                    {**query, "body": "留言", "client_id": str(uuid.uuid4())},
                    format="json",
                )

            response = write()
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(self.client.get(path, query).status_code, 200)
            self.rule("comment_read", False, self.node)
            self.rule("comment_read", True, self.child)
            self.assertFalse(self.actions(self.child)["comment_write"])
            self.assertEqual(write().status_code, 403)
            self.assertEqual(self.client.get(path, query).status_code, 403)
            self.assertEqual(
                self.client.put(f"{path}{response.data['id']}/like/").status_code, 403
            )
            self.rule("comment_read", True)
        self.rule("comment_write", False)
        self.assertFalse(self.actions(self.child)["comment_write"])
        self.assertEqual(write().status_code, 403)
        self.rule("comment_write", True)
        config = SiteSettings.get_solo()
        config.remote_capabilities = {"comment_write": False}
        config.full_clean()
        config.save()
        self.assertFalse(self.actions(self.child)["comment_write"])
        self.assertEqual(write().status_code, 403)
        for value, code in (
            ("0", 400),
            ("unknown", 400),
            ("3" * 50, 400),
            (self.node.parent_id, 404),
        ):
            self.assertEqual(
                self.client.get(
                    "/site-settings/capabilities", {"dialect_id": value}
                ).status_code,
                code,
            )

    def test_regional_manager_can_change_their_switch_in_admin(self):
        user = User.objects.create_user("manager", is_staff=True)
        RegionalGrant.objects.create(
            user=user,
            dialect=self.node,
            role="manager",
            reason="莆仙",
            valid_until=timezone.now() + timedelta(days=1),
        )
        self.client.force_login(user)
        self.assertFalse(self.actions()["article_write"])
        url = reverse("admin:siteconfig_stationrule_add")
        form = dict(
            profile="pxm",
            dialect=self.node.pk,
            platform="mp-weixin",
            action="article_write",
            enabled="on",
            _save="1",
        )
        self.assertEqual(self.client.post(url, form).status_code, 302)
        self.assertTrue(self.actions()["article_write"])
        rule = StationRule.objects.get(profile=self.profile, action="article_write")
        change = reverse("admin:siteconfig_stationrule_change", args=[rule.pk])
        self.assertEqual(self.client.post(change, {"_save": "1"}).status_code, 302)
        self.assertFalse(self.actions()["article_write"])
        self.assertEqual(
            self.client.post(
                url, {**form, "dialect": self.node.parent_id, "action": "comment_write"}
            ).status_code,
            200,
        )
        self.assertFalse(StationRule.objects.filter(action="comment_write").exists())
