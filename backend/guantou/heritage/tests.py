import uuid
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase
from files.recording_media import media_url
from guantou.models import CuratorGrant, Dialect, Entry, Recording, RecordingMedia
from siteconfig.models import RegionalGrant
from siteconfig.stations import root_for
from user.models import UserInfo
from .models import Article, Order, Product, PointEvent, Correction, Reading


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

    def test_feedback_status_does_not_apply_the_suggested_text(self):
        entry = Entry.objects.create(
            usage_dialect=self.root, status="reviewed", summary="原义"
        )
        item = Correction.objects.create(
            entry=entry, dialect=self.root, author=self.user, body="建议新义"
        )
        editor = User.objects.create_user("local-editor", is_staff=True)
        RegionalGrant.objects.create(
            user=editor,
            dialect=self.root,
            role="editor",
            valid_until=timezone.now() + timedelta(days=1),
        )
        admin = Client()
        admin.force_login(editor)
        url = reverse("admin:heritage_correction_change", args=[item.pk])
        self.assertContains(admin.get(url), "不会自动新增或修改公开词条")
        self.assertEqual(admin.post(url, {"status": "accepted"}).status_code, 302)
        receipt = self.client.get("/heritage/corrections/").json()["results"][0]
        self.assertEqual(receipt["status"], "采纳")
        self.assertEqual(receipt["body"], "建议新义")
        entry.refresh_from_db()
        self.assertEqual(entry.summary, "原义")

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

    def test_other_dialect_approval_is_independent_of_puxian_rewards(self):
        from .rewards import credit_publication

        other = Dialect.objects.create(name="另一方言", code="other-region")
        reviewer = User.objects.create_user("regional-reviewer")
        CuratorGrant.objects.create(
            user=reviewer, role=CuratorGrant.Role.REGIONAL, dialect=other
        )
        article = Article.objects.create(
            author=self.user, dialect=other, title="示例", visible=True
        )
        self.client.credentials(HTTP_X_BOX_STATION="box")
        for roots in ({}, {"pxm": "missing-root"}, {"pxm": self.root.qualified_code}):
            with self.subTest(roots=roots), self.settings(BOX_STATION_ROOTS=roots):
                self.client.force_authenticate(self.user)
                media = RecordingMedia.objects.create(
                    owner=self.user, content=b"sample", duration_ms=800
                )
                submitted = self.client.post(
                    "/recordings/",
                    {
                        "audio_url": media_url(media.pk),
                        "usage_dialect_id": other.pk,
                        "original_gloss": "本地说法",
                        "speaker_consent_source": "self",
                        "publication_consent": "public-display-v1",
                    },
                    format="json",
                )
                self.assertEqual(submitted.status_code, 201, submitted.data)
                self.client.force_authenticate(reviewer)
                approved = self.client.post(
                    "/curation/actions/",
                    {
                        "action_type": "review",
                        "target_type": "recording",
                        "target_id": submitted.data["id"],
                        "reason": "核实当地读音",
                        "changes": {
                            "status": "published",
                            "revision": submitted.data["updated_at"],
                        },
                    },
                    format="json",
                )
                self.assertEqual(approved.status_code, 201, approved.data)
                clip = Recording.objects.get(pk=submitted.data["id"])
                self.assertTrue(clip.visibility)
                self.assertEqual(clip.status, Recording.Status.PUBLISHED)
                self.assertFalse(credit_publication(article, reviewer))
                self.assertFalse(PointEvent.objects.filter(user=self.user).exists())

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

    def test_character_readings_search_matches_ascii_nasal_and_preserves_exact_keys(
        self,
    ):
        nasal_3 = Reading.objects.create(
            source_id=9001,
            character="县",
            pinyin="guaⁿ3",
            ipa="kuã453",
            initial="g",
            final="uaⁿ",
            tone="3",
            locality="仙游 城关",
        )
        nasal_4 = Reading.objects.create(
            source_id=9002,
            character="汗",
            pinyin="guaⁿ4",
            ipa="kuã42",
            initial="g",
            final="uaⁿ",
            tone="4",
            locality="仙游 城关",
        )
        velar = Reading.objects.create(
            source_id=9003,
            character="官",
            pinyin="guang1",
            ipa="kuaŋ533",
            initial="g",
            final="uang",
            tone="1",
            locality="莆田 城里",
        )
        other = Reading.objects.create(
            source_id=9004,
            character="猪",
            pinyin="dy3",
            ipa="ty453",
            initial="d",
            final="y",
            tone="3",
            locality="莆田 城里",
        )

        untoned = self.client.get("/heritage/readings/", {"q": "guan"}).json()[
            "results"
        ]
        self.assertEqual(
            {row["id"] for row in untoned},
            {nasal_3.pk, nasal_4.pk, velar.pk},
        )

        toned = self.client.get("/heritage/readings/", {"q": "guan3"}).json()["results"]
        self.assertEqual([row["id"] for row in toned], [nasal_3.pk])

        exact_nasal = self.client.get("/heritage/readings/", {"q": "guaⁿ4"}).json()[
            "results"
        ]
        self.assertEqual([row["id"] for row in exact_nasal], [nasal_4.pk])

        exact_velar = self.client.get("/heritage/readings/", {"q": "guang1"}).json()[
            "results"
        ]
        self.assertEqual([row["id"] for row in exact_velar], [velar.pk])

        buc_hit = self.client.get("/heritage/readings/", {"q": "dṳ̂"}).json()["results"]
        self.assertEqual([row["id"] for row in buc_hit], [other.pk])
