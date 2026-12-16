from datetime import timedelta

from django.contrib import admin
from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from guantou.dialect_codes import resolve_dialect
from guantou.hinghwa_accents import ROOT
from guantou.models import Entry, EvidenceRecord
from siteconfig.models import RegionalGrant

from .admin import BookDisplayAdmin, LegacyBookCreditAdmin, SourceRecordAdmin
from .models import BookDisplay, DictionaryEdition, LegacyBookCredit, SourceRecord
from .sources import DICTIONARY, JMCH, LEGACY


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
