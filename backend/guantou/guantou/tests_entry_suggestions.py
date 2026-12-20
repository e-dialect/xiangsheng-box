from django.contrib.auth.models import AnonymousUser, User
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from siteconfig.stations import StationMiddleware

from .entry_suggestions import submit_suggestion
from .models import (
    Dialect,
    Entry,
    EntrySuggestion,
    EntryWriting,
    Recording,
    RecordingMedia,
    WritingForm,
)


class SuggestionTests(TestCase):
    def setUp(self):
        self.reader = User.objects.create_user("reader")
        self.entry = Entry.objects.create(summary="走路", visibility=True)
        self.data = {
            "entry_version": self.entry.updated_at.isoformat(),
            "original_value": "走路",
            "field": "summary",
            "proposed_value": "步行",
            "dialect_id": Dialect.objects.create(name="测试", code="suggest").pk,
            "explanation": "补充本地用法",
            "source": "本人日常用语",
        }

    def submit(self, **changes):
        return submit_suggestion(
            actor=self.reader, entry_id=self.entry.pk, data={**self.data, **changes}
        )

    def test_snapshot_survives_entry_change_and_deletion(self):
        row = self.submit(contributor_id=999, original_entry_id=999)
        original_id = self.entry.pk
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, "走路")
        self.entry.summary = "新释义"
        self.entry.save()
        self.entry.delete()
        row.refresh_from_db()
        self.assertIsNone(row.entry_id)
        self.assertEqual(row.original_entry_id, original_id)
        self.assertEqual(row.contributor, self.reader)
        self.assertEqual(row.original_value, "走路")
        self.assertEqual(row.proposed_value, "步行")

    def test_changed_primary_writing_requires_new_confirmation(self):
        form = WritingForm.objects.create(
            text="行", normalized_text="行", form_type="orthographic"
        )
        EntryWriting.objects.create(
            entry=self.entry, writing=form, relation_type="primary"
        )
        with self.assertRaises(ValidationError):
            self.submit(field="writing", original_value="")
        with self.assertRaises(ValidationError):
            self.submit(field="writing", original_value="行", proposed_value="行" * 161)
        row = self.submit(field="writing", original_value="行", proposed_value="行路")
        self.assertEqual(row.original_value, "行")

    def test_stale_or_incomplete_submissions_are_not_saved(self):
        for change in (
            {"entry_version": "2000-01-01T00:00:00Z"},
            {"source": " "},
            {"explanation": ""},
            {"proposed_value": " 走路 "},
            {"field": "visibility"},
            {"dialect_id": -1},
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.submit(**change)
        self.assertFalse(EntrySuggestion.objects.exists())

    def test_generated_target_follows_publication_even_for_its_recorder(self):
        recording = Recording.objects.create(
            media=RecordingMedia.objects.create(
                owner=self.reader,
                generated_entry=self.entry,
                content=b"fixture",
                duration_ms=100,
            ),
            usage_dialect_id=self.data["dialect_id"],
            recorder=self.reader,
            publication_consent="public-display-v1",
            status=Recording.Status.PUBLISHED,
            visibility=True,
        )
        saved = self.submit()
        recording.status = Recording.Status.WITHDRAWN
        recording.visibility = False
        recording.save(update_fields=["status", "visibility"])
        with self.assertRaises(NotFound):
            self.submit(proposed_value="新的建议")
        self.assertEqual(EntrySuggestion.objects.get(), saved)

    @override_settings(
        BOX_STATION_HOSTS={"testserver": "local"},
        BOX_STATION_ROOTS={"local": "suggest"},
    )
    def test_target_follows_current_station_scope(self):
        def check_scope(request):
            with self.assertRaises(NotFound):
                self.submit()
            return HttpResponse()

        self.entry.usage_dialect = Dialect.objects.create(name="异地", code="away")
        self.entry.save(update_fields=["usage_dialect"])
        response = StationMiddleware(check_scope)(RequestFactory().get("/"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(EntrySuggestion.objects.exists())
        self.assertEqual(self.submit().entry, self.entry)

    def test_only_authenticated_readers_and_public_current_entries(self):
        with self.assertRaises(PermissionDenied):
            submit_suggestion(
                actor=AnonymousUser(), entry_id=self.entry.pk, data=self.data
            )
        for change in (
            {"visibility": False},
            {
                "visibility": True,
                "status": Entry.Status.REDIRECTED,
                "canonical_entry": Entry.objects.create(summary="规范词条"),
            },
        ):
            Entry.objects.filter(pk=self.entry.pk).update(**change)
            with self.assertRaises(NotFound):
                self.submit()
        self.assertFalse(EntrySuggestion.objects.exists())
