"""Bounded Puxian search lattice. None of these transductions is evidence."""

import re
import unicodedata
from functools import lru_cache
from itertools import product

from ..reading_scheme import FINALS, MEDIAL, RIME_SETS
from .base import BaseDialectSearchProfile, PhoneticCandidate, SyllabicReading
from .han_phonetic_bridge import han_candidates

# A public installation need not have provisioned reading-scheme.json.
_RIMES = (
    "a ai ao au ang ah ae aeh aeng e ei eih eh eng i ia iah iai iang iao ie ieh ieng "
    "ieo ieu ih ing io ioh iong iu iuh iung ng o oh oi ong or orh orng ou oe oeh oeng "
    "u ua uah uai uang ue ueh uei ui uih ung uh uo uoh uoi uong y ya yah yang ye yeh "
    "yng yh yo yoh yong yor yorh yorng"
).split()
_RIMES.extend(FINALS.values())
_PLAN = frozenset(_RIMES)
_MEDIAL = {
    **MEDIAL,
    "yi": "i",
    "wu": "u",
    "yu": "y",
    "yan": "ieng",
    "wan": "uang",
    "wei": "ue",
    "wo": "o",
    "ya": "ia",
    "yao": "iao",
    "you": "iu",
    "ye": "ie",
    "yue": "oe",
    "ying": "ing",
    "yang": "iang",
    "yin": "ing",
    "yong": "iong",
    "wai": "uai",
    "wang": "uang",
    "wen": "ung",
    "wa": "ua",
}
_PINYIN = "an en in on un ang ai ao ei ou er ie ia iao ian iang iou iong ing iu uai uan uei ui uo ua uang ue van ve vn v".split()
_ONSETS = ("", "ng", *"bpmdtnlzcsgkhw")
_MANDARIN = {
    "zh": "z",
    "ch": "c",
    "sh": "s",
    "j": "z",
    "q": "c",
    "x": "s",
    "f": "h",
    "r": "l",
}
_ONSET = re.compile(r"ng|zh|ch|sh|[bpmdtnlzcsgkhwjqxfr]")
_CODA = re.compile(r"(ng|n|h|ⁿ)$")
_RIME_GROUPS = (
    *RIME_SETS,
    ("ue", "uai", "uei", "uoi"),
    ("ieo", "iao", "ieu"),
    ("ao", "au"),
    ("yo", "yor"),
    ("yong", "yorng"),
    ("yoh", "yorh"),
    ("i", "y"),
    ("e", "oe", "ae"),
    ("ing", "yng"),
    ("eng", "oeng", "ieng"),
    ("ih", "yh"),
    ("eh", "oeh"),
    ("o", "or", "ou"),
    ("ong", "orng", "oeng"),
)
_SIMILAR = {"l": "n", "n": "l", "s": "zch", "z": "s", "c": "s", "h": "s"}
_ASPIRATION = dict(zip("bpdtgkzc", "pbtdkgcz"))
_MARKS = {"\u0301": "2", "\u0302": "3", "\u030d": "4", "\u0304": "5"}
_CONTOURS = {
    "533": "1",
    "13": "2",
    "24": "2",
    "453": "3",
    "42": "4",
    "53": "4",
    "21": "5",
    "11": "5",
}
_CHECKED = {"2": "6", "21": "6", "4": "7", "24": "7", "23": "7"}
_BUC = {
    "a\u0324u": "ieo",
    "a\u0324h": "eih",
    "a\u0324": "e",
    "e\u0324": "oe",
    "io\u0324": "yo",
    "o\u0324": "or",
    "u\u0324": "y",
}
_IPA = {
    "tsʰ": "c",
    "tsh": "c",
    "ts": "z",
    "pʰ": "p",
    "tʰ": "t",
    "kʰ": "k",
    "ph": "p",
    "th": "t",
    "kh": "k",
    "ɬ": "s",
    "ł": "s",
    "θ": "s",
    "β": "w",
    "ŋ": "ng",
    "ʔ": "h",
    "?": "h",
    "ɡ": "g",
    "ɑ": "a",
    "ɒ": "or",
    "ɛ": "ae",
    "ø": "oe",
    "œ": "oe",
    "ɔu": "ou",
    "ɔ": "o",
    "ʦ": "z",
    "\u0303": "ⁿ",
    "u\u0308": "v",
}
_IPA_RE = re.compile("|".join(re.escape(x) for x in _IPA))
_BUC_RE = re.compile("|".join(_BUC))
_DIGITS = str.maketrans("¹²³⁴⁵⁶⁷", "1234567")
_TIER2_CAP = 48


