from types import SimpleNamespace
from unittest import TestCase

from .example_parsing import documented_examples
from .parsing import definition_sections, parse_source_definition
from .sources import DICTIONARY, JMCH, LEGACY, UNKNOWN


class PairedBookNumberingTests(TestCase):
    def test_second_heading_after_example_with_translation_or_separator(self):
        for ending in ("（引申）", "|", "｜"):
            text = f"①首解：～甲{ending}②次解：～乙。"
            with self.subTest(ending=ending):
                for source in (DICTIONARY, JMCH, LEGACY):
                    parts = parse_source_definition(source, text)
                    self.assertEqual(
                        [(x.number, x.gloss) for x in parts.senses],
                        [(1, "首解"), (2, "次解")],
                    )
                self.assertEqual(len(parse_source_definition(UNKNOWN, text).senses), 1)

    def test_later_headers_keep_earlier_numbers_and_ignore_markers_in_quotes(self):
        text = "①始。②次：～乙（译文）③又一义；④末义：～丁。"
        for source in (JMCH, LEGACY):
            rows = parse_source_definition(source, text).senses
            self.assertEqual(
                [s.gloss for s in rows], ["始。", "次", "又一义；", "末义"]
            )
            self.assertEqual(rows[1].examples, ["～乙（译文）"])
        self.assertEqual(len(definition_sections(text)[0]), 2)
        for raw in ("①首解：～甲②次解：～乙。", "①首解：～②次解：～乙。"):
            self.assertEqual(len(parse_source_definition(JMCH, raw).senses), 2)
            self.assertEqual(len(parse_source_definition(DICTIONARY, raw).senses), 1)
        for raw in ("①首解：～参见②次解：～乙。", "①首解：～甲②次解：～乙（义②）"):
            self.assertEqual(len(parse_source_definition(JMCH, raw).senses), 1)

    def test_preposed_first_gloss_keeps_its_example(self):
        parsed = parse_source_definition(JMCH, "首解：①～甲。②次解：～乙。")
        self.assertEqual(
            [(x.gloss, x.examples) for x in parsed.senses],
            [("首解", ["～甲"]), ("次解", ["～乙"])],
        )

    def test_implicit_first_number_needs_two_distinct_example_fields(self):
        for source in (DICTIONARY, JMCH, LEGACY):
            text = "器具：甲～|乙～。②数量：三～米。"
            rows = parse_source_definition(source, text).senses
            self.assertEqual(
                [(s.number, s.gloss, s.examples) for s in rows],
                [(1, "器具", ["甲～", "乙～"]), (2, "数量", ["三～米"])],
            )
            for raw in (
                "参见②：甲～。",
                "此为例句。②补记：乙～。",
                "甲义：～甲。②参看【乙】：～乙。",
                "甲义：～甲。②计数。",
                "甲义：～甲。③乙义：～乙。",
            ):
                self.assertEqual(len(parse_source_definition(source, raw).senses), 1)

    def test_printed_part_of_speech_keeps_the_first_address(self):
        for prefix in ("副词，", "量词。", "量词。用于"):
            text = prefix + "①首义：～甲。②次义：～乙。③末义：～丙。"
            parsed = parse_source_definition(JMCH, text)
            self.assertEqual(
                [s.gloss for s in parsed.senses], [prefix + "①首义", "次义", "末义"]
            )
            self.assertEqual(
                [s.examples for s in parsed.senses], [["～甲"], ["～乙"], ["～丙"]]
            )
            self.assertEqual(len(definition_sections(text)[0]), 1)
        self.assertEqual(
            len(definition_sections("副词，①一义。②二义：甲～。", source=JMCH)[0]), 1
        )
        self.assertEqual(
            len(
                definition_sections("引文。①一义：～甲。②二义：甲～。", source=JMCH)[0]
            ),
            1,
        )

    def test_examples_follow_the_same_original_numbers(self):
        book = SimpleNamespace(
            edition=SimpleNamespace(source=JMCH),
            evidence=SimpleNamespace(original_gloss="①首解：～甲|②次解：～乙。"),
        )
        self.assertEqual(documented_examples(book), {1: ["～甲"], 2: ["～乙。"]})

    def test_quotations_references_and_editorial_marks_do_not_open_sections(self):
        for text in (
            "①说明：～甲（如图）②参见【甲】：～乙。",
            "①说明：～甲（参看【甲】②小记：～乙）。",
            "①引文：“～甲（转引）②小记：～乙。”",
            "①枚举：～甲（附记）②。",
            "①参看【甲】：～甲（转引）②次解：～乙。",
            "①首解：～甲（注）③另解：～乙。",
            "①首解：～甲（注）②另解。",
            "①首解：～甲（注）②另解：正文。",
            "长约①0米、宽约②米。",
        ):
            with self.subTest(text=text):
                self.assertEqual(len(definition_sections(text, source=JMCH)[0]), 1)
