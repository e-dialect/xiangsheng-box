"""Resolve Puxian citation forms from attested readings, never from a contour alone."""

from collections import defaultdict
import re

from config.public_materials import read_material
from guantou.reading_scheme import (
    RIME_SETS,
    TONE_CLASSES,
    citation_plan,
    jmch_plan,
    single_plan,
    surface_tokens,
)
from .sources import DICTIONARY, JMCH, xianyou_annotation

# Each configured row describes possible surface tones. Each row is the surface category for each possible *second*
# citation tone, given the first citation tone. H denotes the derived high
# level contour. Ambiguous cells remain sets, not priorities.
_TONES = read_material("citation-tones.json", {})
TONE_TABLE = _TONES.get("table", {})
TONE_OVERRIDES = _TONES.get("overrides", {})


def regular_tone(place, before, after, observed):
    if not before or not after or observed == "0":
        return True
    row = TONE_TABLE.get(before)
    if not row or after not in "1234567":
        return False
    result = "H" if observed == "55" else TONE_CLASSES.get(place, {}).get(observed)
    possibilities = TONE_OVERRIDES.get(place, {}).get(
        before + after, row[int(after) - 1]
    )
    return bool(result and result in possibilities)


def split_spelling(word):
    if word == "ng":
        return "", word
    found = re.fullmatch("(ng|[bpmdtnlzcsgkhw]?)([a-z]+ⁿ?)", word)
    return found.groups() if found else (None, None)


def alike(old, new):
    return old == new or any(old in group and new in group for group in RIME_SETS)


def possible_onsets(surf, previous, place):
    """Allow loss and assimilation, without choosing between ambiguous origins."""
    if not previous or previous.endswith("h"):
        return {surf}
    if previous.endswith("ng"):
        return {surf} | {
            "m": {"b", "p", "m"},
            "n": {"d", "t", "n", "l", "z", "c", "s"},
            "ng": {"g", "k", "h", "ng", ""},
        }.get(surf, set())
    if previous.endswith("ⁿ"):
        return {surf} | {
            "m": {"b", "m"},
            "n": {"d", "t", "n", "l", "z", "c", "s"},
            "": {"g", "k", "h", ""},
        }.get(surf, set())
    return {surf} | {
        "l": {"d", "t", "z", "c", "s"},
        "": {"g", "k", "h", ""} | ({"b", "p"} if place == "城里" else set()),
        "w": {"b", "p"} if place == "城关" else set(),
    }.get(surf, set())


