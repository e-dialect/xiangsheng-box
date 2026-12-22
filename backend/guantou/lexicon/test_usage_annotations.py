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
from .importing import EditionImporter
from .management.commands.convert_puxian_readings import book_forms
from .management.commands.import_hinghwa_lexicon import dialects
from .sources import DICTIONARY, JMCH, LEGACY, LITERARY, xianyou_annotation
from .testing import add_test_localities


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
                self.assertEqual(fields.get("dialect", v.dialect), area)
