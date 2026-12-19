"""Compare the two independent JMCH columns without deriving one from the other.

An aligned row is compatible with the city rules, not proof that a character
has only one reading or that a recording exists. city_ipa is a candidate for
the *city syllable inventory*; the provider must still verify the whole plan.
"""

import re
import unicodedata

from guantou.reading_scheme import TONE_CLASSES, dictionary_syllable, jmch_plan
from .citation_evidence import possible_onsets, regular_tone, split_spelling

# JMCH final contours agree with the book convention, but city single-syllable
# inventory labels (莆田 城里) use 11 for 阳去 and 21 for 阴入. 55 only occurs
# as a derived contour here. Do not globally replace digits in IPA strings.
CITY_TONES = dict(zip("1234567", ("533", "13", "453", "42", "11", "21", "4")))
# Correspondences checked against the city character table. No general
# spelling-search aliases (e.g. uoi), no iaŋ→iɛŋ merger, no inserted initials.
CITY_RIMES = {"uai": "ue", "iau": "ieu"}
OLD_SPELLINGS = {"yor": "yo", "yorng": "yong", "yorh": "yoh", "au": "ao", "ieu": "ieo"}
SEGMENT = re.compile(r"(tsh|ts|ph|th|kh|[ptkmnŋlɬhβ]?)(.+)")
NEXT = {"p": ("p", "m"), "t": ("t", "n", "ɬ", "l"), "k": ("k", "ŋ", "h")}
NEXT.update(m=NEXT["p"], n=NEXT["t"])


def audit_jmch(writing, py, ipa):
    """Return a deterministic, JSON-ready report. All positions are 1-based."""
    writing, py, ipa = (
        v.strip() if isinstance(v, str) else "" for v in (writing, py, ipa)
    )
    plan = jmch_plan(ipa, py)
    syllables = plan.split()
    reasons = []
    positions = []
    targets = []
    unsupported = False

    def flag(reason, position=None, *, unknown=False):
        nonlocal unsupported
        unsupported |= unknown
        if position is not None:
            if position not in positions:
                positions.append(position)
            reason = f"第{position}字「{writing[position-1]}」{reason}"
        reasons.append(reason)

    ipa = unicodedata.normalize("NFC", ipa).replace("ʰ", "h").replace("ʦ", "ts")
    parts = re.findall(r"([^\s\d]+)([0-9]+)", ipa)
    if not writing or not re.fullmatch(r"[㐀-䶿一-鿿𠀀-𲎯]+", writing):
        flag("词形缺字或有符号，需确认字音边界", unknown=True)
    if not plan:
        if re.search(r"[1-5]{2,}", py):
            flag("拼音含多位调值，疑似写入连读音或漏写音节分隔", unknown=True)
        else:
            flag("原拼音缺失或无法按本调逐字分音", unknown=True)
    elif len(syllables) != len(writing):
        flag(f"拼音有{len(syllables)}音节，词形有{len(writing)}字", unknown=True)
    if not parts or "".join(b + t for b, t in parts) != re.sub(r"\s+", "", ipa):
        flag("IPA 缺失或有未能分音的符号", unknown=True)
    elif len(parts) != len(writing):
        flag(f"IPA 有{len(parts)}音节，词形有{len(writing)}字", unknown=True)

    if not unsupported:
        previous = ""
        for n, (token, (body, tone)) in enumerate(zip(syllables, parts), 1):
            original = body + tone
            last = n == len(parts)
            onset, rime = split_spelling(token[:-1])
            base = token[-1]
            if (base in "67") != token[:-1].endswith("h"):
                flag(f"拼音 {token} 的韵尾和入声调号不相符", n)
            if not last and len(body) > 1 and body[-1] in NEXT:
                # Broad inventory uses /ŋ/ and /ʔ/ for the assimilated codas;
                # only accept a matching following place of articulation.
                if not parts[n][0].startswith(NEXT[body[-1]]):
                    flag(f"IPA {original} 的韵尾与后一声母不对应", n)
                    previous = ""
                    continue
                body = body[:-1] + ("ŋ" if body[-1] in "mn" else "ʔ")
            observed = dictionary_syllable(body)
            segment = SEGMENT.fullmatch(body)
            if not observed or not segment:
                flag(f"IPA 音节 {original} 无可靠对照", n, unknown=True)
                previous = ""
                continue
            surf, final = split_spelling(observed)
            if onset not in possible_onsets(surf, previous, "城里"):
                flag(f"拼音 {token} 和 IPA {original} 声母不合，可能另有说法", n)
            if OLD_SPELLINGS.get(rime, rime) != final:
                flag(f"拼音 {token} 和 IPA {original} 韵母不合，可能另有说法", n)
            previous = observed
            category = TONE_CLASSES.get("城里", {}).get(tone)
            if tone == "55" and not last:
                category = "H"
            if not category or (category in "67") != observed.endswith("h"):
                flag(f"IPA 调值 {tone} 与音节位置或入声韵尾不合", n, unknown=True)
                continue
            if last and category != base:
                flag(
                    f"拼音第{base}调与 IPA 末音 {tone}（第{category}调）不合，需核对异读",
                    n,
                )
            if not last and not regular_tone("城里", base, syllables[n][-1], tone):
                reason = (
                    "疑似把连读音写作本调，亦请核对未变调或分组"
                    if category == base
                    else "请核对连读调或另一读法"
                )
                flag(
                    f"本调 {base} 接 {syllables[n][-1]} 与 IPA {tone} 不合，{reason}", n
                )
            initial, vowel = segment.groups()
            initial = re.sub(r"^(ts|[ptk])h$", r"\1ʰ", initial)
            targets.append(
                initial + CITY_RIMES.get(vowel, vowel) + CITY_TONES.get(category, tone)
            )
    return dict(
        status="unsupported" if unsupported else "review" if reasons else "aligned",
        reasons=reasons,
        positions=positions,
        plan_romanization=plan,
        city_ipa="" if reasons else " ".join(targets),
        synthesizable=not reasons,
    )
