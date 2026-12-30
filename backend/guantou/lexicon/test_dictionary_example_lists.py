from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from .example_parsing import (
    book_fragments,
    covered_projections,
    documented_examples,
    inline_example_field,
    split_translation,
)
from .reader import reader_gloss
from .sources import DICTIONARY, JMCH, LEGACY


class LabelledListTests(SimpleTestCase):
    def test_old_import_list_requires_all_its_own_printed_members(self):
        combined = "蜀～甲丨蜀～乙"
        shown = {"蜀～甲", "蜀～乙。"}
        self.assertEqual(covered_projections([combined], DICTIONARY, shown), {combined})
        for source in (JMCH, LEGACY, None):
            self.assertFalse(covered_projections([combined], source, shown))
        self.assertFalse(
            covered_projections([combined], DICTIONARY, {"蜀～甲", "另句"})
        )
        self.assertFalse(covered_projections([combined + "补"], DICTIONARY, shown))
        self.assertEqual(
            covered_projections(["甲～；乙～"], LEGACY, {"甲～", "乙～。"}),
            {"甲～；乙～"},
        )

    def test_unsplit_archive_keeps_list_until_every_example_is_visible(self):
        text = "示例：甲～；乙～。"
        parts = [
            ({"source": {"id": 1}, "original_text": part}, None, None)
            for part in ("甲～", "乙～。")
        ]
        opts = {"unsplit": True, "edition_source": LEGACY}
        self.assertEqual(reader_gloss(text, parts[:1], **opts), text)
        self.assertEqual(reader_gloss(text, parts, **opts), "示例")
        self.assertEqual(reader_gloss(text, parts, unsplit=True), text)
        parts[1][0]["source"]["id"] = 2
        self.assertEqual(reader_gloss(text, parts, **opts), text)
        parts[1][0]["source"]["id"] = 1
        parts[1][0]["source_sense_number"] = 2
        self.assertEqual(reader_gloss(text, parts, **opts), text)

    def parse(self, text, source=DICTIONARY):
        record = SimpleNamespace(
            evidence=SimpleNamespace(original_gloss="量词：" + text),
            edition=SimpleNamespace(source=source),
        )
        return documented_examples(record)[1]

    def test_repeated_measures_and_separate_translations(self):
        self.assertEqual(
            self.parse("蜀～甲丨蜀～乙|蜀～丙。"), ["蜀～甲", "蜀～乙", "蜀～丙。"]
        )
        self.assertEqual(
            self.parse("～甲（释甲）、～乙（释乙）。"),
            ["～甲（释甲）", "～乙（释乙）。"],
        )

    def test_other_editions_and_prose(self):
        self.assertEqual(self.parse("蜀～甲丨蜀～乙", JMCH), ["蜀～甲丨蜀～乙"])
        for raw in ("书写丨字。", "～甲、～乙（合释）。", "蜀～甲丨注。"):
            self.assertEqual(self.parse(raw), [raw])

    def test_parallel_marked_items_require_individual_slots(self):
        example = "～甲（译甲）∣～乙∣丙～。"
        self.assertEqual(self.parse(example), ["～甲（译甲）", "～乙", "丙～。"])
        self.assertEqual(self.parse(example, JMCH), [example])
        for raw in (
            "甲∣乙～。",
            "甲～（译∣注）",
            "～甲∣乙∣～丙。",
            "甲～；附记。",
            "～甲，～乙。",
        ):
            self.assertEqual(self.parse(raw), [raw])
        self.assertEqual(self.parse("甲～；乙～。"), ["甲～", "乙～。"])
        self.assertEqual(self.parse("甲～。乙～。", JMCH), ["甲～。", "乙～。"])

    def test_separate_translations_are_required_for_adjacent_examples(self):
        value = "～甲（释甲）丙，乙～（释丙，释乙）。"
        for source in (JMCH, LEGACY):
            self.assertEqual(
                self.parse(value, source), ["～甲（释甲）", "丙，乙～（释丙，释乙）。"]
            )
            for text in (
                "～甲（释甲）乙～。",
                "～甲（释甲）乙（乙字）。",
                "～甲（释甲）乙～（～乙）。",
            ):
                self.assertEqual(self.parse(text, source), [text])
        self.assertEqual(self.parse(value), [value])

    def test_printed_note_belongs_to_its_own_example(self):
        self.assertEqual(
            self.parse("～甲。引申为相近者：乙～。"),
            ["～甲。", "引申为相近者：乙～。"],
        )
        note = "引申为相近者：乙～。"
        self.assertEqual(
            split_translation(note, printed=True), ("乙～。", None, "引申为相近者")
        )
        self.assertEqual(split_translation(note), (note, None, None))
        self.assertEqual(
            self.parse("～甲。引申为相近者：未列用例。"),
            ["～甲。引申为相近者：未列用例。"],
        )

    def test_annotation_boundary_is_not_a_translation(self):
        first = "甲～（（释甲）"
        second = "乙～（喻小事）"
        self.assertEqual(list(book_fragments(first + "|△" + second)), [first, second])
        self.assertEqual(split_translation(first, printed=True), ("甲～", None, "释甲"))
        self.assertEqual(
            split_translation("乙～（歇后语，注", printed=True),
            ("乙～", None, "歇后语，注"),
        )
        for text in ("甲～（内|△容～）", "甲～（内|△未完", "甲～（内|△乙～（未完"):
            self.assertEqual(list(book_fragments(text)), [text])

    def test_inline_examples_are_elided_only_with_complete_book_evidence(self):
        raw = "表示数量，如三～|四～。"

        def witness(text):
            return ({"source": {"id": 1}, "original_text": text}, None, None)

        parts = [witness("三～"), witness("四～。")]
        for source in (JMCH, LEGACY):
            self.assertEqual(
                reader_gloss(raw, parts, edition_source=source), "表示数量"
            )
            self.assertEqual(reader_gloss(raw, parts[:1], edition_source=source), raw)
            self.assertEqual(reader_gloss(raw, [], edition_source=source), raw)
        self.assertEqual(reader_gloss(raw, parts), raw)
        self.assertEqual(reader_gloss(raw, parts, edition_source=DICTIONARY), raw)
        self.assertEqual(
            inline_example_field("义同“甲”：乙～。", DICTIONARY), ("义同“甲”", "乙～。")
        )
        for raw in (
            "厚约，三至四公分。",
            "约，厚3～4公分。",
            "人名，称～。",
            "另见【甲】，注～。",
            "释义，无词头。",
        ):
            self.assertIsNone(inline_example_field(raw, DICTIONARY))


