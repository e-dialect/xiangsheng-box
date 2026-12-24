import json
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from guantou.models import (
    Collection,
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    WritingForm,
)
from lexicon.models import ConceptProfile, Topic
from lexicon.views import (
    concept_details,
    concept_search,
    topic_detail,
    topic_list,
)
from lexicon.written_forms import written_form
from user.tokens import generate_token

from .assets import AssetConflict, create_asset
from .illustrations import (
    bind_illustration,
    deactivate_illustration,
    public_illustrations,
    unbind_illustration,
)
from .models import MediaAsset, MediaIllustration, MediaObject, MediaReference
from .test_managed_media import FakePrivateStorage


def _make_png(width=320, height=200, color="red"):
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


@override_settings(
    HINGHWA_MANAGED_MEDIA_ENABLED=True,
    PUBLIC_BACKEND_URL="https://box.example.test",
)
class CulturalIllustrationTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username="illust-owner")
        self.other = get_user_model().objects.create_user(username="illust-other")
        self.admin = get_user_model().objects.create_superuser(
            username="illust-admin", password="pw"
        )
        self.station = Dialect.objects.create(name="莆仙测试", code="illust-pxm")
        self.other_station = Dialect.objects.create(
            name="站外测试", code="illust-other"
        )
        self.concept = Concept.objects.create(code="illust-tea", label="红团")
        self.concept_plain = Concept.objects.create(code="illust-plain", label="面线")
        ConceptProfile.objects.create(
            concept=self.concept, scope=self.station, public=True
        )
        ConceptProfile.objects.create(
            concept=self.concept_plain, scope=self.station, public=True
        )
        self.entry = self._make_public_entry(self.concept, "红团", self.station)
        self._make_public_entry(self.concept_plain, "面线", self.station)
        self.topic = Topic.objects.create(
            slug="illust-food", title="风味小吃", public=True
        )
        self.topic_plain = Topic.objects.create(
            slug="illust-plain-topic", title="普通栏目", public=True
        )
        self.topic.concepts.add(self.concept, self.concept_plain)
        self.topic_plain.concepts.add(self.concept_plain)
        self.collection = Collection.objects.create(
            owner=self.owner, title="故乡风物", is_public=True
        )
        self.collection_plain = Collection.objects.create(
            owner=self.owner, title="无图集盒", is_public=True
        )
        self.store = FakePrivateStorage()
        for location in (
            "files.assets.private_media_storage",
            "files.asset_views.private_media_storage",
        ):
            manager = patch(location, return_value=self.store)
            manager.start()
            self.addCleanup(manager.stop)

    @staticmethod
    def _headers(user):
        return {"HTTP_AUTHORIZATION": "Bearer " + generate_token(user)}

    @staticmethod
    def _make_public_entry(concept, word, dialect):
        entry = Entry.objects.create(
            usage_dialect=dialect,
            summary=word,
            visibility=True,
            status=Entry.Status.REVIEWED,
        )
        sense = EntrySense.objects.create(
            entry=entry, gloss=word, status=EntrySense.Status.REVIEWED
        )
        EntrySenseConcept.objects.create(sense=sense, concept=concept)
        writing, _ = WritingForm.objects.get_or_create(text=word)
        EntryWriting.objects.create(
            entry=entry,
            writing=writing,
            relation_type=EntryWriting.RelationType.PRIMARY,
            status=EntryWriting.Status.REVIEWED,
        )
        return entry

    def _upload_image(self, user, *, purpose="collection", color="red"):
        resp = self.client.post(
            "/files",
            {
                "file": SimpleUploadedFile(
                    "photo.png", _make_png(color=color), "image/png"
                ),
                "purpose": purpose,
            },
            **self._headers(user),
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        url = resp.json()["url"]
        asset_id = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
        return MediaAsset.objects.get(pk=asset_id), url

    def _scoped_get(self, view, path, params=None, *args, user=None):
        request = RequestFactory().get(path, params or {})
        request.station_scope_ids = {self.station.pk}
        if user is not None:
            request.user = user
        return json.loads(view(request, *args).content)

    def test_collection_upload_purpose_validates_image_only(self):
        asset, _ = self._upload_image(self.owner, purpose="collection")
        self.assertEqual(asset.kind, MediaAsset.Kind.IMAGE)
        self.assertEqual(asset.state, MediaAsset.State.PENDING)
        bad = self.client.post(
            "/files",
            {
                "file": SimpleUploadedFile("fake.png", b"not-an-image", "image/png"),
                "purpose": "collection",
            },
            **self._headers(self.owner),
        )
        self.assertEqual(bad.status_code, 400)

    def test_model_constraints_and_clean_validation(self):
        image_asset, _ = self._upload_image(self.owner, color="blue")
        audio_asset = create_asset(
            owner=self.owner,
            body=b"fake-mp3",
            content_type="audio/mpeg",
            kind=MediaAsset.Kind.AUDIO,
            duration_ms=500,
        )
        bad_audio = MediaIllustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset=audio_asset,
            alt_text="错误音频",
            credit="测试",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
        )
        with self.assertRaises(ValidationError):
            bad_audio.full_clean()

        quarantined, _ = self._upload_image(self.owner, color="green")
        MediaAsset.objects.filter(pk=quarantined.pk).update(
            state=MediaAsset.State.QUARANTINED
        )
        bad_q = MediaIllustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset=quarantined,
            alt_text="隔离图",
            credit="测试",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
        )
        with self.assertRaises(ValidationError):
            bad_q.full_clean()

        bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=image_asset.id,
            alt_text="第一张图",
            credit="摄影甲",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
            actor=self.admin,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            MediaIllustration.objects.create(
                target_kind=MediaReference.Kind.TOPIC,
                target_id=self.topic.pk,
                asset=image_asset,
                alt_text="重复目标",
                credit="摄影乙",
                license_code=MediaIllustration.LicenseCode.CC0_1_0,
            )

    def test_lifecycle_replace_deactivate_and_host_post_delete(self):
        first, _ = self._upload_image(self.owner, color="red")
        second, _ = self._upload_image(self.owner, color="green")
        ill = bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=first.id,
            alt_text="红团实拍",
            credit="乡土图库",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
            actor=self.admin,
        )
        first.refresh_from_db()
        self.assertEqual(first.state, MediaAsset.State.ATTACHED)
        self.assertTrue(first.historical)
        self.assertTrue(
            MediaReference.objects.filter(
                kind=MediaReference.Kind.TOPIC,
                target_id=self.topic.pk,
                asset=first,
            ).exists()
        )

        # Replace returns previous asset to RETAINED.
        bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=second.id,
            alt_text="红团新图",
            credit="乡土图库",
            license_code=MediaIllustration.LicenseCode.CC_BY_NC_4_0,
            actor=self.admin,
        )
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.state, MediaAsset.State.RETAINED)
        self.assertEqual(second.state, MediaAsset.State.ATTACHED)

        # Deactivate returns asset to RETAINED.
        self.assertTrue(deactivate_illustration(ill.pk))
        second.refresh_from_db()
        self.assertEqual(second.state, MediaAsset.State.RETAINED)
        self.assertFalse(
            MediaReference.objects.filter(
                kind=MediaReference.Kind.TOPIC, target_id=self.topic.pk
            ).exists()
        )

        # Re-bind on topic, concept, and collection and verify host deletion frees references.
        third, _ = self._upload_image(self.owner, color="blue")
        fourth, _ = self._upload_image(self.owner, color="yellow")
        fifth, _ = self._upload_image(self.owner, color="purple")
        bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=third.id,
            alt_text="主题图",
            credit="署名",
            license_code=MediaIllustration.LicenseCode.CC0_1_0,
        )
        bind_illustration(
            target_kind=MediaReference.Kind.CONCEPT,
            target_id=self.concept.pk,
            asset_id=fourth.id,
            alt_text="概念图",
            credit="署名",
            license_code=MediaIllustration.LicenseCode.CC0_1_0,
        )
        bind_illustration(
            target_kind=MediaReference.Kind.COLLECTION,
            target_id=self.collection.pk,
            asset_id=fifth.id,
            alt_text="集盒图",
            credit="署名",
            license_code=MediaIllustration.LicenseCode.AUTHORIZED_DISPLAY_V1,
        )

        self.topic.delete()
        third.refresh_from_db()
        self.assertEqual(third.state, MediaAsset.State.RETAINED)
        self.assertFalse(
            MediaIllustration.objects.filter(
                target_kind=MediaReference.Kind.TOPIC, target_id=self.topic.pk
            ).exists()
        )

        self.collection.delete()
        fifth.refresh_from_db()
        self.assertEqual(fifth.state, MediaAsset.State.RETAINED)

        EntrySenseConcept.objects.filter(concept=self.concept).delete()
        self.concept.delete()
        fourth.refresh_from_db()
        self.assertEqual(fourth.state, MediaAsset.State.RETAINED)

    def test_thumbnail_unknown_variant_and_realtime_revocation(self):
        asset, url = self._upload_image(self.owner, color="orange")
        path = urlsplit(url).path
        bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=asset.id,
            alt_text="橙色风物",
            credit="林氏摄",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
            license_note="转载需署名",
        )
        full = self.client.get(path)
        self.assertEqual(full.status_code, 200)
        self.assertIn("no-store", full["Cache-Control"])

        thumb = self.client.get(path, {"variant": "thumb"})
        self.assertEqual(thumb.status_code, 200)
        self.assertEqual(thumb["Content-Type"], "image/png")
        self.assertIn("no-store", thumb["Cache-Control"])
        with Image.open(BytesIO(thumb.content)) as img:
            self.assertEqual(img.size, (240, 150))

        self.assertEqual(self.client.get(path, {"variant": "huge"}).status_code, 400)

        # Deactivating via bulk update immediately yields 404 even if reference remains.
        MediaIllustration.objects.filter(asset=asset).update(is_active=False)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(path, {"variant": "thumb"}).status_code, 404)
        MediaIllustration.objects.filter(asset=asset).update(is_active=True)
        self.assertEqual(self.client.get(path).status_code, 200)

        # A published topic without visible members is no longer a public host.
        self.topic.concepts.clear()
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(path, {"variant": "thumb"}).status_code, 404)
        self.topic.concepts.add(self.concept)
        self.assertEqual(self.client.get(path).status_code, 200)

        # Unpublishing Topic immediately yields 404.
        Topic.objects.filter(pk=self.topic.pk).update(public=False)
        self.assertEqual(self.client.get(path).status_code, 404)
        Topic.objects.filter(pk=self.topic.pk).update(public=True)
        self.assertEqual(self.client.get(path).status_code, 200)

        # Quarantining asset immediately yields 404.
        MediaAsset.objects.filter(pk=asset.pk).update(
            state=MediaAsset.State.QUARANTINED
        )
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(path, {"variant": "thumb"}).status_code, 404)
        MediaAsset.objects.filter(pk=asset.pk).update(state=MediaAsset.State.ATTACHED)

        # Purging object immediately yields 404.
        MediaObject.objects.filter(pk=asset.object_id).update(purged_at=timezone.now())
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_private_collection_and_station_dialect_scoping(self):
        priv_box = Collection.objects.create(
            owner=self.owner, title="私藏风物", is_public=False
        )
        asset, url = self._upload_image(self.owner, color="cyan")
        path = urlsplit(url).path
        bind_illustration(
            target_kind=MediaReference.Kind.COLLECTION,
            target_id=priv_box.pk,
            asset_id=asset.id,
            alt_text="私藏图",
            credit="本人",
            license_code=MediaIllustration.LicenseCode.AUTHORIZED_DISPLAY_V1,
        )
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.get(path, **self._headers(self.other)).status_code, 404
        )
        self.assertEqual(
            self.client.get(path, **self._headers(self.owner)).status_code, 200
        )
        self.assertEqual(
            self.client.get(
                path, {"variant": "thumb"}, **self._headers(self.owner)
            ).status_code,
            200,
        )

        # Station dialect scoping on concept illustration.
        scoped_asset, scoped_url = self._upload_image(self.owner, color="magenta")
        scoped_path = urlsplit(scoped_url).path
        bind_illustration(
            target_kind=MediaReference.Kind.CONCEPT,
            target_id=self.concept.pk,
            asset_id=scoped_asset.id,
            alt_text="本站风物",
            credit="本站",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
            dialect_id=self.station.pk,
        )
        with override_settings(
            BOX_STATION_HOSTS={
                "here.example.test": "here",
                "away.example.test": "away",
            },
            BOX_STATION_ROOTS={
                "here": self.station.qualified_code,
                "away": self.other_station.qualified_code,
            },
        ):
            self.assertEqual(
                self.client.get(scoped_path, HTTP_HOST="here.example.test").status_code,
                200,
            )
            self.assertEqual(
                self.client.get(scoped_path, HTTP_HOST="away.example.test").status_code,
                404,
            )
            away_req = RequestFactory().get("/")
            away_req.station_scope_ids = {self.other_station.pk}
            self.assertEqual(
                public_illustrations(
                    MediaReference.Kind.CONCEPT, [self.concept.pk], request=away_req
                ),
                {},
            )

    def test_zero_n_plus_one_and_media_omission_across_endpoints(self):
        with CaptureQueriesContext(connection) as empty_queries:
            self.assertEqual(public_illustrations(MediaReference.Kind.TOPIC, []), {})
        self.assertEqual(len(empty_queries), 0)

        topic_asset, _ = self._upload_image(self.owner, color="red")
        concept_asset, _ = self._upload_image(self.owner, color="green")
        bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=topic_asset.id,
            alt_text="小吃主题",
            credit="图库A",
            license_code=MediaIllustration.LicenseCode.CC_BY_4_0,
            license_note="署名即可",
        )
        bind_illustration(
            target_kind=MediaReference.Kind.CONCEPT,
            target_id=self.concept.pk,
            asset_id=concept_asset.id,
            alt_text="红团手绘",
            credit="画师B",
            license_code=MediaIllustration.LicenseCode.CC_BY_NC_4_0,
        )

        # topic_list
        topics = self._scoped_get(topic_list, "/lexicon/topics/", {"roots": "1"})[
            "results"
        ]
        by_slug = {row["slug"]: row for row in topics}
        self.assertNotIn("media", by_slug[self.topic_plain.slug])
        self.assertEqual(
            set(by_slug[self.topic.slug]["media"].keys()),
            {
                "url",
                "thumb_url",
                "alt",
                "credit",
                "license",
                "license_label",
                "license_note",
            },
        )
        self.assertTrue(
            by_slug[self.topic.slug]["media"]["thumb_url"].endswith("?variant=thumb")
        )
        self.assertEqual(
            by_slug[self.topic.slug]["media"]["license_label"], "CC BY 4.0"
        )

        # topic_detail
        detail = self._scoped_get(
            topic_detail,
            f"/lexicon/topics/{self.topic.pk}/",
            {"shelf": "1"},
            self.topic.pk,
        )
        self.assertIn("media", detail["topic"])
        concept_rows = {row["code"]: row for row in detail["results"]}
        self.assertIn("media", concept_rows[self.concept.code])
        self.assertNotIn("media", concept_rows[self.concept_plain.code])

        # concept_search (without and with audio_previews)
        for extra in ({}, {"audio_previews": "1"}):
            rows = self._scoped_get(concept_search, "/lexicon/concepts/", extra)[
                "results"
            ]
            mapped = {row["code"]: row for row in rows}
            self.assertIn("media", mapped[self.concept.code])
            self.assertNotIn("media", mapped[self.concept_plain.code])

        # concept_details
        cdetail = self._scoped_get(
            concept_details,
            f"/lexicon/concepts/{self.concept.pk}/",
            {},
            self.concept.pk,
        )
        self.assertIn("media", cdetail)
        self.assertIn("media", cdetail["topics"][0])
        cplain = self._scoped_get(
            concept_details,
            f"/lexicon/concepts/{self.concept_plain.pk}/",
            {},
            self.concept_plain.pk,
        )
        self.assertNotIn("media", cplain)

        # written_form
        wform = self._scoped_get(
            written_form,
            "/lexicon/forms/",
            {"writing": "红团", "concept_id": self.concept.pk},
        )
        self.assertIn("media", wform["concept"])
        wplain = self._scoped_get(
            written_form,
            "/lexicon/forms/",
            {"writing": "面线", "concept_id": self.concept_plain.pk},
        )
        self.assertNotIn("media", wplain["concept"])

    def test_collection_media_input_bind_update_unbind_and_auth_guards(self):
        own_asset, _ = self._upload_image(self.owner, color="blue")
        second_asset, _ = self._upload_image(self.owner, color="navy")
        foreign_asset, _ = self._upload_image(self.other, color="teal")
        expired_asset, _ = self._upload_image(self.owner, color="gray")
        MediaAsset.objects.filter(pk=expired_asset.pk).update(
            expires_at=timezone.now() - timedelta(hours=1)
        )
        api = APIClient()
        url = f"/collections/{self.collection.pk}/"

        # Non-owner gets 403 even with invalid/foreign media_input.
        api.force_authenticate(self.other)
        blocked = api.patch(
            url,
            {
                "media_input": {
                    "asset_id": str(foreign_asset.id),
                    "alt": "越权",
                    "credit": "甲",
                    "license": "cc0-1.0",
                }
            },
            format="json",
        )
        self.assertEqual(blocked.status_code, 403)

        # Owner cannot bind foreign or expired asset.
        api.force_authenticate(self.owner)
        for bad_asset in (foreign_asset, expired_asset):
            resp = api.patch(
                url,
                {
                    "media_input": {
                        "asset_id": str(bad_asset.id),
                        "alt": "非法",
                        "credit": "甲",
                        "license": "cc0-1.0",
                    }
                },
                format="json",
            )
            self.assertEqual(resp.status_code, 400)

        # Owner binds valid image.
        bound = api.patch(
            url,
            {
                "media_input": {
                    "asset_id": str(own_asset.id),
                    "alt": "集盒封面",
                    "credit": "摄影者",
                    "license": "cc-by-4.0",
                    "license_note": "附注",
                }
            },
            format="json",
        )
        self.assertEqual(bound.status_code, 200, bound.data)
        self.assertEqual(bound.data["media"]["alt"], "集盒封面")
        self.assertEqual(bound.data["media"]["license_note"], "附注")

        # Update metadata keeping same asset.
        updated = api.patch(
            url,
            {
                "media_input": {
                    "asset_id": str(own_asset.id),
                    "alt": "更新后的说明",
                    "credit": "摄影者",
                    "license": "authorized-display-v1",
                }
            },
            format="json",
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["media"]["alt"], "更新后的说明")
        self.assertEqual(updated.data["media"]["license_label"], "获授权展示")

        # Replace with second asset frees first asset to RETAINED.
        replaced = api.patch(
            url,
            {
                "media_input": {
                    "asset_id": str(second_asset.id),
                    "alt": "第二张封面",
                    "credit": "摄影者",
                    "license": "cc0-1.0",
                }
            },
            format="json",
        )
        self.assertEqual(replaced.status_code, 200)
        own_asset.refresh_from_db()
        self.assertEqual(own_asset.state, MediaAsset.State.RETAINED)

        # Collection list omits media for plain box and uses constant query count.
        listing = api.get("/collections/")
        self.assertEqual(listing.status_code, 200)
        by_id = {row["id"]: row for row in listing.data["results"]}
        self.assertIn("media", by_id[self.collection.pk])
        self.assertNotIn("media", by_id[self.collection_plain.pk])

        # Unbind with null returns asset to RETAINED and omits media.
        unbound = api.patch(url, {"media_input": None}, format="json")
        self.assertEqual(unbound.status_code, 200, unbound.data)
        self.assertNotIn("media", unbound.data)
        second_asset.refresh_from_db()
        self.assertEqual(second_asset.state, MediaAsset.State.RETAINED)
        self.assertEqual(
            self.client.get(urlsplit(replaced.data["media"]["url"]).path).status_code,
            404,
        )

    def test_admin_station_boundary_applies_to_superusers_and_bulk_actions(self):
        asset, _ = self._upload_image(self.owner)
        ill = bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=asset.pk,
            alt_text="站外图",
            credit="管理员",
            license_code=MediaIllustration.LicenseCode.AUTHORIZED_DISPLAY_V1,
            dialect_id=self.other_station.pk,
        )
        request = RequestFactory().post("/")
        request.user = self.admin
        request.station_scope_ids = {self.station.pk}
        panel = admin.site._registry[MediaIllustration]
        self.assertFalse(panel.get_queryset(request).filter(pk=ill.pk).exists())
        self.assertFalse(panel.has_view_permission(request, ill))
        self.assertFalse(panel.has_change_permission(request, ill))
        self.assertFalse(panel.has_delete_permission(request, ill))
        field = panel.get_form(request).base_fields["asset"]
        self.assertFalse(field.queryset.filter(pk=asset.pk).exists())
        with self.assertRaises(PermissionDenied):
            panel.save_model(request, ill, None, True)
        rows = MediaIllustration.objects.filter(pk=ill.pk)
        with patch.object(panel, "message_user"):
            panel.deactivate_selected(request, rows)
        # Simulate a stale bulk selection: the locked row now points outside scope.
        with patch.object(panel, "restrict", return_value=rows), patch.object(
            panel, "message_user"
        ):
            panel.deactivate_selected(request, rows)
            ill.refresh_from_db()
            self.assertTrue(ill.is_active)
            rows.update(is_active=False)
            panel.activate_selected(request, rows)
            ill.refresh_from_db()
            self.assertFalse(ill.is_active)
            rows.update(is_active=True)
        panel.delete_queryset(request, rows)
        ill.refresh_from_db()
        self.assertTrue(ill.is_active)
        request.station_scope_ids = {self.other_station.pk}
        self.assertTrue(panel.has_change_permission(request, ill))
        self.assertTrue(panel.get_queryset(request).filter(pk=ill.pk).exists())

    def test_unbind_helper_and_admin_deactivate_action(self):
        asset, url = self._upload_image(self.owner, color="brown")
        ill = bind_illustration(
            target_kind=MediaReference.Kind.TOPIC,
            target_id=self.topic.pk,
            asset_id=asset.id,
            alt_text="后台图",
            credit="管理员",
            license_code=MediaIllustration.LicenseCode.AUTHORIZED_DISPLAY_V1,
            actor=self.admin,
        )
        self.client.force_login(self.admin)
        changelist = reverse("admin:files_mediaillustration_changelist")
        page = self.client.get(changelist)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "管理员")
        action = self.client.post(
            changelist,
            {"action": "deactivate_selected", "_selected_action": [ill.pk]},
        )
        self.assertEqual(action.status_code, 302)
        ill.refresh_from_db()
        asset.refresh_from_db()
        self.assertFalse(ill.is_active)
        self.assertEqual(asset.state, MediaAsset.State.RETAINED)
        self.assertEqual(self.client.get(urlsplit(url).path).status_code, 404)
        self.assertTrue(unbind_illustration(MediaReference.Kind.TOPIC, self.topic.pk))
        self.assertFalse(MediaIllustration.objects.filter(pk=ill.pk).exists())
