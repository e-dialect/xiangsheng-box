import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management.base import CommandError
from django.test import SimpleTestCase

from .jmch_review import (
    RepairGuide,
    Source,
    clean_cell,
    distinct_sources,
    export_reviews,
    review,
)
from .management.commands.review_jmch import check_answers
from .testing import use_test_rules


class ReviewCases(SimpleTestCase):
    def setUp(self):
        use_test_rules(self)

    def row(self, py="ba1da13", ipa="pa21ta13", version="原表"):
        return Source(1, 2, "甲乙", py, ipa, version, "J123")

    def test_dont_infer_a_citation_from_a_contour_alone(self):
        source = self.row()
        guide = RepairGuide()
        self.assertEqual(review(source, guide)[5], "待核")
        guide.city["乙"].add("da2")
        guide.totals["乙"]["da2"] = 4
        result = review(source, guide)
        self.assertEqual(result[5], "已整理")
        self.assertEqual(result[7], "ba1 da2")
        self.assertTrue(result[9])
        self.assertEqual(source.py, "ba1da13")
        other = review(self.row(ipa="pa21ma533"), guide)
        self.assertEqual(other[9], "")

    def test_sources_stay_distinct_when_a_revision_changes_the_ipa(self):
        same = self.row("ba1 da13", version="旧站校订")
        edited = self.row("ba1 da13", "pa21ta21", "旧站校订")
        self.assertEqual(
            list(distinct_sources([self.row(), same, edited])), [self.row(), edited]
        )

    def test_answer_csv_cannot_reassign_or_rewrite_its_sources(self):
        row = review(self.row(), RepairGuide())
        self.assertEqual(clean_cell("@example"), "'@example")
        with TemporaryDirectory() as path:
            target = Path(path) / "sample.csv"
            buffer = StringIO()
            export_reviews(buffer, [row])

            data = list(csv.reader(buffer.getvalue().splitlines()))
            data[1][-4] = "保留原注"
            with target.open("w", encoding="utf-8-sig", newline="") as output:
                csv.writer(output).writerows(data)
            self.assertEqual(check_answers(target, [row])["decisions"]["保留原注"], 1)
            target.write_text(
                buffer.getvalue().replace("ba1da13", "ba1da1"), encoding="utf-8"
            )
            with self.assertRaises(CommandError):
                check_answers(target, [row])
