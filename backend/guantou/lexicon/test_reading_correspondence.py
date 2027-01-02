from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from guantou import reading_scheme
from guantou.models import (
    Dialect,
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
from .queries import with_expression_details
from .reading_correspondence import (
    _book_location,
    mandarin,
    position_group,
    review_correspondence,
)
from .sources import LITERARY

POSITION = "梗開二平庚·匣母(甲乙切)"


class CorrespondenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        use_test_literary(cls)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "xíng,行,行,1,文,zin1,,,～甲。,7,双源一致,\n"
                "háng,行,行,2,文,gin2,,,～乙。,8,双源一致,\n",
                encoding="utf8",
            )
            cls.edition, _ = EditionImporter(
                LITERARY, "synthetic", path, dialects(), publish=True
            ).run()
        cls.first, cls.other = cls.edition.records.order_by("id")
        cls.variant = cls.first.entry.pronunciation_variants.get()
        cls.sense = cls.first.entry.senses.get()
        cls.scope = cls.edition.scope.descendant_ids()
        for row in (cls.first, cls.other):
            LiteraryRevision.objects.create(
                record=row,
                checksum="a" * 64,
                corrected_form="行",
                rhyme=POSITION,
                inferred="private-guess",
                suggestion="private-review",
            )
        cls.actor = User.objects.create(
            username="synthetic", is_superuser=True, is_staff=True
        )

    def form(self, view="readings"):
        response = self.client.get(
            "/lexicon/forms/", {"writing": "行", "view": view}, HTTP_X_BOX_STATION="pxm"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertNotIn("private-", str(payload))
        self.assertNotIn(POSITION, str(payload))
        return {r["id"]: r.get("reading_correspondence") for r in payload["results"]}

    def test_book_is_not_cross_dialect_approval(self):
        expected = dict(
            variant_id=self.variant.pk,
            group=position_group("行", POSITION),
            mandarin="xíng",
            approved=False,
        )
        self.assertEqual(self.form()[self.sense.pk], expected)
        self.assertEqual(self.form("character")[self.sense.pk], expected)
        self.assertNotEqual(
            position_group("行", POSITION.replace("乙", "丙")), expected["group"]
        )
        self.assertNotEqual(position_group("形", POSITION), expected["group"])
        self.assertFalse(position_group("行", POSITION + "、" + POSITION))
        self.assertFalse(mandarin("xing"))
        self.assertFalse(mandarin("xíng/háng"))
        self.assertFalse(mandarin("hǎò"))
        self.assertFalse(mandarin("bǔa"))
        self.assertEqual(mandarin("zhōng"), "zhōng")
        options = dict(
            actor=self.actor,
            scope=self.scope,
            sense_id=self.sense.pk,
            variant_id=self.variant.pk,
            evidence_id=self.first.evidence_id,
            writing="行",
        )
        with self.assertRaises(ValidationError):
            review_correspondence(**options, position=POSITION.replace("乙", "丙"))
        review_correspondence(**options, position=POSITION)
        self.assertTrue(self.form()[self.sense.pk]["approved"])
        review_correspondence(**options, position=None)
        self.assertFalse(self.form()[self.sense.pk]["approved"])
        LiteraryRevision.objects.filter(record=self.first).update(rhyme="多候选")
        self.assertNotIn("group", self.form()[self.sense.pk])
        PronunciationVariant.objects.filter(pk=self.variant.pk).update(
            plan_romanization="ka3"
        )
        self.assertIsNone(self.form()[self.sense.pk])

    def test_questionable_competing_source_blocks_mandarin_and_disputed_evidence_blocks_group(
        self,
    ):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "homophone.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "háng,行,行,3,文,zin1,,,～丙。,9,双源一致,\n",
                encoding="utf8",
            )
            edition, _ = EditionImporter(
                LITERARY, "homophone", path, dialects(), publish=True
            ).run()
        row = edition.records.get()
        LiteraryRevision.objects.create(
            record=row,
            checksum="b" * 64,
            corrected_form="行",
            rhyme=POSITION,
            questionable=True,
        )
        result = self.form()
        self.assertNotIn("mandarin", result[self.sense.pk])
        self.assertIsNone(result[row.entry.senses.get().pk])
        edition.public = False
        edition.save(update_fields=["public"])
        self.assertEqual(self.form()[self.sense.pk]["mandarin"], "xíng")
        EvidenceLink.objects.create(
            evidence=self.first.evidence,
            pronunciation_variant=self.variant,
            relation_type="disputes",
        )
        self.assertIsNone(self.form()[self.sense.pk])

    def test_independent_source_requires_explicit_review_and_live_snapshot(self):
        point = dialects()["城里"]
        entry = Entry.objects.create(
            usage_dialect=point,
            status="reviewed",
            visibility=True,
            metadata={"reviewed_reading_correspondences": [{"approved": True}]},
        )
        sense = EntrySense.objects.create(entry=entry, gloss="义项", status="reviewed")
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
        self.assertIsNone(self.form()[sense.pk])
        options = dict(
            sense_id=sense.pk,
            variant_id=variant.pk,
            evidence_id=proof.pk,
            writing="行",
            position=POSITION,
        )
        with self.assertRaises(PermissionDenied):
            review_correspondence(**options, actor=User(), scope=self.scope)
        with self.assertRaises(ValidationError):
            review_correspondence(**options, actor=self.actor, scope=set())
        review_correspondence(**options, actor=self.actor, scope=self.scope)
        self.assertEqual(
            self.form()[sense.pk],
            dict(
                variant_id=variant.pk,
                group=position_group("行", POSITION),
                approved=True,
            ),
        )
        PronunciationVariant.objects.filter(pk=variant.pk).update(ipa="xa13")
        self.assertIsNone(self.form()[sense.pk])

    def test_book_city_projection_keeps_source_but_invalidates_old_approval(self):
        self.enterContext(patch.dict(reading_scheme.LITERARY_OPEN, {"in": "ing"}))
        self.enterContext(patch.dict(reading_scheme.INITIALS, {"t": "d", "ts": "z"}))
        self.enterContext(patch.dict(reading_scheme.FINALS, {"iŋ": "ing"}))
        variants = PronunciationVariant.objects.filter(pk=self.variant.pk)
        variants.update(plan_romanization="zing1")
        review_correspondence(
            actor=self.actor,
            scope=self.scope,
            sense_id=self.sense.pk,
            variant_id=self.variant.pk,
            evidence_id=self.first.evidence_id,
            writing="行",
            position=POSITION,
        )
        self.assertTrue(self.form()[self.sense.pk]["approved"])
        parent = self.edition.scope
        for part in ("洋面", "城里", "荔城"):
            parent = Dialect.objects.create(parent=parent, name=part, code=part)
        parent.external_refs = {
            "puxian_v2_zone": "I-1a",
            "taxonomy_v2": {
                "level": "micro",
                "macro_2char": "洋面",
                "sub_2char": "城里",
                "micro_2char": "荔城",
                "micro_code": "I-1a",
            },
        }
        parent.save(update_fields=["external_refs"])
        projection = dict(
            dialect_id=parent.pk,
            ipa="tsiŋ533",
            ipa_context="citation",
            plan_note="文读字汇原拼写转写 · 荔城本调 IPA 据城里方案转换",
        )
        variants.update(**projection)
        rows = with_expression_details(
            EntrySense.objects.filter(pk=self.sense.pk), None, "entry"
        )
        loaded = rows.get().entry.lexicon_pronunciations[0]
        with patch.dict(
            reading_scheme.INITIALS,
            {"tsh": "c", "ph": "p", "th": "t", "kh": "k", "h": "h"},
        ):
            for plan, onset in (("c", "ts"), ("p", "p"), ("t", "t"), ("k", "k")):
                loaded.plan_romanization = plan + "ing1"
                for mark in ("ʰ", "h"):
                    loaded.ipa = onset + mark + "iŋ533"
                    with self.subTest(ipa=loaded.ipa):
                        self.assertTrue(_book_location(self.sense, loaded, self.first))
                loaded.ipa = onset + "ʰiŋ13"
                self.assertFalse(_book_location(self.sense, loaded, self.first))
            loaded.plan_romanization = "hing1"
            loaded.ipa = "ʰiŋ533"
            self.assertFalse(_book_location(self.sense, loaded, self.first))
        # The city conversion requires an actual reviewed book annotation.
        # Keep the original spelling and all other projection fields valid.
        loaded.plan_romanization = "zing1"
        loaded.ipa = projection["ipa"]
        original_raw = self.first.raw.copy()
        self.assertTrue(_book_location(self.sense, loaded, self.first))
        for state in ("", "  \t", "待复核", None):
            with self.subTest(correction_status=state):
                self.first.raw = {**original_raw, "校对状态": state}
                self.assertFalse(_book_location(self.sense, loaded, self.first))
        self.first.raw = original_raw
        expected_code = parent.qualified_code
        with self.assertNumQueries(0):
            self.assertEqual(loaded.dialect.qualified_code, expected_code)
        expected = dict(
            variant_id=self.variant.pk,
            group=position_group("行", POSITION),
            mandarin="xíng",
            approved=False,
        )
        self.assertEqual(self.form()[self.sense.pk], expected)
        self.assertEqual(self.form("character")[self.sense.pk], expected)
        for change in (
            {"ipa": "tsiŋ13"},
            {"ipa": "tiŋ533"},
            {"ipa_context": "connected"},
            {"dialect_id": parent.parent_id},
            {"plan_note": ""},
        ):
            with self.subTest(change=change):
                variants.update(**{**projection, **change})
                self.assertIsNone(self.form()[self.sense.pk])
        variants.update(**projection)
        LiteraryRevision.objects.filter(record=self.first).update(questionable=True)
        self.assertIsNone(self.form()[self.sense.pk])
        LiteraryRevision.objects.filter(record=self.first).update(questionable=False)
        self.edition.public = False
        self.edition.save(update_fields=["public"])
        hidden = self.client.get(
            "/lexicon/forms/",
            {"writing": "行", "view": "readings"},
            HTTP_X_BOX_STATION="pxm",
        )
        self.assertEqual(hidden.status_code, 404)
