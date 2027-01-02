from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from guantou.models import (
    Concept,
    Entry,
    EntrySenseConcept,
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
from .models import (
    ConceptProfile,
    DictionaryEdition,
    ExpressionSource,
    LiteraryRevision,
    SourceRecord,
)
from .reading_correspondence import mandarin, position_group, review_correspondence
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

    def test_compact_meanings_are_exact_visible_and_sense_scoped(self):
        def attach(code, *, exact=True, public=True):
            concept = Concept.objects.create(code=code, label=code)
            ConceptProfile.objects.create(
                concept=concept, scope=self.edition.scope, public=public
            )
            link = EntrySenseConcept.objects.create(
                concept=concept,
                sense=self.sense,
                relation_type="exact" if exact else "related",
            )
            ExpressionSource.objects.create(link=link, record=self.first)
            return concept.pk

        wanted = attach("shared")
        other = attach("neighbor", exact=False)
        attach("private-concept", public=False)

        def links(view):
            response = self.client.get(
                "/lexicon/forms/",
                {"writing": "行", "view": view},
                HTTP_X_BOX_STATION="pxm",
            )
            self.assertEqual(response.status_code, 200)
            rows = response.json()["results"]
            self.assertNotIn("private-concept", str(rows))
            return {
                row["id"]: {(c["id"], c["relation_type"]) for c in row["concepts"]}
                for row in rows
            }

        compact = links("readings")
        self.assertEqual(compact[self.sense.pk], {(wanted, "exact")})
        self.assertEqual(compact[self.other.entry.senses.get().pk], set())
        self.assertEqual(
            links("character")[self.sense.pk],
            {(wanted, "exact"), (other, "related")},
        )
        self.edition.public = False
        self.edition.save(update_fields=["public"])
        withdrawn = self.client.get(
            "/lexicon/forms/",
            {"writing": "行", "view": "readings"},
            HTTP_X_BOX_STATION="pxm",
        )
        self.assertEqual(withdrawn.status_code, 404)
        self.assertNotIn("shared", str(withdrawn.content))

    def test_compact_meanings_recheck_each_exact_links_public_evidence(self):
        # This edition supports only one exact concept, not the continued
        # publication of the form or sense from the original edition.
        supplemental = DictionaryEdition.objects.create(
            source="supplemental",
            edition="synthetic",
            title="补充证据",
            scope=self.edition.scope,
            public=True,
        )
        extra = SourceRecord.objects.create(
            edition=supplemental,
            source_key="1",
            locator="页 1",
            kind=SourceRecord.Kind.READING,
            headword="行",
            raw={},
            entry=self.sense.entry,
            evidence=EvidenceRecord.objects.create(source_type="book"),
            owns_entry=False,
        )

        def attach(code, record):
            concept = Concept.objects.create(code=code, label=code)
            ConceptProfile.objects.create(
                concept=concept, scope=self.edition.scope, public=True
            )
            link = EntrySenseConcept.objects.create(
                concept=concept,
                sense=self.sense,
                relation_type=EntrySenseConcept.RelationType.EXACT,
            )
            ExpressionSource.objects.create(link=link, record=record)
            return concept.pk

        retained = attach("retained", self.first)
        withdrawn = attach("withdrawn", extra)

        def concepts(view):
            response = self.client.get(
                "/lexicon/forms/",
                {"writing": "行", "view": view},
                HTTP_X_BOX_STATION="pxm",
            )
            self.assertEqual(response.status_code, 200)
            row = next(
                row for row in response.json()["results"] if row["id"] == self.sense.pk
            )
            return {concept["id"] for concept in row["concepts"]}

        for view in ("readings", "character"):
            self.assertEqual(concepts(view), {retained, withdrawn})
        supplemental.public = False
        supplemental.save(update_fields=["public"])
        for view in ("readings", "character"):
            self.assertEqual(concepts(view), {retained})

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
