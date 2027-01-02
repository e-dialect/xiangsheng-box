"""Index spellings for the Puxian reading plan. All source inputs are immutable."""

import re
import unicodedata

from config.public_materials import read_material

_SPELLING_EQUIVALENTS = str.maketrans(
    {"ⁿ": "n", "’": "'", "ü": "y", "ɡ": "g", "ɑ": "a"}
)
_DIACRITICS = re.compile(r"[\u0300\u0301\u0302\u0303\u0304\u0306\u030c\u030d\u030f]")
_SPELLING = re.compile(r"[a-z][a-z0-9 '·.\-]*")
_NON_LETTER = re.compile("[^a-z]")


def flat_spelling(value):
    """Search key only, never a pronunciation to display as evidence."""
    value = str(value or "").strip().casefold()
    if not value.isascii():
        value = unicodedata.normalize("NFC", value)
    if not value or len(value) > 320:
        return ""
    # Numbered ASCII readings need neither character substitutions nor NFD.
    if not value.isascii():
        value = _DIACRITICS.sub(
            "", unicodedata.normalize("NFD", value.translate(_SPELLING_EQUIVALENTS))
        )
    if not _SPELLING.fullmatch(value):
        return ""
    return _NON_LETTER.sub("", value)


VERSION = "pxm-plan-20261215-3"
PRONOUN_NOTE = "默认拼音将代词调标为第 3 调"


def display_plan_note(reading):
    # Only the auto-generated note changed. Leave quotes and manual edits alone.
    if (
        reading.plan_version.startswith("pxm-plan-")
        and reading.plan_note == "代词调按乡音社方案标为第 3 调"
    ):
        return PRONOUN_NOTE
    return reading.plan_note


def has_shared_contour(reading):
    """Classify an already-visible surface spelling, without querying source rows."""
    row = reading if isinstance(reading, dict) else vars(reading)
    return (
        row.get("status") == "reviewed"
        and row.get("usage_note") == "大词典拼音"
        and (row.get("plan_version") or "").startswith("pxm-plan-")
        and bool((row.get("surface_romanization") or "").strip())
    )


PLAN_FIELDS = (
    "plan_romanization",
    "plan_search",
    "plan_alternates",
    "plan_note",
    "plan_version",
)
_MATERIAL = read_material("reading-scheme.json", {})
INITIALS = _MATERIAL.get("INITIALS", {})
# 城里声韵表 + 旧词库实际用字。保留两地的真实韵值，包括 uai/uoi、
# 仙游鼻化与 β。ⁿ 只表示鼻化，不混同于鼻尾 ng。
FINALS = _MATERIAL.get("FINALS", {})
TONE_CLASSES = _MATERIAL.get("TONE_CLASSES", {})
# 文读字汇第 10–11 页的声韵表。o（莴）与 uo（锅）、e（厄）与 ei（鞋）
# 有别，入声另补短促韵尾。只处理有表证的韵型，不套用普通话规则。
LITERARY_OPEN = _MATERIAL.get("LITERARY_OPEN", {})
LITERARY_CHECKED = _MATERIAL.get("LITERARY_CHECKED", {})
MEDIAL = _MATERIAL.get("MEDIAL", {})


def literary_plan(value):
    raw = unicodedata.normalize("NFC", value).strip().lower()
    match = re.fullmatch(r"(ng|[bpmtdnlzcsgkhjqwy]?)([a-zü]+)([1-7])", raw)
    if not match:
        return ""
    onset, rime, tone = match.groups()
    if onset in {"y", "w"}:
        rime = (
            rime
            if onset == "y" and rime.startswith("ü")
            else MEDIAL.get(onset + rime, "")
        )
        onset = ""
    onset = {"j": "z", "q": "c"}.get(onset, onset)
    final = (LITERARY_CHECKED if tone in "67" else LITERARY_OPEN).get(rime)
    return onset + final + tone if final else ""


