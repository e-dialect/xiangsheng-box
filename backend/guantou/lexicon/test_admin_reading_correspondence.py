from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from guantou.models import (
    CurationAction,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    WritingForm,
)
from .importing import EditionImporter
from .testing import use_test_literary
from .management.commands.import_hinghwa_lexicon import dialects
from .models import LiteraryRevision
from .sources import LITERARY

URL = "admin:guantou_pronunciationvariant_correspondence"


class CorrespondenceAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        use_test_literary(cls)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "xíng,行,行,1,文,zin1,,,～甲。,7,双源一致,\n",
                encoding="utf8",
            )
            edition, _ = EditionImporter(
                LITERARY, "synthetic", path, dialects(), publish=True
            ).run()
        cls.source = edition.records.get()
        cls.ref = LiteraryRevision.objects.create(
            record=cls.source,
            checksum="a" * 64,
            corrected_form="行",
            rhyme="梗開二平庚·匣母(甲乙切)",
            suggestion="private-note",
        )
        cls.variant = cls.source.entry.pronunciation_variants.get()
        cls.actor = User.objects.create(
            username="synthetic", is_staff=True, is_superuser=True
        )
        cls.url = reverse(URL, args=(cls.variant.pk,))

    def setUp(self):
        self.client.force_login(self.actor)

    def payload(self, page):
        return {
            "snapshot": page.context["snapshot"],
            "intent": "approve",
            "proof": self.source.evidence_id,
            "reference": self.ref.pk,
        }

    def test_authorization_scope_csrf_and_stale_state(self):
        limited = Client()
        limited.force_login(User.objects.create(username="staff", is_staff=True))
        self.assertEqual(limited.get(self.url).status_code, 403)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.actor)
        self.assertEqual(strict.post(self.url, {}).status_code, 403)
        with self.settings(BOX_STATION_ROOTS={"city": "闽.莆仙.莆田.城里"}):
            self.assertEqual(
                self.client.get(self.url, HTTP_X_BOX_STATION="city").status_code, 404
            )
        self.assertContains(
            self.client.get(reverse("admin:guantou_pronunciationvariant_changelist")),
            self.url,
        )
        self.assertContains(
            self.client.get(reverse("admin:guantou_pronunciationvariant_tone_plan")),
            self.url,
        )
        page = self.client.get(self.url)
        self.assertContains(page, "候选 · 未核准")
        self.assertContains(page, "xíng")
        self.assertNotContains(page, "private-note")
        data = self.payload(page)
        self.assertEqual(
            self.client.post(self.url, {**data, "reference": 99999999}).status_code, 400
        )
        self.assertEqual(
            self.client.post(self.url, {**data, "position": "自填"}).status_code, 400
        )
        self.assertFalse(CurationAction.objects.exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(
            self.client.post(self.url, {**data, "intent": "withdraw"}).status_code, 400
        )
        self.assertContains(self.client.get(self.url), "已核准")
        self.assertEqual(CurationAction.objects.count(), 1)

    def test_independent_review_requires_live_approved_same_character_reference(self):
        point = dialects()["城里"]
        entry = Entry.objects.create(
            usage_dialect=point, status="reviewed", visibility=True
        )
        EntrySense.objects.create(entry=entry, gloss="演示义", status="reviewed")
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text="行"),
            status="reviewed",
            relation_type="primary",
        )
        variant = PronunciationVariant.objects.create(
            entry=entry, dialect=point, status="reviewed", ipa="xa12"
        )
        proof = EvidenceRecord.objects.create(
            source_type="fieldwork",
            original_writing="行",
            original_pronunciation="xa12",
            citation="演示资料",
        )
        EvidenceLink.objects.create(
            evidence=proof, pronunciation_variant=variant, relation_type="supports"
        )
        url = reverse(URL, args=(variant.pk,))
        no_source = self.client.get(url)
        self.assertNotContains(no_source, "核准对应</button>")
        self.assertEqual(
            self.client.post(
                self.url, self.payload(self.client.get(self.url))
            ).status_code,
            302,
        )
        page = self.client.get(url)
        self.assertContains(page, "演示资料")
        payload = {**self.payload(page), "proof": proof.pk}
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertTrue(self.client.get(url).context["current"]["approved"])
        approved = self.client.get(self.url)
        self.assertEqual(
            self.client.post(
                self.url,
                {"snapshot": approved.context["snapshot"], "intent": "withdraw"},
            ).status_code,
            302,
        )
        stale = self.client.get(url)
        self.assertContains(stale, "上次核定已失效")
        self.assertFalse(stale.context["current"])
        self.assertEqual(
            self.client.post(
                url, {"snapshot": stale.context["snapshot"], "intent": "withdraw"}
            ).status_code,
            302,
        )
