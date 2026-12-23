"""Only whole-entry dialect labels on approved source fields narrow a reading."""

import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from guantou.hinghwa_usage import is_xianyou_usage, xianyou_usage_area
from guantou.models import Dialect
from guantou.reading_scheme import surface_tokens
from .citation_evidence import CitationGuide
from .importing import EditionImporter
from .management.commands.convert_puxian_readings import book_forms
from .management.commands.import_hinghwa_lexicon import dialects
from .sources import DICTIONARY, JMCH, LEGACY, LITERARY, xianyou_annotation
from .testing import add_test_localities, use_test_rules


class SourceUsageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        add_test_localities()
        cls.regions = dialects()

    def test_rejects_quoted_or_partial_usage_and_unrelated_sources(self):
        for text in ("仙游说法", "仙游说法。", " （仙遊說法） ", "仙游的说法"):
            self.assertTrue(is_xianyou_usage(text))
        for text in (
            "非仙游说法",
            "义项②为仙游说法",
            "仙游及山区说法",
            "去仙游。",
            "",
            None,
        ):
            self.assertFalse(is_xianyou_usage(text))
        for source in (JMCH, LEGACY, LITERARY):
            self.assertFalse(
                xianyou_annotation(
                    source, {"释义": "仙游说法", "definition": "仙游说法"}
                )
            )
        self.assertFalse(xianyou_annotation(DICTIONARY, {"备注": "仙游说法"}))

    def test_city_citation_excludes_xianyou_word_and_its_syllables(self):
        use_test_rules(self)
        rows = iter(
            [
                dict(zip("ABCDEF", ("id", "zi", "py", "ipa", "zou", "annotation"))),
                dict(
                    zip(
                        "ABCDEF",
                        ("1", "甲乙", "ga1 na2", "ka21 na13", "例", "仙游说法"),
                    )
                ),
                dict(zip("ABCDEF", ("2", "丙丁", "ba1 da2", "pa21 ta13", "例", ""))),
            ]
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.xlsx"
            path.write_bytes(b"fixture")
            with patch("lexicon.sources.xlsx_rows", return_value=rows):
                edition, _ = EditionImporter(
                    JMCH, "demo", path, self.regions, publish=True
                ).run()
        self.assertEqual(edition.records.count(), 2)
        county = edition.records.get(headword="甲乙")
        self.assertEqual(county.entry.usage_dialect, self.regions["城关"])
        self.assertTrue(county.entry.visibility)
        guide = CitationGuide.build(edition.records.all())
        self.assertNotIn(("甲乙", "ka21 na13"), guide.words)
        self.assertFalse(any(key[0] == "甲乙" for key in guide.natural))
        for char in "甲乙":
            self.assertNotIn(("城里", char), guide.candidates)
            self.assertFalse(any(key[0] == char for key in guide.tied))
        # The final tone is independently recoverable from the dictionary
        # contour. Only the initial citation must stay unresolved.
        for word, ipa, expected, evidence in [
            ("甲乙", "ka21 na13", "ga na2", "第1字本调待核"),
            ("丙丁", "pa21 ta13", "ba1 da2", "简明词汇"),
        ]:
            parts = surface_tokens(ipa, "城里")
            self.assertEqual(len(parts), 2)
            plan, note = guide.recover(word, ipa, "城里", parts)
            self.assertEqual(plan, expected)
            self.assertIn(evidence, note)

    def test_only_city_homograph_gets_city_conflict_note(self):
        use_test_rules(self)
        rows = iter(
            [
                dict(zip("ABCDEF", ("id", "zi", "py", "ipa", "zou", "annotation"))),
                dict(zip("ABCDEF", ("1", "甲", "ga1", "ka21", "例", "仙游说法"))),
                dict(zip("ABCDEF", ("2", "甲", "ga1", "ka21", "例", ""))),
            ]
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.xlsx"
            path.write_bytes(b"fixture")
            with patch("lexicon.sources.xlsx_rows", return_value=rows):
                edition, _ = EditionImporter(
                    JMCH, "demo", path, self.regions, publish=True
                ).run()
        warning = "跨书异注 · 仅城里"
        with patch.object(CitationGuide, "single_conflict", return_value=warning):
            call_command(
                "convert_puxian_readings",
                edition=edition.edition,
                apply=True,
                stdout=StringIO(),
            )
        notes = {
            row.entry.usage_dialect_id: row.entry.pronunciation_variants.get().plan_note
            for row in edition.records.all()
        }
        self.assertEqual(notes[self.regions["城里"].pk], warning)
        self.assertNotEqual(notes[self.regions["城关"].pk], warning)

    def test_microzone_import_keeps_annotation_through_reconversion(self):
        result = StringIO()
        call_command("sync_puxian_profiles_v2", public_directory=True, stdout=result)
        call_command(
            "sync_puxian_profiles_v2",
            public_directory=True,
            apply=True,
            confirm=json.loads(result.getvalue())["digest"],
            stdout=StringIO(),
        )
        area = Dialect.objects.get(external_refs__puxian_v2_zone="III-1a")
        county = self.regions["城关"]
        old_path = county.qualified_code
        Dialect.objects.filter(pk=county.pk).update(parent=area, aliases=[old_path])
        self.assertEqual(xianyou_usage_area(), area)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "jia,甲,甲,,文,ga1,,,示例,1,双源一致,仙游说法。\n"
                "yi,乙,乙,,文,i1,,,在仙游,1,双源一致,\n",
                encoding="utf-8",
            )
            edition, _ = EditionImporter(
                LITERARY, "demo", path, self.regions, publish=False
            ).run()
            plain = edition.records.get(headword="乙")
            self.assertEqual(plain.entry.usage_dialect_id, self.regions["莆仙"].pk)
            rows = iter(
                [
                    dict(zip("ABCDEF", ("id", "zi", "py", "ipa", "zou", "annotation"))),
                    dict(zip("ABCDEF", ("1", "甲", "ga1", "", "示例", "仙游说法"))),
                ]
            )
            with patch("lexicon.sources.xlsx_rows", return_value=rows):
                sheet, _ = EditionImporter(
                    JMCH, "demo", path, self.regions, publish=False
                ).run()
            for source in (sheet, edition):
                word = source.records.get(headword="甲")
                v = word.entry.pronunciation_variants.get()
                self.assertEqual(word.entry.usage_dialect, area)
                self.assertEqual(v.dialect, area)
                self.assertFalse(word.entry.visibility)
                fields = book_forms(word, v, self.regions, None)
                self.assertIsNotNone(fields)
                self.assertEqual(fields["dialect"], area)
