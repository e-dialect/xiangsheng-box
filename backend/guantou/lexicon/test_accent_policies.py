from datetime import timedelta
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from guantou.dialect_codes import resolve_dialect
from guantou.hinghwa_accents import ROOT
from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceRecord,
    Recording,
    RecordingEntryLink,
)
from guantou.orthography import shared_form
from heritage.models import Reading
from siteconfig.models import RegionalGrant

from .admin import BookDisplayAdmin, LegacyBookCreditAdmin, SourceRecordAdmin
from .models import BookDisplay, DictionaryEdition, LegacyBookCredit, SourceRecord
from .sources import DICTIONARY, JMCH, LEGACY


@override_settings(BOX_STATION_ROOTS={"pxm": ROOT})
class AccentDirectoryPolicyTests(TestCase):
    """A tiny operator-supplied catalogue, independent of the private survey."""

    def setUp(self):
        parent = resolve_dialect(f"{ROOT}.莆田")
        self.nodes = [
            Dialect.objects.create(parent=parent, name=name, code=name)
            for name in ("甲点", "乙点")
        ]
        first, second = [node.qualified_code for node in self.nodes]
        self.codes = [first, second]
        self.catalogue = {
            "dialects": [
                {
                    "code": code,
                    "aliases": [],
                    "reference_path": [code],
                    "slice_key": "test",
                }
                for code in self.codes
            ],
            "branches": [{"key": "test", "children": [], "default_dialect": first}],
            "places": [],
        }
        survey = {
            "source": "Synthetic",
            "points": [
                {"key": key, "code": code}
                for key, code in (("A", first), ("B", first), ("C", second))
            ],
            "pairs": [{"a": "A", "b": "B"}, {"a": "B", "b": "C"}],
        }
        self.enterContext(
            patch("lexicon.accents.accent_catalog", return_value=self.catalogue)
        )
        self.enterContext(patch("lexicon.accents.load_phonology", return_value=survey))

    def get_catalogue(self, station="pxm"):
        response = self.client.get("/lexicon/accents/", HTTP_X_BOX_STATION=station)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_comparison_keeps_both_samples_and_respects_scope_at_both_ends(self):
        self.assertEqual(len(self.get_catalogue()["phonology"]["pairs"]), 2)
        scope = self.codes[0]
        with self.settings(BOX_STATION_ROOTS={"village": scope}):
            subset = self.get_catalogue("village")["phonology"]
        self.assertEqual([p["code"] for p in subset["points"]], [scope, scope])
        self.assertEqual(subset["pairs"], [{"a": "A", "b": "B"}])

    def test_microzones_leave_points_and_survey_intact_and_hide_private_notes(self):
        baseline = self.get_catalogue()
        for node, name in zip(self.nodes, ("甲微片", "乙微片"), strict=True):
            node.external_refs = {
                "taxonomy_v2": {
                    "micro_2char": name,
                    "private_note": "internal-project-note",
                }
            }
            node.save(update_fields=["external_refs"])
        catalog = self.get_catalogue()
        self.assertEqual(catalog["places"], baseline["places"])
        self.assertEqual(catalog["phonology"], baseline["phonology"])
        for old, row, name in zip(
            baseline["dialects"], catalog["dialects"], ("甲微片", "乙微片"), strict=True
        ):
            self.assertEqual(row, {**old, "taxonomy_v2": {"micro_2char": name}})

    def test_alias_is_used_only_until_the_canonical_point_is_installed(self):
        entry = self.catalogue["dialects"][0]
        canonical = f"{ROOT}.莆田.新甲"
        entry.update(code=canonical, aliases=[self.codes[0]])
        row = self.get_catalogue()["dialects"][0]
        self.assertEqual(row["id"], self.nodes[0].pk)
        self.assertIn(canonical, row["aliases"])
        self.nodes[0].code = "新甲"
        self.nodes[0].save(update_fields=["code"])
        revised = self.get_catalogue()["dialects"][0]
        self.assertEqual(revised["code"], canonical)
        self.assertEqual(revised["id"], row["id"])
        self.assertIn(self.codes[0], revised["aliases"])

    def test_attestation_counts_are_point_specific_and_public(self):
        self.enterContext(
            patch("lexicon.accents.CHARACTER_SITES", {"甲地": self.codes[0]})
        )
        for i, (locality, ipa) in enumerate(
            (("甲地", "a"), ("甲地", ""), ("丙地", "b")), start=1
        ):
            Reading.objects.create(
                source_id=i, character="字", locality=locality, ipa=ipa
            )
        for idx, (dialect, visible, state, consent) in enumerate(
            [
                (self.nodes[0], True, "published", "public-display-v1"),
                (self.nodes[0], False, "published", "public-display-v1"),
                (self.nodes[0], True, "withdrawn", "public-display-v1"),
                (self.nodes[0], True, "published", ""),
                (self.nodes[1], True, "published", "public-display-v1"),
            ]
        ):
            Recording.objects.create(
                usage_dialect=dialect,
                audio_url=f"https://example.test/audio-{idx}.mp3",
                original_gloss="local-attestation-content",
                visibility=visible,
                status=state,
                publication_consent=consent,
            )
        dataset = self.get_catalogue()
        self.assertEqual(
            [(r["recording_count"], r["character_count"]) for r in dataset["dialects"]],
            [(1, 1), (1, 0)],
        )
        for private in ("local-attestation-content", "example.test", "latitude"):
            self.assertNotIn(private, str(dataset))
        with self.settings(BOX_STATION_ROOTS={"town": self.codes[1]}):
            only = self.get_catalogue("town")
        self.assertEqual([row["id"] for row in only["dialects"]], [self.nodes[1].pk])
        self.assertEqual(only["dialects"][0]["character_count"], 0)
        self.assertEqual(only["dialects"][0]["recording_count"], 1)

    def test_sample_clips_prioritize_accepted_visible_entries_without_leaking_private_links(
        self,
    ):
        point = self.nodes[0]
        foreign = resolve_dialect("闽.闽东")

        def make_recording(index):
            return Recording.objects.create(
                usage_dialect=point,
                audio_url=f"https://example.test/sample-{index}.mp3",
                original_gloss="private-recording-gloss",
                visibility=True,
                status=Recording.Status.PUBLISHED,
                publication_consent="public-display-v1",
            )

        def make_entry(writing_text, gloss_text, *, dialect=point, visible=True):
            entry = Entry.objects.create(
                usage_dialect=dialect,
                summary=gloss_text,
                status=Entry.Status.REVIEWED,
                visibility=visible,
            )
            EntryWriting.objects.create(
                entry=entry,
                writing=shared_form(writing_text),
                relation_type=EntryWriting.RelationType.PRIMARY,
                status=EntryWriting.Status.REVIEWED,
                is_current=True,
            )
            EntrySense.objects.create(
                entry=entry,
                sense_number=1,
                gloss=gloss_text,
                status=EntrySense.Status.REVIEWED,
            )
            return entry

        unlinked = make_recording(1)
        suggested_rec = make_recording(2)
        hidden_entry_rec = make_recording(3)
        foreign_entry_rec = make_recording(4)
        linked_first = make_recording(5)
        linked_second = make_recording(6)

        suggested_entry = make_entry("待核词", "不应在未接受关联前公开")
        RecordingEntryLink.objects.create(
            recording=suggested_rec,
            entry=suggested_entry,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.SUGGESTED,
            is_current=True,
        )
        hidden_entry = make_entry("隐藏词", "私有词条释义", visible=False)
        RecordingEntryLink.objects.create(
            recording=hidden_entry_rec,
            entry=hidden_entry,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )
        foreign_entry = make_entry("外区词", "站外词条释义", dialect=foreign)
        RecordingEntryLink.objects.create(
            recording=foreign_entry_rec,
            entry=foreign_entry,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )

        entry_a = make_entry("红团", "年节蒸制的红色糯米印糕")
        entry_b = make_entry("索面", "传统手工发酵细寿面")
        RecordingEntryLink.objects.create(
            recording=linked_first,
            entry=entry_a,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )
        RecordingEntryLink.objects.create(
            recording=linked_second,
            entry=entry_b,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )

        row = self.get_catalogue()["dialects"][0]
        self.assertEqual(row["recording_count"], 6)
        self.assertEqual(
            row["sample_recording_ids"], [linked_first.pk, linked_second.pk]
        )
        self.assertEqual(
            row["sample_clips"],
            [
                {
                    "recording_id": linked_first.pk,
                    "entry_id": entry_a.pk,
                    "headword": "红团",
                    "gloss": "年节蒸制的红色糯米印糕",
                },
                {
                    "recording_id": linked_second.pk,
                    "entry_id": entry_b.pk,
                    "headword": "索面",
                    "gloss": "传统手工发酵细寿面",
                },
            ],
        )
        for forbidden in (
            "private-recording-gloss",
            "待核词",
            "隐藏词",
            "外区词",
            str(unlinked.pk) + "==",
        ):
            self.assertNotIn(forbidden, str(row))

        # When only one linked clip exists, keep it first and top up with one unlinked clip.
        RecordingEntryLink.objects.filter(recording=linked_second).update(
            is_current=False
        )
        single_linked_row = self.get_catalogue()["dialects"][0]
        self.assertEqual(single_linked_row["sample_recording_ids"][0], linked_first.pk)
        self.assertEqual(len(single_linked_row["sample_recording_ids"]), 2)
        self.assertEqual(
            single_linked_row["sample_clips"][0],
            {
                "recording_id": linked_first.pk,
                "entry_id": entry_a.pk,
                "headword": "红团",
                "gloss": "年节蒸制的红色糯米印糕",
            },
        )
        self.assertEqual(
            single_linked_row["sample_clips"][1],
            {"recording_id": unlinked.pk},
        )