class PrintedListReaderTests(TestCase):
    def test_old_projection_does_not_repeat_the_list_before_or_after_indexing(self):
        from guantou.models import (
            Dialect,
            Entry,
            EntrySense,
            EntryWriting,
            EvidenceRecord,
            WritingForm,
        )
        from .anchors import prepare_anchors
        from .example_index import rebuild_source_examples
        from .models import DictionaryEdition, SourceRecord

        scope = Dialect.objects.get(code="莆仙")
        book = DictionaryEdition.objects.create(
            source=DICTIONARY,
            title="合成示例",
            edition="demo",
            scope=scope,
            public=True,
        )
        entry = Entry.objects.create(
            usage_dialect=scope, visibility=True, summary="量词", status="reviewed"
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text="合乙"),
            relation_type="primary",
            status="reviewed",
        )
        stored = [
            "蜀～甲丨蜀～乙",
            "蜀～甲丨蜀～丙",
            "蜀～甲｜蜀～丙",
            "蜀～甲｜蜀～乙",
            {"text": "手工补充", "translation": "另注"},
        ]
        sense = EntrySense.objects.create(
            entry=entry,
            gloss="量词",
            sense_number=1,
            status="reviewed",
            examples=stored,
        )
        raw = "量词：蜀～甲丨蜀～乙。"
        record = SourceRecord.objects.create(
            edition=book,
            entry=entry,
            source_key="test",
            headword="合乙",
            kind="entry",
            owns_entry=True,
            raw={"释义": raw},
            evidence=EvidenceRecord.objects.create(
                source_type="book",
                original_writing="合乙",
                original_gloss=raw,
                original_text=raw,
            ),
        )
        # Each source covers only half of the old combined example 甲丨丙.
        # The full list 甲丨乙, in contrast, is attested by the first source.
        second = "量词：蜀～丙丨蜀～丁。"
        SourceRecord.objects.create(
            edition=book,
            entry=entry,
            source_key="other",
            headword="合乙",
            kind="entry",
            owns_entry=False,
            raw={"释义": second},
            evidence=EvidenceRecord.objects.create(
                source_type="book",
                original_writing="合乙",
                original_gloss=second,
                original_text=second,
            ),
        )
        for indexed in (False, True):
            if indexed:
                prepare_anchors([book])
                rebuild_source_examples([book.pk], apply=True)
            response = self.client.get(
                "/lexicon/forms/", {"writing": "合乙"}, HTTP_X_BOX_STATION="pxm"
            )
            self.assertEqual(response.status_code, 200)
            examples = response.json()["senses"][0]["examples"]
            self.assertEqual(
                [x["text"] for x in examples],
                [
                    "蜀合乙甲",
                    "蜀合乙乙。",
                    "蜀合乙丙",
                    "蜀合乙丁。",
                    "蜀合乙甲丨蜀合乙丙",
                    "蜀合乙甲｜蜀合乙丙",
                    "手工补充",
                ],
            )
            self.assertEqual(
                [x["source"]["id"] for x in examples[:2]], [record.pk, record.pk]
            )
            self.assertEqual(examples[-1]["translation"], "另注")
            sense.refresh_from_db()
            self.assertEqual(sense.examples, stored)