def dictionary_syllable(value):
    body = (
        unicodedata.normalize("NFD", value.replace("Ǿ", "Ø"))
        .replace("ʰ", "h")
        .replace("ʦ", "ts")
        .replace("ɑ", "a")
    )
    if body in FINALS:
        return FINALS[body]
    onset = ""
    for prefix, letter in INITIALS.items():
        if body.startswith(prefix):
            onset = letter
            body = body[len(prefix) :]
            break
    nasal = "\u0303" in body
    body = body.replace("\u0303", "")
    final = FINALS.get(body)
    if not final or (
        nasal
        and final not in {"a", "or", "i", "ia", "iu", "ua", "ui", "y", "ya", "ao", "ai"}
    ):
        return ""
    return onset + final + ("ⁿ" if nasal else "")


def surface_tokens(ipa, place):
    if place not in TONE_CLASSES:
        return []
    parts = re.findall(r"([^\d\s]+)([0-9]+)", ipa)
    if not parts or "".join(b + t for b, t in parts) != re.sub(r"\s+", "", ipa):
        return []
    syllables = []
    for n, (body, contour) in enumerate(parts):
        if n < len(parts) - 1 and len(body) > 1:
            # The dictionary normally preserves codas, but some entries indicate
            # the following onset's place of articulation instead (pp. 613–614).
            if body[-1] in "ptk":
                body = body[:-1] + "ʔ"
            elif body[-1] in "mn":
                body = body[:-1] + "ŋ"
        spelling = dictionary_syllable(body)
        if not spelling or contour not in {*TONE_CLASSES[place], "55", "0"}:
            return []
        syllables.append((spelling, contour))
    return syllables


def single_plan(spelling, contour, place):
    tone = TONE_CLASSES.get(place, {}).get(contour)
    if tone and ((tone in {"6", "7"}) == spelling.endswith("h")):
        return spelling + tone
    return ""


def dictionary_plan(ipa, place, writing, guide=None):
    parts = surface_tokens(ipa, place)
    if not parts:
        return "", "original", ""
    if len(parts) == 1 and len(writing) == 1 and parts[0][1] not in {"0", "55"}:
        return single_plan(*parts[0], place), "citation", ""
    if guide is None or len(parts) != len(writing):
        return "", "connected", "逐字本调待核"
    plan, provenance = guide.recover(writing, ipa, place, parts)
    return plan, "connected", provenance


def citation_plan(value):
    text = re.sub(r"\s+", "", value).lower()
    if not re.fullmatch(r"(?:[a-z]+ⁿ?[1-7])+", text):
        return ""
    return " ".join(re.findall(r"[a-z]+ⁿ?[1-7]", text))


# These are typed search tolerances, not equations between phonemes. Only
# whole rimes are exchanged. Never write these alternative strings to a source.
RIME_SETS = _MATERIAL.get("RIME_SETS", [])


def spellings(plan):
    import itertools

    if not plan or "□" in plan:
        return "", ""
    parts = plan.split()
    exact = flat_spelling(plan)
    choices = []
    for part in parts:
        bare = flat_spelling(part)
        match = re.fullmatch(r"(ng|[bpmdtnlzcsgkhw]?)([a-z]+)", bare)
        forms = [bare]
        if match:
            initial, rime = match.groups()
            for group in RIME_SETS:
                if rime in group:
                    forms.extend(initial + other for other in group if other != rime)
                    break
        choices.append(forms)
    # Retain whole-word boundaries and cap combinatorial expansion on phrases.
    suggestions = {
        "".join(terms) for terms in itertools.islice(itertools.product(*choices), 32)
    }
    suggestions.discard(exact)
    suggestions.discard("")
    return exact, "|".join(sorted(suggestions))


def plan_values(plan, note=""):
    search, others = spellings(plan)
    return dict(
        plan_romanization=plan,
        plan_search=search,
        plan_alternates=others,
        plan_note=note if plan else "",
        plan_version=VERSION,
    )


