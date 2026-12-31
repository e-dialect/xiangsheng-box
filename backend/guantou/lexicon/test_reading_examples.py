import csv
import hashlib
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from guantou.models import Dialect, EntrySense, PronunciationVariant

from .credits import ANONYMOUS
from .importing import EditionImporter
from .literary_revision import IDENTITY, DETAILS, attach_revision, revised_writings
from .management.commands.import_hinghwa_lexicon import dialects
from .models import BookDisplay, ReadingExample, SourceRecord
from .reading_examples import (
    example_rows,
    examples_for_record,
    public_examples,
    rebuild_examples,
)
from .sources import LITERARY
from .testing import use_test_literary


class SplitTests(SimpleTestCase):
    def test_examples_only(self):
        def parse(character, text):
            record = SourceRecord(
                kind="reading", headword=character, raw={"释义": text}
            )
            return [
                (row.writing, row.fragment, row.position)
                for row in examples_for_record(record)
            ]

        self.assertEqual(
            parse("乙", "甲～，～丁。"), [("甲乙", "甲～", 0), ("乙丁", "～丁", 1)]
        )
        self.assertEqual(parse("翘", "抬起头：～首。"), [("翘首", "～首", 0)])
        self.assertEqual(parse("哈", "笑～～。"), [("笑哈哈", "笑～～", 0)])
        self.assertEqual(parse("乙", "甲～，一种工具。"), [("甲乙", "甲～", 0)])
        self.assertEqual(
            parse("乙", "甲～、～丙，旧式工具。"),
            [("甲乙", "甲～", 0), ("乙丙", "～丙", 1)],
        )
        self.assertEqual(
            parse("乙", "演示，举例：甲～，～丁。"),
            [("甲乙", "甲～", 0), ("乙丁", "～丁", 1)],
        )
        for note in [
            "演示：甲～，解释。",
            "甲～，是人名。",
            "～村，位于城南。",
            "甲～，又作甲丙。",
            "甲～，又作乙～，一种器物。",
            "甲～，解释，～丁。",
            "水名：甲～，～丁。",
            "演示：甲～，“～丁”。",
            "演示：甲～，～丁（说明）。",
            "金属元素。",
            "～水，地名，在例省。",
            "地名：～阳。",
            "～西省。",
            "叹词，如：～，原来如此！",
            "“～通”一声跳下水。",
            "～",
            "问～为何来？",
        ]:
            self.assertEqual(parse("阿", note), [])


class EmptyCollectionTests(TestCase):
    def test_missing_materials_explain_why_import_cannot_proceed(self):
        # Simulate an operator without a complete directory even on upgraded databases.
        Dialect.objects.filter(code="城里", parent__code="莆田").update(code="未配置点")
        with self.assertRaisesRegex(CommandError, "load_hinghwa_accents"):
            dialects()


class ReadingExampleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        use_test_literary(cls)

    def test_reindex_cannot_clear_a_spelling_when_external_rules_are_absent(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "edition.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "jiǎ,甲,甲,1,文,zin1,,,～乙。,1,双源一致,\n",
                encoding="utf8",
            )
            edition, _ = EditionImporter(
                LITERARY, "synthetic", path, dialects(), publish=True
            ).run()
        variant = edition.records.get().entry.pronunciation_variants.get()
        self.assertTrue(variant.plan_romanization)
        old = (variant.plan_romanization, variant.plan_search, variant.plan_version)
        output = StringIO()
        with patch.dict("guantou.reading_scheme.LITERARY_OPEN", {}, clear=True):
            call_command(
                "convert_puxian_readings",
                edition=edition.edition,
                apply=True,
                stdout=output,
            )
        self.assertEqual(
            json.loads(output.getvalue())["counts"]["unresolved_preserved"], 1
        )
        variant.refresh_from_db()
        self.assertEqual(
            (variant.plan_romanization, variant.plan_search, variant.plan_version), old
        )

    def test_revision_is_bound_to_printed_order_and_never_publishes_editorial_reconstructions(
        self,
    ):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "edition.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "chē,车,车,1,文,zin1,,,～甲。,7,双源一致,\n",
                encoding="utf8",
            )
            edition, _ = EditionImporter(
                LITERARY, "checked", path, dialects(), publish=True
            ).run()
        record = edition.records.get()
        base = record.raw.copy()
        row = {k: base[v] for k, v in IDENTITY.items()}
        row.update({k: "" for k in DETAILS})
        row.update(
            {
                "修订繁体正字": "車",
                "二次修订问题标签": "乙2-示例；丙1-示例",
                "莆仙理论推导文读": "private-reading",
                "二次修订建议": "private-note",
            }
        )

        def attach(**changes):
            text = StringIO()
            writer = csv.DictWriter(text, fieldnames=row.keys())
            writer.writeheader()
            writer.writerow({**row, **changes})
            data = text.getvalue().encode()
            return attach_revision(
                data,
                edition.edition,
                edition.checksum,
                hashlib.sha256(data).hexdigest(),
            )

        with self.assertRaises(CommandError):
            attach(原书方言拼音="tampered")
        self.assertEqual(attach()["overlap"], 1)
        self.assertEqual(attach()["created"], 0)
        record.refresh_from_db()
        self.assertEqual(record.raw, base)
        data = self.client.get(
            "/lexicon/forms/",
            {"writing": "车", "view": "readings"},
            HTTP_X_BOX_STATION="pxm",
        ).json()
        self.assertNotIn("private-", str(data))
        self.assertTrue(data["results"][0]["revision"]["questionable"])
        self.assertEqual(data["results"][0]["revision"]["initial_form"], "车")
        self.assertEqual(data["results"][0]["revision"]["corrected_form"], "車")
        self.assertEqual(revised_writings(None, "車")[0]["writing"], "车")
        edition.public = False
        edition.save(update_fields=["public"])
        self.assertEqual(revised_writings(None, "車"), [])

    def test_scoped_rebuild_and_public_character_reading(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "book.csv"
            path.write_text(
                "汉语拼音,简体字,繁体字,义项,文白读,方言拼音,反切,直音,释义,PDF页码,校对状态,校对备注\n"
                "jiǎ,甲,甲,1,文,ngian2,,,～乙。,7,双源一致,\n"
                "yǐ,乙,乙,1,文,giu4,,,甲～，～丁。,8,待复核,\n"
                "bǐng,丙,丙,1,文,po2,,,～例，地名，在示例区。,8,双源一致,\n",
                encoding="utf8",
            )
            edition, _ = EditionImporter(
                LITERARY, "examples", path, dialects(), publish=True
            ).run()
        call_command("rebuild_reading_examples", stdout=StringIO())
        self.assertFalse(ReadingExample.objects.exists())
        call_command("rebuild_reading_examples", "--apply", stdout=StringIO())
        ids = list(ReadingExample.objects.order_by("id").values_list("pk", flat=True))
        self.assertEqual(len(ids), 3)
        self.assertEqual(rebuild_examples(edition_id=edition.pk)["created"], 0)
        self.assertEqual(
            ids,
            list(ReadingExample.objects.order_by("id").values_list("pk", flat=True)),
        )
        scope = {edition.scope_id}
        record = edition.records.get(headword="甲")
        variant = PronunciationVariant.objects.get(entry_id=record.entry_id)
        forms = self.client.get(
            "/lexicon/forms/", {"writing": "甲乙"}, HTTP_X_BOX_STATION="pxm"
        ).json()
        self.assertFalse(forms["results"])
        self.assertEqual(len(forms["example_uses"]), 2)
        self.assertEqual(
            [token["text"] for token in forms["heading"]["tokens"]], ["甲", "乙"]
        )
        char = self.client.get(
            "/lexicon/forms/",
            {"writing": "甲", "view": "character"},
            HTTP_X_BOX_STATION="pxm",
        ).json()
        self.assertEqual(
            char["senses"][0]["examples"][0]["tokens"][0]["target"],
            {"kind": "example", "writing": "甲乙"},
        )
        note = self.client.get(
            "/lexicon/forms/",
            {"writing": "丙", "view": "character"},
            HTTP_X_BOX_STATION="pxm",
        ).json()["senses"][0]
        self.assertEqual(note["gloss"]["text"], "丙例，地名，在示例区。")
        self.assertFalse(note["has_word_examples"])
        self.assertFalse(note["examples"])
        self.assertEqual(
            edition.records.get(headword="丙").raw["释义"], "～例，地名，在示例区。"
        )
        first, second = example_rows(scope, "甲乙")
        self.assertEqual(first["source"], "莆仙方言文读字汇 · 第7页")
        self.assertEqual(first["character"], "甲")
        self.assertEqual(first["reading_id"], variant.pk)
        self.assertEqual(first["pinyin"], "ngieng2")
        self.assertEqual(second["status"], "disputed")
        self.assertEqual(second["pinyin"], "")
        self.assertFalse(public_examples(set()).exists())
        BookDisplay.objects.update_or_create(
            scope=edition.scope, source=LITERARY, defaults={"anonymous": True}
        )
        self.assertEqual(example_rows(None, "甲乙")[0]["source"], ANONYMOUS)
        EntrySense.objects.filter(entry_id=record.entry_id).update(gloss="已另校")
        self.assertEqual(public_examples(scope).filter(writing="甲乙").count(), 1)
        edition.public = False
        edition.save(update_fields=["public"])
        self.assertFalse(public_examples(scope).exists())