@lru_cache(maxsize=512)
def _syllable(stem):
    if stem == "ng":
        return SyllabicReading("", "", "ng")
    m = _ONSET.match(stem)
    onset = m[0] if m else ""
    rest = stem[len(onset) :]
    m = _CODA.search(rest)
    coda = m[0] if m else ""
    return SyllabicReading(onset, rest.removesuffix(coda), coda)


def _key(stem):
    return stem.replace("ⁿ", "n")


class SyllableLatticeSplitter:
    """A weighted prefix trie with at most three suffix paths per position."""

    def __init__(self):
        self.trie = {}
        for onset, rime in product(
            (*_ONSETS, *_MANDARIN), _PLAN.union(_PINYIN, ("eo", "eong", "eoh"))
        ):
            if rime == "ng" and onset:
                continue
            weight = 1 if onset in _ONSETS and rime in _PLAN else 0.85
            self._add(onset + rime, weight)
            if not rime.endswith(("h", "ng", "n")):
                self._add(onset + rime + "ⁿ", weight)
        for stem in _MEDIAL:
            self._add(stem, 0.85)

    def _add(self, stem, weight):
        node = self.trie
        for letter in stem:
            node = node.setdefault(letter, {})
        node[""] = max(node.get("", 0), weight)

    @lru_cache(maxsize=128)
    def split(self, token):
        if not token or len(token) > 64:
            return ()
        paths = {len(token): [(1, ())]}
        for start in reversed(range(len(token))):
            node = self.trie
            options = []
            for i in range(start, len(token)):
                node = node.get(token[i])
                if not node:
                    break
                if "" not in node:
                    continue
                for weight, suffix in paths.get(i + 1, ()):
                    if len(suffix) < 8:
                        options.append(
                            (node[""] * weight, (token[start : i + 1], *suffix))
                        )
            if options:
                options.sort(key=lambda row: (len(row[1]), -row[0], -len(row[1][0])))
                paths[start] = options[:3]
        return tuple(path for _, path in paths.get(0, ()))


@lru_cache(maxsize=1)
def _splitter():
    return SyllableLatticeSplitter()


def _tone(raw, checked, buc):
    if not raw:
        return ("6" if checked else "1") if buc else ""
    if checked:
        return _CHECKED.get(raw, raw if raw in ("6", "7") else "")
    return _CONTOURS.get(raw, raw if raw in tuple("1234567") else "")


