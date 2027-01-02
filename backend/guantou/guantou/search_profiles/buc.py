"""Query-only Puxian BUC inversion. No change to stored romanizations or keys."""

import re
import unicodedata

from ..reading_scheme import flat_spelling

_QUERY_TRANSLATION = str.maketrans({"’": "'", "ᴺ": "ⁿ", "ɡ": "g", "ɑ": "a"})
_SYLLABLE_SEPARATORS = (" ", "-", "'", "’", "·", ".")
_BUC_TONE_MARKS = {
    "\u0301": "2",
    "\u0302": "3",
    "\u030d": "4",
    "\u0304": "5",
}
_BUC_DIRECT_RIMES = {
    "e": ("ae",),
    "au": ("ao",),
    "a\u0324": ("e",),
    "a\u0324h": ("eih",),
    "a\u0324u": ("ieo",),
    "e\u0324": ("oe",),
    "e\u0324ng": ("oeng",),
    "e\u0324h": ("oeh",),
    "o\u0324": ("or",),
    "o\u0324ng": ("orng",),
    "o\u0324h": ("orh",),
    "io\u0324": ("yo",),
    "io\u0324ng": ("yong",),
    "io\u0324h": ("yoh",),
    "u\u0324": ("y",),
    "u\u0324a": ("ya",),
    "u\u0324ng": ("yng",),
    "u\u0324h": ("yh",),
    "eoh": ("oh",),
    **{
        rime: (rime,)
        for rime in (
            "a",
            "i",
            "u",
            "ai",
            "ia",
            "iu",
            "ua",
            "ue",
            "ui",
            "uai",
            "uoi",
            "uei",
            "iau",
            "ang",
            "eng",
            "ing",
            "ieng",
            "ung",
            "uang",
            "ah",
            "eh",
            "ih",
            "iah",
            "ieh",
            "uh",
            "uah",
            "uoh",
        )
    },
}
_NATIVE_PINYIN_FINALS = frozenset(
    {
        "a",
        "or",
        "ae",
        "e",
        "ei",
        "oe",
        "o",
        "uo",
        "i",
        "y",
        "u",
        "ai",
        "ao",
        "au",
        "ou",
        "ia",
        "ieo",
        "ieu",
        "iu",
        "ua",
        "ue",
        "ui",
        "yo",
        "yor",
        "ya",
        "uai",
        "uoi",
        "uei",
        "iau",
        "ang",
        "orng",
        "eng",
        "oeng",
        "ong",
        "ing",
        "ieng",
        "ung",
        "uang",
        "yng",
        "yong",
        "yorng",
        "ng",
        "ah",
        "orh",
        "eh",
        "eih",
        "oeh",
        "oh",
        "ih",
        "iah",
        "ieh",
        "uh",
        "uah",
        "uoh",
        "yh",
        "yoh",
        "yorh",
    }
)
_MAX_BUC_QUERY_SYLLABLES = 8
_MAX_BUC_QUERY_CANDIDATES = 16


def compact_plan_query(value):
    """Normalize a toned romanization query by stripping legal syllable separators."""
    raw = unicodedata.normalize("NFC", str(value or "").strip())
    if not raw or len(raw) > 120:
        return ""
    folded = raw.translate(_QUERY_TRANSLATION).replace("ü", "y").casefold()
    if re.search(r"^[-'·.]|[-'·.]$|[-'·.]\s*\d", folded):
        return ""
    return re.sub(r"[\s\-'·.]+", "", folded)


def _is_native_pinyin_token(token):
    stem = token[:-1] if token.endswith("ⁿ") else token
    if stem == "ng":
        return True
    match = re.fullmatch(r"(ng|[bpmdtnlzcsgkhw]?)([a-z]+)", stem)
    return bool(match and match[2] in _NATIVE_PINYIN_FINALS)


def parse_buc_syllable(raw_token):
    """Deterministically invert one Hinghwa BUC syllable per puxianBuc.js rules."""
    if not raw_token or any(ch.isdigit() for ch in raw_token):
        return None
    token = unicodedata.normalize(
        "NFD", raw_token.translate(_QUERY_TRANSLATION).casefold()
    )
    has_nasal = token.endswith("ⁿ")
    body = token[:-1] if has_nasal else token
    if not body or "ⁿ" in body:
        return None
    marks = re.findall(r"[\u0301\u0302\u0304\u030d]", body)
    if len(marks) > 1:
        return None
    mark = marks[0] if marks else ""
    if mark:
        idx = body.index(mark)
        prefix = body[:idx]
        if not (
            re.search(r"[aeiou]\u0324?$", prefix)
            or (prefix.endswith("n") and body[idx + 1 :] == "g")
        ):
            return None
    toneless = re.sub(r"[\u0301\u0302\u0304\u030d]", "", body)
    if not re.fullmatch(r"(?:[a-z]|[aeou]\u0324)+", toneless):
        return None
    if toneless == "ng":
        onset, rime = "", "ng"
    elif toneless.startswith("ch"):
        onset, rime = "c", toneless[2:]
    elif toneless.startswith("ng"):
        onset, rime = "ng", toneless[2:]
    elif toneless[0] in "bpmdtnlcsgkh" and (
        len(toneless) == 1 or toneless[1] != "\u0324"
    ):
        onset = "z" if toneless[0] == "c" else toneless[0]
        rime = toneless[1:]
    elif toneless[0] in "aeiou":
        onset, rime = "", toneless
    else:
        return None
    if not rime:
        return None
    checked = rime.endswith("h")
    if has_nasal and (checked or rime.endswith("ng")):
        return None
    if checked:
        if mark and mark != "\u030d":
            return None
        tone = "7" if mark == "\u030d" else "6"
    else:
        tone = _BUC_TONE_MARKS[mark] if mark else "1"

    if rime == "ng":
        toned_finals = untoned_finals = ("ng",)
    elif rime == "o":
        toned_finals = untoned_finals = ("ou",) if mark else ("o", "ou")
    elif rime == "eo":
        toned_finals = ("o",) if mark else ()
        untoned_finals = ("o",)
    elif rime == "ong":
        if mark:
            return None
        toned_finals = untoned_finals = ("ong",)
    elif rime == "eong":
        toned_finals = ("ong",) if mark else ()
        untoned_finals = ("ong",)
    elif rime in _BUC_DIRECT_RIMES:
        toned_finals = untoned_finals = _BUC_DIRECT_RIMES[rime]
    else:
        return None

    suffix = "ⁿ" if has_nasal else ""
    explicit_diacritic = bool("\u0324" in token or mark or "ɡ" in raw_token)
    return {
        "toned": tuple(f"{onset}{final}{suffix}{tone}" for final in toned_finals),
        "untoned": tuple(f"{onset}{final}{suffix}" for final in untoned_finals),
        "has_mark": bool(mark),
        "explicit_diacritic": explicit_diacritic,
    }


