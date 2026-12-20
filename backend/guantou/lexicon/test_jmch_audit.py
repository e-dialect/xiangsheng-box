from unittest import TestCase

from .jmch_audit import audit_jmch
from .testing import use_test_rules


class JmchAuditTests(TestCase):
    def setUp(self):
        use_test_rules(self)

    def test_seven_city_contours_require_the_right_coda(self):
        for tone, source, target in zip(
            "1234567",
            ("533", "13", "453", "42", "21", "1", "4"),
            ("533", "13", "453", "42", "11", "21", "4"),
        ):
            spelling, body = ("bah", "paʔ") if tone in "67" else ("ba", "pa")
            result = audit_jmch("甲", spelling + tone, body + source)
            self.assertEqual(result["city_ipa"], body + target)
            self.assertEqual(result["status"], "aligned")

    def test_connected_observation_preserves_derived_tone_and_assimilation(self):
        for py, source, target in [
            ("buai2diao2", "puai21tiau13", "pue11 tieu13"),
            ("cai4gua1", "tshai55ua533", "tsʰai55 ua533"),
            ("ding1da2", "tin21na13", "tiŋ11 na13"),
            ("bah7da2", "pat1ta13", "paʔ21 ta13"),
        ]:
            report = audit_jmch("甲乙", py, source)
            self.assertEqual(report["city_ipa"], target, report)

    def test_different_authors_and_unresolved_readings_fail_closed(self):
        for spelling, ipa in [
            ("ba1", "ka533"),
            ("ba1", "pa13"),
            ("ba6", "pa1"),
            ("bah6", "paʔ21"),
            ("ba5", "pa11"),
            ("ba5", "pa55"),
            ("ba21", "pa21"),
            ("ba1", None),
            ("", "pa533"),
        ]:
            result = audit_jmch("甲", spelling, ipa)
            self.assertTrue(result["reasons"])
            self.assertFalse(result["synthesizable"])
            self.assertEqual(result["city_ipa"], "")
        report = audit_jmch("甲乙", "ba5ba5", "pa21pa21")
        self.assertEqual(report["positions"], [1])
        self.assertIn("疑似", report["reasons"][0])