def _forms(stem, tone, buc):
    """Normalize the primary spelling before adding single-feature neighbors."""
    if tone in ("6", "7") and not stem.endswith("h"):
        if stem.endswith(("ng", "n", "ⁿ")):
            return []
        stem += "h"
    syl = _syllable(stem)
    onset = syl.onset
    rime = syl.nucleus + syl.coda
    key = _key(stem)
    choices = {}

    def add(value, weight, kind, reason):
        if value.endswith("h") != stem.endswith("h"):
            return
        value = _key(value)
        if value not in choices or choices[value].weight < weight:
            choices[value] = PhoneticCandidate(value, tone, weight, kind, reason)

    if onset not in _MANDARIN and (rime in _PLAN or stem.endswith("ⁿ")):
        add(
            key,
            1.0 if tone else 0.95,
            "buc" if buc else "plan" if tone else "untoned",
            "平话字转写" if buc else "方案拼音" if tone else "不分声调",
        )
    if not buc and not tone:
        r = {
            "e": "ae",
            "au": "ao",
            "o": "ou",
            "eo": "o",
            "eong": "ong",
            "eoh": "oh",
        }.get(rime, rime)
        if r != rime or onset == "c":
            add(("z" if onset == "c" else onset) + r, 0.92, "buc", "平话字转写")

    main = _MANDARIN.get(onset, onset)

    def mandarin(value):
        add(value, 0.85, "fuzzy_sound", "普通话近似拼写")

    if stem in _MEDIAL:
        mandarin(_MEDIAL[stem])
        if alt := {"yan": "iang", "wei": "ui", "wo": "ua"}.get(stem):
            mandarin(alt)
    rime = rime.replace("v", "y")
    if rime.endswith("n"):
        mandarin(main + rime + "g")
        mandarin(main + rime[:-1] + "ⁿ")
    if onset == "r":
        mandarin("d" + rime)
    if onset in _MANDARIN or not choices:
        mandarin(main + rime)
    for r in {
        "ei": ("e", "ae"),
        "ie": ("ia",),
        "uo": ("o", "ua", "or"),
        "ue": ("oe",),
        "ye": ("oe", "ue"),
        "ang": ("orng",),
    }.get(rime, ()):
        mandarin(main + r)
    for group in _RIME_GROUPS if onset not in _MANDARIN and "v" not in stem else ():
        if rime in group:
            for other in group:
                if other != rime:
                    add(main + other, 0.86, "cross_accent", "跨片区近音")
    if syl.nucleus and syl.coda != "h" and "v" not in stem:
        for end in ("", "ⁿ", "ng"):
            if end != syl.coda:
                add(main + syl.nucleus + end, 0.78, "cross_accent", "鼻化近音")
    for other in _SIMILAR.get(main, ""):
        add(other + rime, 0.84, "fuzzy_sound", "近似声母")
    if main in _ASPIRATION:
        add(_ASPIRATION[main] + rime, 0.80, "fuzzy_sound", "送气近音")
    return sorted(choices.values(), key=lambda c: -c.weight)


def _decode(raw):
    text = unicodedata.normalize("NFD", raw.lower().translate(_DIGITS))
    text = re.sub(r"(?<=[0-9])(?=[^0-9])", " ", text)
    for part in re.split(r"[\s'’·.\-\/]+", text.strip()):
        if not part:
            continue
        mark = next((_MARKS[x] for x in part if x in _MARKS), "")
        buc = bool(mark or "ⁿ" in part or "\u0324" in part or part.startswith("ch"))
        part = "".join(x for x in part if x not in _MARKS)
        stem = part.rstrip("0123456789")
        tone = part[len(stem) :] or mark
        if not stem or len(tone) > 3:
            yield ()
            return
        if buc:
            if stem.endswith(("eo", "eong", "eoh")):
                stem = re.sub(r"eo(ng|h)?$", r"o\1", stem)
            elif stem.endswith("au"):
                stem = stem[:-2] + "ao"
            elif stem.endswith("o") and mark:
                stem = stem[:-1] + "ou"
            elif stem.endswith("e"):
                stem = stem[:-1] + "ae"
            if stem.startswith("ch"):
                stem = "c" + stem[2:]
            elif stem.startswith("c"):
                stem = "z" + stem[1:]
            stem = _BUC_RE.sub(lambda m: _BUC[m[0]], stem)
        ipa = bool(re.search(r"[ʰŋɒɛøœɔʔɡɑ]|[0-9]{2}", part))
        if ipa:
            stem = re.sub(
                r"^[ptk](?![hsʰ])", lambda m: {"p": "b", "t": "d", "k": "g"}[m[0]], stem
            )
            stem = re.sub(r"ɛ(?=ŋ|ʔ)", "e", stem)
        stem = _IPA_RE.sub(lambda m: _IPA[m[0]], stem)
        paths = []
        for path in _splitter().split(stem):
            if paths and (
                len(paths[0]) == 1 or tone or len(path) > len(paths[0]) or "h" in stem
            ):
                break
            grid = []
            for i, syllable in enumerate(path):
                number = _tone(
                    tone if i == len(path) - 1 else "", syllable.endswith("h"), buc
                )
                slot = _forms(syllable, number, buc)
                if not slot:
                    break
                grid.append(slot)
            if len(grid) == len(path):
                paths.append(grid)
        yield paths


