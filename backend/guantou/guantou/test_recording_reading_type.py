from django.contrib.auth.models import User
from django.test import TestCase
from files.recording_media import media_url
from rest_framework.test import APIClient

from .dialect_codes import resolve_dialect
from .models import (
    Dialect,
    Entry,
    EntryWriting,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    RecordingMedia,
    WritingForm,
)


class RecordingReadingTypeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="reading-type-owner")
        cls.dialect = Dialect.objects.create(
            name="合成点", code="合成点", parent=resolve_dialect("闽.莆仙.莆田")
        )
        cls.entry = Entry.objects.create(
            usage_dialect=cls.dialect,
            summary="合成词义",
            visibility=True,
            status=Entry.Status.REVIEWED,
        )
        EntryWriting.objects.create(
            entry=cls.entry,
            writing=WritingForm.objects.create(text="甲", normalized_text="甲"),
            relation_type=EntryWriting.RelationType.PRIMARY,
            status=EntryWriting.Status.REVIEWED,
        )

    def setUp(self):
        self.owner_api = APIClient()
        self.owner_api.force_authenticate(user=self.owner)

    def post_recording(self, **overrides):
        media = RecordingMedia.objects.create(
            owner=self.owner, duration_ms=300, content=b"example audio"
        )
        return self.owner_api.post(
            "/recordings/",
            {
                "audio_url": media_url(media.pk),
                "usage_dialect_id": self.dialect.pk,
                "primary_entry_id": self.entry.pk,
                "original_writing": "甲",
                "original_gloss": "合成词义",
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
                **overrides,
            },
            format="json",
        )

    def new_recording(self, **options):
        response = self.post_recording(**options)
        self.assertEqual(response.status_code, 201, response.json())
        return Recording.objects.get(pk=response.json()["id"]), response.json()

    def test_choices_save_as_a_recording_declaration_and_no_dictionary_variant(self):
        for value, label in Recording.ReadingType.choices:
            with self.subTest(reading_type=value):
                item, result = self.new_recording(reading_type=value)
                self.assertEqual(result["reading_type"], value)
                self.assertEqual(result["reading_type_label"], label)
                self.assertEqual(item.reading_type, value)
                evidence = EvidenceRecord.objects.get(claim_links__recording=item)
                self.assertEqual(
                    evidence.source_metadata[Recording.READING_TYPE_KEY], value
                )
        self.assertFalse(PronunciationVariant.objects.exists())

    def test_public_list_and_character_entry_preserve_the_declared_label(self):
        item, _ = self.new_recording(reading_type="colloquial")
        Recording.objects.filter(pk=item.pk).update(
            status=Recording.Status.PUBLISHED, visibility=True
        )
        result = self.client.get("/recordings/", {"entry_id": self.entry.pk}).json()[
            "results"
        ]
        self.assertEqual(result[0]["reading_type_label"], "白读")
        self.assertEqual(
            self.client.get(f"/recordings/{item.pk}/").json()["reading_type"],
            "colloquial",
        )
        reading_data = self.client.get(
            "/entries/character-readings/", {"text": "甲"}
        ).json()
        entries = reading_data[0]["entries"]
        clip = entries[0]["recordings"][0]
        self.assertEqual(clip["reading_type_label"], "白读")
        self.assertEqual(clip["recording_type"], "word")
        self.assertEqual(clip["link_role"], "primary")

    def test_character_clip_describes_the_current_role_for_this_entry(self):
        item, _ = self.new_recording()
        Recording.objects.filter(pk=item.pk).update(
            status=Recording.Status.PUBLISHED, visibility=True
        )

        def clips():
            data = self.client.get(
                "/entries/character-readings/", {"text": "甲"}
            ).json()
            return data[0]["entries"][0]["recordings"]

        item.entry_links.create(
            entry=self.entry,
            role=RecordingEntryLink.Role.MENTION,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        self.assertEqual([clip["link_role"] for clip in clips()], [""])
        item.entry_links.filter(role=RecordingEntryLink.Role.PRIMARY).update(
            is_current=False
        )
        self.assertEqual([clip["link_role"] for clip in clips()], ["mention"])
        Recording.objects.filter(pk=item.pk).update(
            status=Recording.Status.WITHDRAWN, visibility=False
        )
        self.assertEqual(clips(), [])

    def test_old_and_invalid_inputs_can_never_be_inferred_from_the_written_form(self):
        item, result = self.new_recording()
        self.assertFalse(item.metadata)
        self.assertEqual(result["reading_type"], "unknown")
        for options in (
            {"reading_type": "general"},
            {"reading_type": "colloquial", "recording_type": "example"},
        ):
            with self.subTest(options=options):
                response = self.post_recording(**options)
                self.assertEqual(response.status_code, 400, response.json())
        self.assertEqual(Recording.objects.count(), 1)

    def test_rejected_resubmission_revises_only_the_current_declaration(self):
        item, _ = self.new_recording(reading_type="literary")
        original = EvidenceRecord.objects.get(claim_links__recording=item)
        Recording.objects.filter(pk=item.pk).update(status=Recording.Status.REJECTED)
        url = f"/recordings/{item.pk}/resubmit/"
        payload = {
            "publication_consent": "public-display-v1",
            "speaker_consent_source": "self",
            "original_gloss": "自然卫星",
            "reading_type": "both",
        }
        response = self.owner_api.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        item.refresh_from_db()
        self.assertEqual(item.reading_type, "both")
        self.assertEqual(item.status, Recording.Status.DRAFT)
        revised = EvidenceRecord.objects.get(claim_links__recording=item)
        self.assertNotEqual(original.pk, revised.pk)
        self.assertEqual(revised.source_metadata[Recording.READING_TYPE_KEY], "both")
        original.refresh_from_db()
        self.assertEqual(
            original.source_metadata[Recording.READING_TYPE_KEY], "literary"
        )
        payload.pop("reading_type")
        replacement = RecordingMedia.objects.create(
            owner=self.owner, duration_ms=280, content=b"replacement audio"
        )
        payload["audio_url"] = media_url(replacement.pk)
        Recording.objects.filter(pk=item.pk).update(status=Recording.Status.REJECTED)
        response = self.owner_api.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        item.refresh_from_db()
        self.assertEqual(item.reading_type, "unknown")
        self.assertEqual(item.media_id, replacement.pk)
        self.assertFalse(PronunciationVariant.objects.exists())