@override_settings(BOX_STATION_ROOTS={"pxm": ROOT, "sub": f"{ROOT}.莆田"})
class InstitutionalBookPolicyTests(TestCase):
    def setUp(self):
        self.root = resolve_dialect(ROOT)
        self.local = resolve_dialect(f"{ROOT}.莆田")
        self.foreign = resolve_dialect("闽.闽东")
        self.policy = BookDisplay.objects.create(
            scope=self.root, source=DICTIONARY, anonymous=True
        )
        self.local_policy = BookDisplay.objects.create(scope=self.local, source=JMCH)
        self.foreign_policy = BookDisplay.objects.create(
            scope=self.foreign, source=DICTIONARY
        )
        self.manager = self.actor("manager", self.root, RegionalGrant.Role.MANAGER)
        self.editor = self.actor("editor", self.root, RegionalGrant.Role.EDITOR)
        self.foreign_manager = self.actor(
            "outside", self.foreign, RegionalGrant.Role.MANAGER
        )
        self.expired = self.actor(
            "expired", self.root, RegionalGrant.Role.MANAGER, days=-1
        )
        self.model_admin = BookDisplayAdmin(BookDisplay, admin.site)

    def actor(self, name, dialect, role, *, days=1):
        user = User.objects.create_user(username=f"accent-policy-{name}", is_staff=True)
        RegionalGrant.objects.create(
            user=user,
            dialect=dialect,
            role=role,
            valid_until=timezone.now() + timedelta(days=days),
        )
        return user

    def request(self, user, scope=None):
        request = RequestFactory().get("/admin/")
        request.user = user
        request.station_scope_ids = scope
        return request

    def test_only_current_scoped_manager_can_change_public_byline(self):
        allowed = self.request(self.manager)
        self.assertTrue(self.model_admin.has_change_permission(allowed, self.policy))
        self.assertEqual(
            set(self.model_admin.get_queryset(allowed)),
            {self.policy, self.local_policy},
        )
        self.assertFalse(self.model_admin.has_add_permission(allowed))
        self.assertFalse(self.model_admin.has_delete_permission(allowed, self.policy))

        for user in (self.editor, self.foreign_manager, self.expired):
            self.assertFalse(
                self.model_admin.has_change_permission(self.request(user), self.policy)
            )
        local_request = self.request(self.manager, set(self.local.descendant_ids()))
        self.assertFalse(
            self.model_admin.has_change_permission(local_request, self.policy)
        )
        self.assertEqual(
            list(self.model_admin.get_queryset(local_request)), [self.local_policy]
        )

        response_url = reverse(
            "admin:lexicon_bookdisplay_change", args=[self.policy.pk]
        )
        self.client.force_login(self.editor)
        self.assertEqual(
            self.client.post(response_url, {"_save": "Save"}).status_code, 403
        )
        self.policy.refresh_from_db()
        self.assertTrue(self.policy.anonymous)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(response_url).status_code, 200)
        self.assertEqual(
            self.client.post(
                response_url,
                {
                    "_save": "Save",
                    "scope": self.foreign.pk,
                    "source": LEGACY,
                },
            ).status_code,
            302,
        )
        self.policy.refresh_from_db()
        self.assertEqual(
            (self.policy.scope_id, self.policy.source, self.policy.anonymous),
            (self.root.pk, DICTIONARY, False),
        )

    def test_editor_source_proofs_restrict_both_sides_to_their_region(self):
        def source(key, source_name, edition_scope, entry_scope):
            edition, _ = DictionaryEdition.objects.get_or_create(
                source=source_name,
                edition=str(edition_scope.pk),
                defaults={
                    "title": source_name,
                    "scope": edition_scope,
                    "checksum": "a" * 64,
                    "public": True,
                },
            )
            return SourceRecord.objects.create(
                edition=edition,
                source_key=key,
                kind="entry",
                headword="词",
                locator="#" + key,
                raw={},
                entry=Entry.objects.create(usage_dialect=entry_scope, visibility=True),
                evidence=EvidenceRecord.objects.create(
                    source_type=EvidenceRecord.SourceType.BOOK
                ),
            )

        local_old = source("1", LEGACY, self.root, self.local)
        valid_book = source("2", JMCH, self.root, self.local)
        locally_filed_foreign_old = source("3", LEGACY, self.root, self.foreign)
        locally_filed_foreign_book = source("4", JMCH, self.root, self.foreign)
        local_old_for_foreign_book = source("5", LEGACY, self.root, self.local)
        valid = LegacyBookCredit.objects.create(
            record=local_old,
            proof=local_old.evidence,
            original=valid_book,
            match="exact",
        )
        LegacyBookCredit.objects.create(
            record=locally_filed_foreign_old,
            proof=locally_filed_foreign_old.evidence,
            match="unpaired",
        )
        LegacyBookCredit.objects.create(
            record=local_old_for_foreign_book,
            proof=local_old_for_foreign_book.evidence,
            original=locally_filed_foreign_book,
            match="revised",
        )
        requested = self.request(self.editor)
        credits = LegacyBookCreditAdmin(LegacyBookCredit, admin.site)
        source_records = SourceRecordAdmin(SourceRecord, admin.site)
        self.assertEqual(list(credits.get_queryset(requested)), [valid])
        self.assertEqual(
            set(source_records.get_queryset(requested)),
            {local_old, valid_book, local_old_for_foreign_book},
        )
        self.assertFalse(credits.has_add_permission(requested))
        self.assertFalse(credits.has_delete_permission(requested, valid))
        self.assertFalse(credits.get_queryset(self.request(self.manager)).exists())
        self.assertFalse(
            credits.get_queryset(
                self.request(self.editor, set(self.local.descendant_ids()))
            ).exists()
        )