class CitationGuide:
    def __init__(self):
        self.candidates = defaultdict(set)
        self.words = defaultdict(set)
        self.natural = defaultdict(set)
        self.attested = defaultdict(set)
        self.city_singles = defaultdict(set)
        self.final_evidence = defaultdict(set)
        self.tied = defaultdict(set)

    def observe(self, place, char, plan):
        if len(char) == 1 and re.fullmatch("[a-z]+ⁿ?[1-7]", plan):
            self.candidates[(place, char)].add(plan)

    def observe_word(self, word, ipa, plan):
        syllables = plan.split()
        if not plan or len(syllables) != len(word):
            return
        self.words[(word, ipa)].add(plan)
        parsed = surface_tokens(ipa, "城里")
        if len(parsed) == len(word):
            # Match the same syllables despite zero-initial marks and genuinely
            # assimilated stop codas: ak1 vs Ǿaʔ1, not loose text similarity.
            self.natural[(word, tuple(parsed))].add(plan)
        for n, (char, item) in enumerate(zip(word, syllables)):
            self.observe("城里", char, item)
            if len(parsed) == len(word):
                self.tied[(char, *parsed[n], n == len(word) - 1)].add(item)

    @classmethod
    def build(cls, records):
        from heritage.models import Reading

        guide = cls()
        for char, locality, plan in (
            Reading.objects.filter(locality__in=["莆田 城里", "仙游 城关"])
            .values_list("character", "locality", "pinyin")
            .iterator()
        ):
            guide.observe(locality.split()[-1], char, citation_plan(plan))
        inputs = records.filter(
            edition__public=True,
            entry__visibility=True,
            edition__source__in=[JMCH, DICTIONARY],
            owns_entry=True,
        ).values_list("edition__source", "headword", "raw")
        for src, word, raw in inputs.iterator():
            if src == JMCH:
                # All indexes populated by observe_word assume city phonology.
                # A county reading cannot supply the word or any of its tones.
                if xianyou_annotation(src, raw):
                    continue
                guide.observe_word(
                    word,
                    raw.get("ipa", "").strip(),
                    jmch_plan(raw.get("ipa", "").strip(), raw.get("py", "")),
                )
            else:
                for place, key in [("城里", "莆田IPA"), ("城关", "仙游IPA")]:
                    parts = surface_tokens(raw.get(key, "").strip(), place)
                    if not parts or len(parts) != len(word):
                        continue
                    body, contour = parts[-1]
                    base = single_plan(body, contour, place)
                    if not base or not re.fullmatch("[a-z]+ⁿ?[1-7]", base):
                        continue
                    onset, _ = split_spelling(body)
                    # A terminal syllable gives independent evidence of a
                    # citation form only if no other underlying onset is viable.
                    if len(parts) == 1:
                        guide.attested[place, word].add(base)
                        if place == "城里":
                            guide.city_singles[word, tuple(parts)].add(base)
                        guide.observe(place, word, base)
                    elif len(
                        possible_onsets(onset, parts[-2][0], place)
                    ) == 1 and onset not in {"w", "l", "m", "n", "ng", ""}:
                        guide.final_evidence[place, word[-1]].add(base)
        return guide

    def single_conflict(self, word, ipa, plan, *, book):
        """An isolated IPA contour and an authored spelling can disagree.

        Do not borrow the spelling of a homograph to 'fix' a dictionary
        reading. Preserve each scheme transcription and flag both for review.
        """
        if len(word) != 1 or not plan:
            return ""
        units = surface_tokens(ipa, "城里")
        if len(units) != 1:
            return ""
        key = (word, tuple(units))
        dictionary = self.city_singles.get(key)
        glossary = self.natural.get(key)
        if not dictionary or not glossary or len(dictionary) != 1 or len(glossary) != 1:
            return ""
        if dictionary == glossary or plan not in (dictionary if book else glossary):
            return ""
        return "跨书异注 · 此字的两份注音有出入。" + (
            "本条按《大词典》单字音标转写。"
            if book
            else "本条保留《简明词汇》的逐字拼音。"
        )

    def recover(self, word, ipa, place, parts):
        exact = self.words.get((word, ipa))
        if place == "城里":
            direct = exact or self.natural.get((word, tuple(parts)))
            if direct and len(direct) == 1:
                return (
                    next(iter(direct)),
                    "据《莆仙方言简明词汇》同词逐字本调，连读音相符",
                )
        last_tone = TONE_CLASSES.get(place, {}).get(parts[-1][1])
        results = []
        pending = []
        for n, (char, (body, contour)) in enumerate(zip(word, parts)):
            previous = parts[n - 1][0] if n else ""
            last = n == len(parts) - 1
            expected = last_tone if last else None
            initial, rime = split_spelling(body)
            if initial is None:
                return "", "逐字本调待核"
            possible = possible_onsets(initial, previous, place)
            choices = {}
            for known in self.candidates.get((place, char)) or self.final_evidence.get(
                (place, char), ()
            ):
                onset, final = split_spelling(known[:-1])
                if onset not in possible or not alike(final, rime):
                    continue
                if expected and known[-1] != expected:
                    continue
                # For polysyllables avoid assuming bracket structure. Only a
                # reliable final tone and a two-syllable contour can disambiguate.
                if (
                    n == 0
                    and len(parts) == 2
                    and not regular_tone(place, known[-1], last_tone, contour)
                ):
                    continue
                choices[known] = onset + rime + known[-1]
            # Do not let a cross-rime spelling outrank direct local evidence.
            same_rime = {key: value for key, value in choices.items() if key == value}
            if same_rime:
                choices = same_rime
            compatible = set(choices.values())
            if len(compatible) > 1 and place == "城里":
                aligned = self.tied.get((char, body, contour, last), set())
                preferred = {choices[k] for k in aligned if k in choices}
                if len(preferred) == 1:
                    compatible = preferred
            if len(compatible) > 1 and len({v[:-1] for v in compatible}) == 1:
                # One single-character reading in the very same locality
                # can disambiguate a less specific reading list.
                anchored = self.attested.get((place, char), set()) & compatible
                if len(anchored) == 1 and len(parts) == 2:
                    compatible = anchored
            if len(compatible) == 1:
                results.append(next(iter(compatible)))
                continue
            if (
                last
                and len(possible) == 1
                and (result := single_plan(body, contour, place))
            ):
                results.append(result)
                continue
            pending.append(n + 1)
            known_bases = {item[:-1] for item in compatible}
            if len(known_bases) == 1:
                results.append(next(iter(known_bases)))
            elif len(possible) == 1:
                results.append(body)
            else:
                results.append("□")
        if pending:
            note = "第" + "、".join(map(str, pending)) + "字本调待核"
            if all(x == "□" for x in results):
                return "", note
            return " ".join(results), note
        return " ".join(results), "据同地字音与原书连读音推定"