def _grids(raw):
    if not raw or len(raw) > 120:
        return []
    grids = [[]]
    for options in _decode(raw):
        if not options:
            return []
        grids = [a + b for a in grids for b in options if len(a) + len(b) <= 8][:3]
        if not grids:
            return []
    return [grid for grid in grids if grid]


def _mutation(before, current):
    if before.coda in ("h", "ʔ"):
        return ()
    if before.coda in ("ng", "ⁿ", "n") or before.nucleus == "ng":
        return {
            "m": ("b", "p"),
            "n": ("l", "d", "t", "z", "c", "s"),
            "ng": ("g", "k", "h", ""),
        }.get(current.onset, ())
    if current.onset == "l":
        return ("d", "t", "z", "c", "s")
    if current.onset in ("", "w"):
        return ("", "b", "p", "g", "k", "h")
    return ()


def _classes(*groups):
    return {member: group[0] for group in groups for member in group}


_PLACES = _classes(
    ("b", "p", "m", "w"),
    ("t", "d", "n", "l", "s", "z", "c"),
    ("g", "k", "h", "ng"),
)
_VOWELS = _classes(
    ("i", "y", "ie", "ye"),
    ("e", "oe", "ae"),
    ("o", "or", "ou", "uo"),
    ("a", "ia", "ua"),
)


_CODAS = _classes(("ng", "n", "ⁿ"), ("h", "ʔ"))


def _feature(a, b, groups):
    if a == b:
        return 1.0
    return 0.65 if groups.get(a, a) == groups.get(b, b) else 0.0


_NUMBERED = re.compile(r"[a-z]+ⁿ?[1-7](?: [a-z]+ⁿ?[1-7])*")
_MISSING_CODA = re.compile(r"(?<!h)[67]")


@lru_cache(maxsize=128)
def _segments(plan):
    # The indexing path normally receives space-separated, numbered citation forms.
    if _NUMBERED.fullmatch(plan) and not _MISSING_CODA.search(plan):
        return tuple(_syllable(part[:-1]) for part in plan.split())
    grids = _grids(plan)
    return tuple(_syllable(slot[0].key) for slot in grids[0]) if grids else ()


