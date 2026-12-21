"""Station features must remain public in the target catalog after publication."""

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission, User
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from guantou.models import (
    Collection,
    CollectionEntry,
    CollectionRecording,
    Dialect,
    Entry,
    EvidenceRecord,
    Recording,
    RecordingMedia,
)

from lexicon.models import DictionaryEdition, SourceRecord

from .models import ProductProfile, ProductProfileRevision
from .product_profiles import profile_payload, publish_revision, revision_payload
from .profile_admin import StationDraftForm


@override_settings(
    BOX_STATION_ROOTS={"hill": "山", "bay": "湾"},
    BOX_STATION_HOSTS={"hill.test": "hill"},
    BOX_PRODUCT_PROFILE_ORIGINS={},
)
class FeatureScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.station = ProductProfile.objects.create(key="hill")
        cls.root = Dialect.objects.create(code="山", name="山")
        cls.local = Dialect.objects.create(code="村", name="村", parent=cls.root)
        cls.other = Dialect.objects.create(code="湾", name="湾")
        cls.owner = User.objects.create(username="synthetic-collector")

    def entry(self, dialect):
        return Entry.objects.create(
            summary="样例词条",
            usage_dialect=dialect,
            status=Entry.Status.REVIEWED,
            visibility=True,
        )

    def recording(self, **fields):
        values = dict(
            original_gloss="合成录音",
            usage_dialect=self.local,
            status=Recording.Status.PUBLISHED,
            visibility=True,
            audio_url="https://audio.example.invalid/synthetic.wav",
            publication_consent="public-display-v1",
        )
        return Recording.objects.create(**{**values, **fields})

    def draft(self, *items, **fields):
        return self.station.revisions.create(
            name="山间",
            featured=[{"type": item._meta.model_name, "id": item.pk} for item in items],
            **fields,
        )

    def public(self):
        response = self.client.get(
            "/site-settings/product-profile", HTTP_HOST="hill.test"
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["profile"]

    def assert_ineligible(self, item):
        draft = self.draft(item)
        with self.assertRaises(ValidationError) as error:
            draft.full_clean()
        self.assertIn("featured", error.exception.error_dict)
        self.assertEqual(revision_payload(draft)["featured"], [])
        with self.assertRaises(ValidationError):
            publish_revision(draft)
        draft.refresh_from_db()
        self.assertIsNone(draft.first_published_at)

    def test_station_form_and_publication_reject_foreign_rows(self):
        for item, label in (
            (self.entry(self.other), "词条"),
            (self.recording(usage_dialect=self.other), "录音"),
            (self.entry(None), "词条"),
        ):
            with self.subTest(kind=label, pk=item.pk):
                form = StationDraftForm(
                    {"name": "山间", "featured": f"{label} {item.pk}"},
                    instance=ProductProfileRevision(profile=self.station),
                )
                self.assertFalse(form.is_valid())
                self.assertIn("featured", form.errors)
                self.assert_ineligible(item)
        self.station.refresh_from_db()
        self.assertIsNone(self.station.active_revision_id)

    @override_settings(BOX_STATION_HOSTS={"hill.test": "hill", "bay.test": "bay"})
    def test_editor_on_another_host_can_feature_the_target_stations_public_section(
        self,
    ):
        ProductProfile.objects.create(key="bay")
        editor = User.objects.create_user("hill-editor", is_staff=True)
        editor.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="siteconfig",
                codename__in=[
                    "add_productprofilerevision",
                    "change_productprofilerevision",
                ],
            )
        )
        self.station.editors.add(editor)
        admin = Client(HTTP_HOST="bay.test")
        admin.force_login(editor)
        configure = reverse("admin:siteconfig_station_configure", args=["hill"])
        entry = self.entry(self.local)
        clip = self.recording(
            media=RecordingMedia.objects.create(
                generated_entry=entry, content=b"synthetic", duration_ms=1000
            )
        )
        box = Collection.objects.create(
            owner=self.owner, title="山间集盒", is_public=True
        )
        CollectionEntry.objects.create(collection=box, entry=entry)
        fields = {
            "name": "山间",
            "base": "",
            "base_version": "0",
            "home_sections": "混合精选",
        }
        foreign = self.entry(self.other)
        invalid = admin.post(configure, {**fields, "featured": f"词条 {foreign.pk}"})
        self.assertContains(invalid, "超出本站范围")
        self.assertFalse(self.station.revisions.exists())

        saved = admin.post(
            configure, {**fields, "featured": f"词条 {entry.pk}\n集盒 {box.pk}"}
        )
        self.assertEqual(saved.status_code, 302)
        preview = admin.get(saved.url)
        self.assertContains(preview, entry.summary)
        self.assertContains(preview, box.title)
        admin.post(
            saved.url,
            {"action": "publish", "confirmation": preview.context["confirmation"]},
        )
        featured = self.public()["featured"]
        self.assertEqual([row["title"] for row in featured], [entry.summary, box.title])
        self.assertEqual(
            admin.get("/site-settings/product-profile/hill").json()["profile"][
                "featured"
            ],
            featured,
        )
        self.assertEqual(
            admin.get(
                reverse("admin:siteconfig_station_configure", args=["bay"])
            ).status_code,
            404,
        )
        Recording.objects.filter(pk=clip.pk).update(
            status="withdrawn", visibility=False
        )
        self.assertEqual(self.public()["featured"], [])

    def test_missing_or_invalid_station_root_fails_closed_even_with_blank_defaults(
        self,
    ):
        draft = self.draft(self.entry(self.local))
        self.assertTrue(publish_revision(draft))
        self.station.refresh_from_db()
        for roots in ({}, {"hill": ""}, {"hill": "不存在"}, {"hill": 123}):
            with self.subTest(roots=roots), override_settings(BOX_STATION_ROOTS=roots):
                blank = self.draft()
                with self.assertRaises(ValidationError) as error:
                    blank.full_clean()
                self.assertIn(NON_FIELD_ERRORS, error.exception.error_dict)
                with self.assertRaises(ValidationError):
                    publish_revision(blank)
                self.assertFalse(profile_payload(self.station)["featured"])
                response = self.client.get("/site-settings/product-profile/hill")
                self.assertEqual(response.json()["profile"]["featured"], [])
        for key in ("box", "general"):
            draft = ProductProfileRevision(profile_id=key, name="综合站")
            draft.full_clean()
            self.assertEqual(revision_payload(draft)["default_dialect"], "")

    def test_preview_and_public_reads_follow_station_defaults_and_subtree_moves(self):
        entry = self.entry(self.root)
        clip = self.recording()
        draft = self.draft(clip, entry, default_dialect="山.村")
        self.assertTrue(publish_revision(draft))
        payload = self.public()
        self.assertEqual(payload, revision_payload(draft))
        self.assertEqual(payload["local_tools_dialect"], "山.村")
        self.assertEqual(
            [row["type"] for row in payload["featured"]], ["recording", "entry"]
        )
        self.local.parent = self.other
        self.local.save(update_fields=["parent"])
        payload = self.public()
        self.assertEqual(payload["default_dialect"], "山")
        self.assertEqual(payload["local_tools_dialect"], "山")
        self.assertEqual([row["type"] for row in payload["featured"]], ["entry"])
        Entry.objects.filter(pk=entry.pk).update(usage_dialect=self.other)
        self.assertEqual(self.public()["featured"], [])
        with self.assertRaises(ValidationError):
            draft.full_clean()

    def test_only_public_non_demo_audio_is_eligible(self):
        for fields in (
            {"status": "draft"},
            {"status": "rejected"},
            {"status": "disputed"},
            {"status": "withdrawn"},
            {"visibility": False},
            {"publication_consent": ""},
            {"publication_consent": "test"},
            {"metadata": {"demo_fixture_key": "synthetic"}},
        ):
            with self.subTest(fields=fields):
                self.assert_ineligible(self.recording(**fields))

    def test_withdrawal_filters_public_reads_even_with_stale_visibility_flag(self):
        clip = self.recording()
        draft = self.draft(clip)
        self.assertTrue(publish_revision(draft))
        self.assertEqual(
            self.public()["featured"],
            [{"type": "recording", "id": clip.pk, "title": "合成录音"}],
        )
        Recording.objects.filter(pk=clip.pk).update(status=Recording.Status.WITHDRAWN)
        self.assertFalse(self.public()["featured"])
        self.assertFalse(revision_payload(draft)["featured"])
        self.assertEqual(self.public()["version"], draft.pk)

    def test_generated_entry_loses_eligibility_with_its_submission(self):
        entry = self.entry(self.local)
        media = RecordingMedia.objects.create(
            generated_entry=entry, content=b"synthetic", duration_ms=1000
        )
        clip = self.recording(media=media)
        self.assertTrue(publish_revision(self.draft(entry)))
        self.assertEqual(len(self.public()["featured"]), 1)
        Recording.objects.filter(pk=clip.pk).update(
            status="withdrawn", visibility=False
        )
        self.assertFalse(self.public()["featured"])

    def test_public_collection_needs_a_visible_local_section_or_standalone_clip(self):
        box = Collection.objects.create(
            owner=self.owner, title="合成集盒", is_public=True
        )
        self.assert_ineligible(box)
        foreign = CollectionEntry.objects.create(
            collection=box, entry=self.entry(self.other)
        )
        clip = self.recording()
        CollectionRecording.objects.create(
            collection=box, section=foreign, recording=clip
        )
        self.assert_ineligible(box)
        local = self.entry(self.local)
        CollectionEntry.objects.create(collection=box, entry=local)
        self.assertTrue(publish_revision(self.draft(box)))
        self.assertEqual(
            self.public()["featured"],
            [{"type": "collection", "id": box.pk, "title": "合成集盒"}],
        )
        Entry.objects.filter(pk=local.pk).update(visibility=False)
        self.assertFalse(self.public()["featured"])
        CollectionRecording.objects.create(collection=box, recording=clip)
        self.assertEqual(len(self.public()["featured"]), 1)
        Collection.objects.filter(pk=box.pk).update(is_public=False)
        self.assertFalse(self.public()["featured"])
        Collection.objects.filter(pk=box.pk).update(is_public=True)
        Recording.objects.filter(pk=clip.pk).update(status="withdrawn")
        self.assertFalse(self.public()["featured"])

    def test_withdrawn_edition_hides_its_exclusive_featured_entry(self):
        entry = self.entry(self.local)
        edition = DictionaryEdition.objects.create(
            source="feature-example",
            title="合成辞书",
            edition="sample",
            scope=self.root,
            checksum="0" * 64,
            public=True,
        )
        SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            headword="样例",
            raw={},
            entry=entry,
            evidence=EvidenceRecord.objects.create(original_gloss="合成释义"),
        )
        self.assertTrue(publish_revision(self.draft(entry)))
        self.assertEqual(len(self.public()["featured"]), 1)
        edition.public = False
        edition.save(update_fields=["public"])
        self.assertFalse(self.public()["featured"])

    def test_admin_restore_rechecks_withdrawal_after_preview_without_logging_success(
        self,
    ):
        editor = User.objects.create_user("synthetic-editor", is_staff=True)
        editor.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="siteconfig",
                codename="change_productprofilerevision",
            )
        )
        self.station.editors.add(editor)
        admin = Client()
        admin.force_login(editor)
        clip = self.recording()
        previous = self.draft(clip)
        self.assertTrue(publish_revision(previous))
        current = self.draft(self.entry(self.root))
        self.assertTrue(publish_revision(current))
        url = reverse("admin:siteconfig_revision_preview", args=[previous.pk])
        preview = admin.get(url)
        self.assertContains(preview, "恢复此版本")
        self.assertContains(preview, "合成录音")
        Recording.objects.filter(pk=clip.pk).update(status="withdrawn")
        result = admin.post(
            url,
            {"action": "restore", "confirmation": preview.context["confirmation"]},
            follow=True,
        )
        self.assertContains(result, "精选中含有不存在")
        self.assertNotContains(result, "恢复此版本")
        self.assertNotContains(result, "合成录音")
        self.assertEqual(self.public()["version"], current.pk)
        self.assertFalse(LogEntry.objects.filter(user=editor).exists())
