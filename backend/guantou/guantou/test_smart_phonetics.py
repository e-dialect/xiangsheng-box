"""Public guide examples and synthetic pairs, no speaker or held-out data."""

from unittest import TestCase

from .search_profiles import (
    BaseDialectSearchProfile,
    PuxianSearchProfile,
    SyllabicReading,
    get_search_profile,
)
from .search_profiles.han_phonetic_bridge import _table


class SearchPhoneticsTests(TestCase):
    profile = PuxianSearchProfile()

    def keys(self, query):
        return {c.key: c for c in self.profile.phonetic_keys(query)}

    def test_scoped_registry(self):
        for codes in ([], ["闽"], ["闽.莆仙寨"], ["闽.莆仙", "闽.闽南"], ["蒙古"]):
            with self.subTest(codes=codes):
                base = get_search_profile(codes)
                self.assertIs(type(base), BaseDialectSearchProfile)
                self.assertFalse(base.han_keys("阿巴"))
                self.assertFalse(base.supports_voice_phone_lookup)
                self.assertEqual([v.key for v in base.phonetic_keys("di")], ["di"])
                self.assertEqual(base.phonetic_keys("ɬi")[0].key, "ɬi")
        self.assertIsInstance(get_search_profile([], "闽.莆仙"), PuxianSearchProfile)
        self.assertIsInstance(
            get_search_profile(["闽.莆仙.城里", "闽.莆仙.仙游"]), PuxianSearchProfile
        )

    def test_split_boundaries_and_tone_priority(self):
        for term, parts in (
            ("lorba", ["lor", "ba"]),
            ("lorngba", ["lorng", "ba"]),
            ("ahsau", ["ah", "sau"]),
            ("mehzieng", ["meh", "zieng"]),
            ("lor2ba5", ["lor", "ba"]),
            ("ngai", ["ngai"]),
            ("diao", ["diao"]),
        ):
            with self.subTest(term=term):
                self.assertEqual(
                    [s[0].key for s in self.profile.split_and_normalize_phonetic(term)],
                    parts,
                )
        self.assertEqual(self.keys("lor2ba5")["lorba"].tone, "25")
        self.assertEqual(self.keys("lorba")["lorba"].tone, "")
        self.assertIn("lorngb", self.profile.prefix_keys("langb"))
        self.assertNotIn("labng", self.keys("lang"))
        self.assertFalse(self.keys("a " * 9))
        self.assertFalse(self.keys("a" * 121))
        self.assertLessEqual(len(self.keys("a " * 8)), 48)

    def test_buc_decoding_is_not_applied_blindly(self):
        for raw, key, tone in (
            ("a̤", "e", "1"),
            ("a̤u", "ieo", "1"),
            ("e̤", "oe", "1"),
            ("o̤", "or", "1"),
            ("io̤", "yo", "1"),
            ("ṳ", "y", "1"),
            ("ṳⁿ", "yn", "1"),
            ("châ", "ca", "3"),
            ("câ", "za", "3"),
            ("á", "a", "2"),
            ("a̍", "a", "4"),
            ("ā", "a", "5"),
            ("chah", "cah", "6"),
            ("a̍h", "ah", "7"),
            ("eóng", "ong", "2"),
            ("áu", "ao", "2"),
            ("ó", "ou", "2"),
        ):
            with self.subTest(raw=raw):
                top = self.profile.phonetic_keys(raw)[0]
                self.assertEqual(
                    (top.key, top.tone, top.match_kind), (key, tone, "buc")
                )
        self.assertGreater(self.keys("e")["e"].weight, self.keys("e")["ae"].weight)

    def test_ipa_and_keyboard(self):
        for raw, key, tone in (
            ("ɬi⁵³³", "si", "1"),
            ("ɬi13", "si", "2"),
            ("ɬi453", "si", "3"),
            ("ɬi⁴²", "si", "4"),
            ("ɬi21", "si", "5"),
            ("ɬiʔ21", "sih", "6"),
            ("ɬiʔ24", "sih", "7"),
            ("tsʰi", "ci", ""),
            ("tshai", "cai", ""),
            ("khai", "kai", ""),
            ("phai", "pai", ""),
            ("thai", "tai", ""),
            ("βa", "wa", ""),
            ("lɒŋ", "lorng", ""),
            ("łi", "si", ""),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.keys(raw)[key].tone, tone)
        self.assertEqual(self.keys("θi")["si"].match_kind, "cross_accent")

    def test_mandarin_bridge_and_accent(self):
        for raw, key in (
            ("shi", "si"),
            ("zhang", "zang"),
            ("jiao", "ziao"),
            ("qiu", "ciu"),
            ("xi", "si"),
            ("fu", "hu"),
            ("ran", "lan"),
            ("yi", "i"),
            ("yu", "y"),
            ("wu", "u"),
            ("wei", "ui"),
            ("yan", "iang"),
            ("wan", "uang"),
            ("wo", "ua"),
            ("ü", "y"),
            ("san", "sang"),
            ("langba", "lorngba"),
            ("ao", "au"),
            ("di", "dy"),
            ("eng", "ieng"),
            ("oeng", "orng"),
            ("aⁿ", "ang"),
            ("ou", "or"),
        ):
            with self.subTest(raw=raw):
                self.assertIn(key, self.keys(raw))
        self.assertEqual(self.keys("di")["dy"].match_kind, "cross_accent")
        self.assertEqual(self.keys("fu")["hu"].match_kind, "fuzzy_sound")

    def test_mutation_is_conditioned_by_the_preceding_coda(self):
        for raw, key in (
            ("a la", "ada"),
            ("a la", "ata"),
            ("a la", "aza"),
            ("a la", "aca"),
            ("a la", "asa"),
            ("a a", "aka"),
            ("a wa", "apa"),
            ("ang ma", "angba"),
            ("ang na", "angda"),
            ("ang nga", "angga"),
            ("aⁿ ma", "anba"),
            ("ng ma", "ngpa"),
            ("la a la", "laada"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.keys(raw)[key].match_kind, "reverse_sandhi")
        for raw in ("ah la", "ah6la1", "aʔla", "la", "ang la"):
            self.assertNotIn(
                "reverse_sandhi", [c.match_kind for c in self.keys(raw).values()]
            )

    def test_glottal_protection(self):
        for raw in ("di6", "dih", "diʔ", "di?", "di7"):
            self.assertTrue(self.profile.checked(raw))
            self.assertTrue(all(k.endswith("h") for k in self.keys(raw)))
            self.assertNotIn("di", self.profile.prefix_keys(raw))
            self.assertFalse(self.profile.checked_match(raw, "hi1"))
            self.assertTrue(self.profile.checked_match(raw, "dih6"))
        self.assertFalse(self.profile.checked_match("ah6 la1", "a1 lah6"))
        self.assertFalse(self.profile.checked("hai"))
        self.assertEqual(self.profile.similarity("ah la", "a1 la1"), 0)
        a = SyllabicReading("d", "i", "ʔ")
        b = SyllabicReading("d", "i", "")
        self.assertEqual(self.profile.syllable_similarity(a, b), 0)
        self.assertGreaterEqual(self.profile.similarity("di", "dy1"), 0.72)
        self.assertEqual(self.profile.similarity("di", "di1 di1"), 0)
        self.assertTrue(
            set(self.profile.bucket_keys("di")) & set(self.profile.bucket_keys("dy1"))
        )

    def test_han_bridge_is_bounded_and_local_first(self):
        self.assertEqual(len(_table()), 4500 * 9)
        for raw, key in (
            ("老资", "laosy"),
            ("郎爸", "lorngba"),
            ("阿巴", "aba"),
            ("金咱", "zingsuang"),
        ):
            with self.subTest(raw=raw):
                keys = self.profile.han_keys(raw)
                self.assertIn(key, [c.key for c in keys])
                self.assertTrue(
                    all(
                        c.match_kind == "homophone_approx" and c.reason == "近音候选"
                        for c in keys
                    )
                )
        self.assertFalse(self.profile.han_keys("一二三四五"))
        self.assertFalse(self.profile.han_keys("a"))
        self.assertLessEqual(len(self.profile.han_keys("金咱郎爸")), 48)
        self.assertEqual(
            self.profile.han_keys("甲乙", lambda c: ["ta1"] if c == "甲" else ["la2"])[
                0
            ].key,
            "tala",
        )
