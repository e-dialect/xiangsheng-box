import io
import json
import unittest
from unittest.mock import patch


from tools.materials.derive_hinghwa_phonology import Sample
from tools.materials.derive_puxian_rules import derive, parts, spelling

SITES = tuple(
    Sample(site, site, "origin" if site == "A" else "target", "") for site in "ABC"
)


def matrix(rows):
    out = io.StringIO(
        "row_idx\thead\tA_status\tA_reading\tB_status\tB_reading\tC_status\tC_reading\n"
    )
    out.seek(0, 2)
    for i, (left, right, status) in enumerate(rows):
        out.write(
            f"{i}\tPRIVATE\tobserved\tk-ia-2\tobserved\t{left}\t{status}\t{right}\n"
        )
    out.seek(0)
    return out


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                "guantou.reading_scheme.FINALS", {"ia": "ia", "ie": "ie"}, clear=True
            )
        )
        self.enterContext(
            patch.dict("guantou.reading_scheme.INITIALS", {"k": "g"}, clear=True)
        )

    def test_one_station_cannot_define_a_correspondence(self):
        with self.assertRaises(ValueError):
            derive(matrix([]), SITES[:1])

    def test_all_villages_must_agree_and_imputed_cells_do_not_count(self):
        common = [("k-ie-2", "k-ie-2", "observed")] * 5
        case = [("k-ie-2", "k-ia-2", "imputed")]
        rules = derive(matrix(common + case), SITES)
        self.assertNotIn("PRIVATE", json.dumps(rules))
        self.assertEqual(rules["targets"]["target"]["final"], [[], {"ia": "ie"}])
        for rows in (common[:4] + case, common + [("k-ie-2", "k-ia-2", "observed")]):
            data = derive(matrix(rows), SITES)["targets"]["target"]
            self.assertEqual(data["final"], [[], {}])
            self.assertEqual(data["joint"], [[], {}])

    def test_survey_categories_are_not_citation_digits_or_contours(self):
        self.assertEqual("".join(spelling("tone", t) for t in "1235678"), "1234567")
        for t in ("4", "13", "533"):
            with self.assertRaises(ValueError):
                parts(f"k-ia-{t}")