def parse_buc_query(value):
    """Parse a multi-syllable or single-syllable BUC query into Puxian pinyin candidates."""
    import itertools

    raw = str(value or "").strip()
    if not raw or len(raw) > 120 or any(ch.isdigit() for ch in raw):
        return None
    normalized = raw.translate(_QUERY_TRANSLATION)
    if re.search(r"^[-'·.]|[-'·.]$", normalized):
        return None
    tokens = [tok for tok in re.split(r"[\s\-'·.]+", normalized) if tok]
    if not tokens or len(tokens) > _MAX_BUC_QUERY_SYLLABLES:
        return None
    parsed = [parse_buc_syllable(tok) for tok in tokens]
    if any(item is None for item in parsed):
        return None

    toned_choices = [item["toned"] for item in parsed]
    toned = (
        tuple(
            dict.fromkeys(
                "".join(parts)
                for parts in itertools.islice(
                    itertools.product(*toned_choices), _MAX_BUC_QUERY_CANDIDATES
                )
            )
        )
        if all(toned_choices)
        else ()
    )
    untoned_stems = tuple(
        dict.fromkeys(
            " ".join(parts)
            for parts in itertools.islice(
                itertools.product(*(item["untoned"] for item in parsed)),
                _MAX_BUC_QUERY_CANDIDATES,
            )
        )
    )
    untoned_flats = tuple(
        dict.fromkeys(filter(None, (flat_spelling(stem) for stem in untoned_stems)))
    )
    native_compatible = all(_is_native_pinyin_token(tok.casefold()) for tok in tokens)
    return {
        "toned": toned,
        "untoned_stems": untoned_stems,
        "untoned_flats": untoned_flats,
        "has_mark": any(item["has_mark"] for item in parsed),
        "explicit_diacritic": any(item["explicit_diacritic"] for item in parsed),
        "native_compatible": native_compatible,
    }


def reading_query_plan(value):
    """Build primary and secondary query-time reading keys without mutating stored columns."""
    buc = parse_buc_query(value)
    if buc and buc["explicit_diacritic"]:
        primary_flat = buc["untoned_flats"][0] if buc["untoned_flats"] else ""
        if not primary_flat:
            return None
        return {
            "explicit_buc": True,
            "flat": primary_flat,
            "primary_toned": buc["toned"],
            "primary_untoned": buc["untoned_flats"],
            "secondary_toned": (),
            "secondary_untoned": (),
            "alternate_flats": buc["untoned_flats"],
            "binding_tone": buc["has_mark"],
        }

    native_flat = flat_spelling(value)
    if not native_flat:
        return None
    native_compact = compact_plan_query(value)
    has_digits = any(ch.isdigit() for ch in str(value or ""))
    secondary_toned = ()
    secondary_untoned = ()
    alternate_flats = (native_flat,)
    if buc and not has_digits:
        secondary_toned = tuple(
            cand for cand in buc["toned"] if flat_spelling(cand) != native_flat
        )
        secondary_untoned = tuple(
            cand for cand in buc["untoned_flats"] if cand != native_flat
        )
        if not buc["native_compatible"] and secondary_untoned:
            alternate_flats = tuple(dict.fromkeys((native_flat, *secondary_untoned)))
    return {
        "explicit_buc": False,
        "flat": native_flat,
        "primary_toned": (native_compact,) if native_compact else (),
        "primary_untoned": (native_flat,),
        "secondary_toned": secondary_toned,
        "secondary_untoned": secondary_untoned,
        "alternate_flats": alternate_flats,
        "binding_tone": has_digits,
    }


def nasalized_reading_prefixes(value):
    """Deterministic ASCII n -> ⁿ single-syllable prefixes for character phonology search."""
    raw = unicodedata.normalize("NFC", str(value or "").strip())
    if not raw or len(raw) > 120:
        return ()
    folded = raw.translate(_QUERY_TRANSLATION).replace("ü", "y").casefold()
    prefixes = []
    if folded != raw.casefold():
        prefixes.append(folded)
    match = re.fullmatch(r"([a-z]*[aeiouy])n([1-8]?)", folded)
    if match:
        prefixes.append(f"{match[1]}ⁿ{match[2]}")
    return tuple(dict.fromkeys(prefixes))
