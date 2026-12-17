import uuid

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase
from guantou.models import Entry, Recording, EvidenceRecord
from siteconfig.stations import root_for
from user.models import UserInfo
from .models import Article, Order, Product, PointEvent, Correction


class CommunityTests(APITestCase):
    def setUp(self):
        self.root = root_for("pxm")
        self.user = User.objects.create_user("participant")
        UserInfo.objects.create(user=self.user, points_now=10, points_sum=20)
        self.client.force_authenticate(self.user)
        self.client.credentials(HTTP_X_BOX_STATION="pxm")

    def test_moderation_and_mini_read_only(self):
        payload = {"title": "示例甲", "content": "<script>bad()</script>月亮"}
        path = "/heritage/articles/"
        created = self.client.post(path, payload, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.client.get(path).json()["count"], 0)
        item = Article.objects.get()
        Article.objects.update(visible=True)
        path_detail = f"{path}{item.pk}/"
        detail = self.client.get(path_detail).json()
        self.assertIs(detail["visible"], True)
        self.assertNotIn("<script>", detail["content"])
        self.assertEqual(
            self.client.post(
                path_detail + "comments/", {"body": "甲"}, format="json"
            ).status_code,
            201,
        )
        self.client.credentials(
            HTTP_HOST="mp-api.pxm.example.invalid", HTTP_X_BOX_PLATFORM="h5"
        )
        self.assertEqual(self.client.get(path_detail + "comments/").json()["count"], 1)
        self.assertEqual(
            self.client.post(
                path_detail + "comments/", {"body": "乙"}, format="json"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(path, payload, format="json").status_code, 403
        )
        self.assertEqual(
            self.client.post(
                "/heritage/corrections/",
                {"body": "补充", "writing": "月"},
                format="json",
            ).status_code,
            201,
        )
        self.assertEqual(Correction.objects.get().author, self.user)

    def test_atomic_points(self):
        product = Product.objects.create(
            active=True, points=8, quantity=2, name="明信片"
        )
        path = f"/heritage/products/{product.pk}/redeem/"
        data = {"request_key": str(uuid.uuid4())}
        self.assertEqual(self.client.post(path, data, format="json").status_code, 201)
        self.assertEqual(self.client.post(path, data, format="json").status_code, 200)
        self.assertEqual(
            self.client.post(
                path, {"request_key": str(uuid.uuid4())}, format="json"
            ).status_code,
            400,
        )
        product.refresh_from_db()
        self.assertEqual(product.quantity, 1)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(PointEvent.objects.get().points, -8)
        self.assertEqual(self.client.get("/heritage/points/").json()["balance"], 2)

    def test_only_first_independent_publication_earns_points(self):
        from guantou.models import LegacyImportRecord
        from exams.models import Question
        from .rewards import credit_publication, rank

        reviewer = User.objects.create_user("reviewer")
        item = Article.objects.create(
            author=self.user, dialect=self.root, title="示例甲"
        )
        self.assertFalse(credit_publication(item, reviewer))
        item.visible = True
        item.save()
        self.assertFalse(credit_publication(item, self.user))
        self.assertTrue(credit_publication(item, reviewer))
        self.assertFalse(credit_publication(item, reviewer))
        old = Article.objects.create(
            author=self.user, dialect=self.root, title="历史", visible=True
        )
        LegacyImportRecord.objects.create(
            source_system="test",
            source_table="article_article",
            source_id="1",
            target_id=old.pk,
            target_model=old._meta.label,
        )
        self.assertFalse(credit_publication(old, reviewer))
        q = Question.objects.create(
            question="一",
            options=["甲", "乙"],
            answer=1,
            author=self.user,
            visible=True,
        )
        self.assertTrue(credit_publication(q, reviewer))
        self.assertFalse(credit_publication(q, reviewer))
        account = self.client.get("/heritage/points/").json()
        self.assertEqual(
            (account["balance"], account["total"], account["level"]), (90, 100, 2)
        )
        self.assertEqual(rank(200)["title"], "语言学者")
        self.assertEqual(rank(5000)["level"], 6)
        self.assertEqual(PointEvent.objects.count(), 2)