class PuxianSearchProfile(BaseDialectSearchProfile):
    root_code = "闽.莆仙"
    plan_prefix = "pxm-plan-"
    supports_voice_phone_lookup = True

    def dialect_trigger_aliases(self):
        return {
            "兴化": self.root_code,
            "莆仙": self.root_code,
            "莆田": self.root_code + ".莆田",
            "仙游": self.root_code + ".仙游",
        }

    def looks_like_romanization(self, token):
        return bool(_grids(token))

    def split_and_normalize_phonetic(self, raw_phonetic):
        grids = _grids(raw_phonetic)
        return grids[0] if grids else []

    def expand_reverse_sandhi(self, syllables):
        stems = [_key(s.onset + s.nucleus + s.coda) for s in syllables]
        result = []
        for i, s in enumerate(syllables[1:], 1):
            for onset in _mutation(syllables[i - 1], s):
                if onset != s.onset:
                    key = "".join(
                        [*stems[:i], _key(onset + s.nucleus + s.coda), *stems[i + 1 :]]
                    )
                    result.append(
                        PhoneticCandidate(
                            key, "", 0.86, "reverse_sandhi", "按连读实音匹配"
                        )
                    )
        return result[:_TIER2_CAP]

    def checked(self, raw):
        if re.search(r"[ʔ?67⁶⁷]", raw):
            return True
        grid = self.split_and_normalize_phonetic(raw)
        return any(slot[0].key.endswith("h") for slot in grid)

    def checked_match(self, raw, plan):
        left, right = _segments(raw), _segments(plan)
        return (
            bool(left)
            and len(left) == len(right)
            and all(a.coda != "h" or b.coda == "h" for a, b in zip(left, right))
        )

    def prefix_keys(self, raw):
        candidates = self.phonetic_keys(raw)
        keys = {} if self.checked(raw) else dict.fromkeys(super().prefix_keys(raw))
        # Preserve unfinished onsets. A full phonetic query must still be
        # syllabifiable, so this route is intentionally suggestions-only.
        incomplete = re.search(r"(ng|[bpmtdnlzcsgkhw])$", raw.lower())
        if not candidates and incomplete and incomplete.start():
            for c in self.phonetic_keys(raw[: incomplete.start()]):
                keys.setdefault(c.key + incomplete[0])
        for c in candidates:
            keys.setdefault(c.key)
        return list(keys)[:_TIER2_CAP]

    def phonetic_keys(self, raw):
        result = {}
        for i, grid in enumerate(_grids(raw)):
            primary = [slot[0] for slot in grid]
            keys = [c.key for c in primary]
            tone = (
                "".join(c.tone for c in primary) if all(c.tone for c in primary) else ""
            )

            weakest = min(primary, key=lambda c: c.weight)
            if "θ" in raw:
                weakest = PhoneticCandidate(
                    "", tone, 0.86, "cross_accent", "跨片区近音"
                )

            def remember(key, c):
                weight = min(c.weight, weakest.weight)
                if i:
                    weight = min(weight, 0.81)
                if key not in result or result[key].weight < weight:
                    result[key] = PhoneticCandidate(
                        key, tone, weight, c.match_kind, c.reason
                    )

            remember("".join(keys), weakest)
            for c in self.expand_reverse_sandhi([_syllable(k) for k in keys]):
                remember(c.key, c)
            for j, slot in enumerate(grid):
                for c in slot[1:]:
                    remember("".join([*keys[:j], c.key, *keys[j + 1 :]]), c)
        return sorted(result.values(), key=lambda c: -c.weight)[:_TIER2_CAP]

    def han_keys(self, raw, local_lookup=None):
        return han_candidates(raw, local_lookup, self.split_and_normalize_phonetic)

    def expand_mandarin_homophone_chars(self, han_text):
        return self.han_keys(han_text)

    def syllable_similarity(self, query_syl, target_syl):
        a, b = query_syl, target_syl
        if (a.coda in ("h", "ʔ") or a.tone in ("6", "7")) != (
            b.coda in ("h", "ʔ") or b.tone in ("6", "7")
        ):
            return 0.0
        return (
            0.35 * _feature(a.onset, b.onset, _PLACES)
            + 0.45 * _feature(a.nucleus, b.nucleus, _VOWELS)
            + 0.20 * _feature(a.coda, b.coda, _CODAS)
        )

    def sound_parts(self, plan):
        if " " in plan or not _NUMBERED.fullmatch(plan):
            return None
        part = _syllable(plan[:-1])
        final = part.nucleus + part.coda
        if part.onset not in _ONSETS or final.removesuffix("ⁿ") not in _PLAN:
            return None
        if (plan[-1] in "67") != (part.coda == "h"):
            return None
        return {"initial": part.onset, "final": final, "tone": plan[-1]}

    def bucket_keys(self, plan):
        # Index only the first syllable and length, not every suffix.
        if _NUMBERED.fullmatch(plan) and not _MISSING_CODA.search(plan):
            first = _syllable(plan.partition(" ")[0][:-1])
            length = plan.count(" ") + 1
        else:
            syllables = _segments(plan)
            if not syllables:
                return ()
            first = syllables[0]
            length = len(syllables)
        return (
            f"{length}:i:{_PLACES.get(first.onset, first.onset)}",
            f"{length}:v:{_VOWELS.get(first.nucleus, first.nucleus)}",
        )

    def similarity(self, raw, plan):
        left, right = _segments(raw), _segments(plan)
        if not left or len(left) != len(right):
            return 0.0
        scores = [self.syllable_similarity(a, b) for a, b in zip(left, right)]
        return sum(scores) / len(scores) if min(scores) > 0 else 0.0
