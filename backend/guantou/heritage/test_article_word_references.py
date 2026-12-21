from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceRecord,
    Recording,
    RecordingEntryLink,
    RecordingMedia,
    WritingForm,
)
from lexicon.models import DictionaryEdition, SourceRecord
from siteconfig.models import SiteSettings


class ArticleWordReferenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("article-staff")
        dialect = Dialect.objects.create(name="测试口音", code="article-test")
        cls.private = Entry.objects.create(
            created_by=cls.owner,
            visibility=False,
            status=Entry.Status.REVIEWED,
            usage_dialect=dialect,
            summary="内部词",
        )
        cls.word = Entry.objects.create(
            created_by=cls.owner,
            visibility=True,
            status=Entry.Status.REVIEWED,
            usage_dialect=dialect,
            summary="公开词",
        )
        cls.clip = Recording.objects.create(
            usage_dialect=dialect,
            recorder=cls.owner,
            visibility=False,
            original_gloss="私有录音",
            audio_url="https://fixture.invalid/private",
        )

    def test_staff_session_cannot_expand_article_reference_scope(self):
        client = APIClient()
        client.force_login(self.owner)
        for path, public_path in [
            (
                f"/entries/{self.private.pk}/",
                f"/heritage/article-words/{self.private.pk}/",
            ),
            (
                f"/recordings/{self.clip.pk}/",
                f"/heritage/article-clips/{self.clip.pk}/",
            ),
        ]:
            self.assertEqual(client.get(path).status_code, 200)
            self.assertEqual(client.get(public_path).status_code, 404)
        result = client.get("/heritage/article-words/", {"status": "reviewed"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual([row["id"] for row in result.data["results"]], [self.word.pk])
        public = client.get(f"/heritage/article-words/{self.word.pk}/")
        self.assertEqual(public.status_code, 200)
        self.assertTrue(public.data["visibility"])

    def test_reviewed_word_exposes_only_current_public_clip_references(self):
        clip = Recording.objects.create(
            usage_dialect=self.word.usage_dialect,
            recorder=self.owner,
            visibility=True,
            recording_type=Recording.RecordingType.WORD,
            status=Recording.Status.PUBLISHED,
            publication_consent="public-display-v1",
            original_gloss="示例发音",
            audio_url="https://fixture.invalid/sample",
        )
        link = RecordingEntryLink.objects.create(
            entry=self.word,
            recording=clip,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        path = f"/heritage/article-words/{self.word.pk}/"
        client = APIClient()
        refs = client.get(path).data["public_recordings"]
        self.assertEqual([ref["id"] for ref in refs], [clip.pk])
        self.assertEqual(refs[0]["entry_links"][0]["entry_id"], self.word.pk)
        self.assertNotIn("audio_url", refs[0])
        detail = client.get(f"/heritage/article-clips/{clip.pk}/").data
        self.assertEqual(detail["entry_links"][0]["entry"]["id"], self.word.pk)
        self.assertEqual(detail["recording_type"], "word")
        link.is_current = False
        link.save(update_fields=["is_current"])
        self.assertEqual(client.get(path).data["public_recordings"], [])
        self.assertEqual(
            client.get(f"/heritage/article-clips/{clip.pk}/").status_code, 404
        )

    def make_reference(self):
        clip = Recording.objects.create(
            usage_dialect=self.word.usage_dialect,
            visibility=True,
            status=Recording.Status.PUBLISHED,
            publication_consent="public-display-v1",
            audio_url="https://fixture.invalid/synthetic",
        )
        link = RecordingEntryLink.objects.create(
            entry=self.word,
            recording=clip,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        return clip, link

    def test_unreviewed_words_and_hidden_source_owner_block_every_path(self):
        clip, _ = self.make_reference()
        word_path = f"/heritage/article-words/{self.word.pk}/"
        clip_path = f"/heritage/article-clips/{clip.pk}/"
        client = APIClient()
        client.force_login(self.owner)
        for status in (
            Entry.Status.DRAFT,
            Entry.Status.DISPUTED,
            Entry.Status.REVIEWED,
        ):
            Entry.objects.filter(pk=self.word.pk).update(status=status)
            if status == Entry.Status.REVIEWED:
                SourceRecord.objects.create(
                    entry=self.word,
                    source_key="private",
                    kind=SourceRecord.Kind.ENTRY,
                    raw={"test": "隐藏来源"},
                    edition=DictionaryEdition.objects.create(
                        scope=self.word.usage_dialect,
                        public=False,
                        source="synthetic",
                        title="隐藏来源",
                        edition="fixture",
                    ),
                    evidence=EvidenceRecord.objects.create(
                        source_type=EvidenceRecord.SourceType.BOOK
                    ),
                )
            with self.subTest(status=status):
                result = client.get("/heritage/article-words/", {"status": status})
                self.assertEqual(result.data["results"], [])
                self.assertEqual(
                    client.get(
                        "/heritage/article-words/playable/", {"ids": self.word.pk}
                    ).json(),
                    {"ids": []},
                )
                for path in (word_path, clip_path):
                    self.assertEqual(client.get(path).status_code, 404)

    def test_old_visibility_flag_does_not_override_withdrawal_or_absent_consent(self):
        clip, link = self.make_reference()
        word_path = f"/heritage/article-words/{self.word.pk}/"
        clip_path = f"/heritage/article-clips/{clip.pk}/"
        self.assertEqual(self.client.get(clip_path).status_code, 200)
        for change in (
            {"visibility": False},
            {"status": Recording.Status.WITHDRAWN},
            {"status": Recording.Status.DRAFT},
            {"publication_consent": ""},
            {"recording_type": Recording.RecordingType.PHRASE},
        ):
            with self.subTest(change=change):
                Recording.objects.filter(pk=clip.pk).update(**change)
                self.assertEqual(self.client.get(clip_path).status_code, 404)
                self.assertEqual(
                    self.client.get(word_path).json()["public_recordings"], []
                )
                Recording.objects.filter(pk=clip.pk).update(
                    **{name: getattr(clip, name) for name in change}
                )
        sense = EntrySense.objects.create(
            entry=self.word, gloss="待审义项", sense_number=1
        )
        RecordingEntryLink.objects.filter(pk=link.pk).update(sense=sense)
        self.assertEqual(self.client.get(clip_path).status_code, 404)
        self.assertEqual(self.client.get(word_path).json()["public_recordings"], [])

    def test_suggestions_only_search_reviewed_current_primary_writings(self):
        writing = EntryWriting.objects.create(
            entry=self.word,
            writing=WritingForm.objects.create(text="合成词"),
            relation_type=EntryWriting.RelationType.PRIMARY,
        )
        query = {
            "search": "合成",
            "mode": "literal",
            "status": "reviewed",
            "page_size": 5,
        }
        path = "/heritage/article-words/"
        self.assertEqual(self.client.get(path, query).json()["results"], [])
        EntryWriting.objects.filter(pk=writing.pk).update(
            status=EntryWriting.Status.REVIEWED
        )
        data = self.client.get(path, query).json()["results"][0]
        self.assertEqual(data["display_writing"], "合成词")
        self.assertEqual(data["status"], "reviewed")
        self.assertTrue(data["visibility"])
        self.assertNotIn("summary", data)
        self.assertEqual(self.client.post(path, {}).status_code, 405)
        self.assertEqual(self.client.get(path + str(2**63) + "/").status_code, 404)

    def test_minimal_media_projection_and_station_boundaries(self):
        clip, _ = self.make_reference()
        media = RecordingMedia.objects.create(
            owner=self.owner, content=b"test", duration_ms=100
        )
        Recording.objects.filter(pk=clip.pk).update(media=media)
        path = f"/heritage/article-clips/{clip.pk}/"
        word = f"/heritage/article-words/{self.word.pk}/"
        response = self.client.get(path)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.json()["media_id"], str(media.pk))
        self.assertEqual(
            set(response.json()),
            {"id", "visibility", "status", "recording_type", "entry_links", "media_id"},
        )
        self.assertEqual(
            self.client.get(word).json()["public_recordings"][0]["id"], clip.pk
        )
        for url in (path, word):
            self.assertEqual(
                self.client.get(url, HTTP_X_BOX_STATION="pxm").status_code, 404
            )
        SiteSettings.objects.update_or_create(
            pk=1, defaults={"remote_capabilities": {"article_read": False}}
        )
        for url in (path, word, "/heritage/article-words/"):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_batch_only_returns_playable_word_ids_and_rechecks_each_request(self):
        clip, _ = self.make_reference()
        other = Entry.objects.create(summary="仅有文字", status=Entry.Status.REVIEWED)
        path = "/heritage/article-words/playable/"
        ids = f"{other.pk},{self.private.pk},{self.word.pk},{self.word.pk}"
        client = APIClient()
        client.force_login(self.owner)
        result = client.get(path, {"ids": ids})
        self.assertEqual(result.json(), {"ids": [self.word.pk]})
        self.assertIn("no-store", result["Cache-Control"])
        self.assertEqual(
            client.get(path, {"ids": ids}, HTTP_X_BOX_STATION="pxm").json(), {"ids": []}
        )
        Recording.objects.filter(pk=clip.pk).update(audio_url="https://")
        self.assertEqual(client.get(path, {"ids": ids}).json(), {"ids": []})
        self.assertEqual(
            client.get(f"/heritage/article-clips/{clip.pk}/").status_code, 404
        )
        Recording.objects.filter(pk=clip.pk).update(
            audio_url=clip.audio_url, status=Recording.Status.WITHDRAWN
        )
        self.assertEqual(client.get(path, {"ids": ids}).json(), {"ids": []})

    def test_batch_rejects_invalid_or_excessive_ids(self):
        path = "/heritage/article-words/playable/"
        for value in (
            "",
            "1,-2",
            "0",
            "3,x",
            str(2**63),
            ",".join(["1"] * 51),
            ["1", "2"],
        ):
            with self.subTest(value=value):
                self.assertEqual(self.client.get(path, {"ids": value}).status_code, 400)