def jmch_plan(ipa, spelling):
    # Some rows have lost their internal tone separators. Do not index the
    # merged letters as a made-up syllable. Handle the older v abbreviation
    # only when the matching IPA syllable proves an open ɒ or ɒŋ.
    plan = citation_plan(spelling)
    if not plan:
        return ""
    pieces = plan.split()
    segments = re.findall(r"([^\d\s]+)([0-9]+)", ipa)
    converted = []
    for n, part in enumerate(pieces):
        stem = part[:-1].removesuffix("ⁿ")
        if "v" in stem:
            if (
                len(pieces) != len(segments)
                or not re.fullmatch(r"[dt]v(ng)?", stem)
                or not segments[n][0].endswith("ɒŋ" if stem.endswith("ng") else "ɒ")
            ):
                return ""
            part = part.replace("v", "or")
            stem = part[:-1]
        if stem != "ng":
            match = re.fullmatch("(ng|[bpmdtnlzcsgkhw]?)([a-z]+)", stem)
            if not match or match[2] not in _JMCH_FINALS:
                return ""
        converted.append(part)
    return " ".join(converted)


_JMCH_FINALS = frozenset(FINALS.values()) | {"yor", "yorh", "yorng", "ieu", "au", "uei"}


def jmch_fields(ipa, spelling):
    plan = jmch_plan(ipa, spelling)
    return dict(
        ipa_context=(
            ("citation" if len(re.findall(r"[0-9]+", ipa)) == 1 else "connected")
            if ipa
            else "original"
        ),
        base_romanization=spelling,
        surface_romanization="",
        **plan_values(
            plan, "按同音节 IPA 将旧写 v 转作 or" if "v" in spelling and plan else ""
        )
    )


def legacy_reading(row):
    """Preserve the earlier transcription and annotate the current tone system."""
    spelling = row.get("pinyin", "") or ""
    if "ipa" in row:
        if row.get("locality") == "仙游 游洋":
            row = {**row, "locality": "山里 游洋"}
        plan = citation_plan(spelling)
        note = "" if plan else "本调待核"
    else:
        # The older everyday phrases use 8 solely for the glottal pronouns.
        # The default scheme labels that special pronoun tone 3.
        plan = re.sub(r"\b(guoh|gwoh|dyh|zieh)8\b", r"\g<1>3", spelling)
        if re.search(r"[089]|\d\d", plan):
            plan = ""
        note = PRONOUN_NOTE if plan and plan != spelling else ""
    return {
        **row,
        "plan_format": "character" if "ipa" in row else "phrase",
        "plan_version": VERSION,
        "plan_romanization": plan,
        "plan_note": note,
    }


# Dictionary appendix pp. 620–622. Embedded "also pronounced" notes have
# a dialect spelling but lack their own IPA column. Return no fabricated IPA.
MARGINAL_FINAL = _MATERIAL.get("MARGINAL_FINAL", {})
MARGINAL_XIANYOU = _MATERIAL.get("MARGINAL_XIANYOU", {})


def marginal_plan(romanization, region, headword, guide=None):
    value = unicodedata.normalize(
        "NFC", romanization.replace("ɑ", "a").replace("ɡ", "g")
    )
    place = {"莆": "城里", "仙": "城关"}.get(region)
    tokens = re.findall(r"([^\d\s]+)([0-9]+)", value)
    if not tokens or "".join(a + b for a, b in tokens) != value:
        return ""
    forms = []
    for raw, contour in tokens:
        onset = ""
        if raw != "ng":
            m = re.match(r"^(ng|[bpmtdnlzcsgkhw])", raw)
            if m:
                onset = m.group()
                raw = raw[len(onset) :]
        final = (
            MARGINAL_XIANYOU.get(raw) if place == "城关" else ""
        ) or MARGINAL_FINAL.get(raw)
        if not final or contour not in {
            "13",
            "533",
            "453",
            "42",
            "21",
            "1",
            "4",
            "0",
            "55",
        }:
            return ""
        if place == "城关":
            contour = {"1": "2", "4": "23"}.get(contour, contour)
        forms.append((onset + final, contour))
    if len(forms) == 1 and len(headword) == 1:
        return single_plan(*forms[0], place or "城里")
    if len(forms) == len(headword) and place and guide:
        return guide.recover(headword, "", place, forms)[0]
    return ""
