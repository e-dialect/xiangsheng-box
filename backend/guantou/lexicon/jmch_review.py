"""Read-only review of dictionary notation, never of a contributor's recording."""

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import hashlib
import re
import unicodedata

from guantou.reading_scheme import TONE_CLASSES, citation_plan
from .jmch_audit import audit_jmch
from .sources import DICTIONARY, JMCH, LEGACY

REPAIR_VERSION = "pxm-jmch-repair-v1"
COLUMNS = (
    "编号",
    "版本",
    "词形",
    "原逐字拼音",
    "实际IPA",
    "程序意见",
    "疑点",
    "建议逐字拼音",
    "依据",
    "城里音候选",
    "结论",
    "核定逐字拼音",
    "核定IPA",
    "专家意见",
)
DECISIONS = ("保留原注", "采纳建议", "另行修订", "暂缓")
ORDERS = ("已整理", "待核", "可核对", "吻合")
TOKEN = re.compile(r"([a-z]+ⁿ?)(\d*)")


def compact(value):
    return "".join(unicodedata.normalize("NFC", value).split())


def clean_cell(value):
    # Protect spreadsheets even when the source row came from an editable site.
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "-", "+", "@")) else value


@dataclass(frozen=True)
class Source:
    record_id: int
    entry_id: int
    word: str
    py: str
    ipa: str
    version: str
    key: str

    @property
    def code(self):
        content = "\x1f".join((self.version, self.word, self.py, self.ipa))
        return self.key + "-" + hashlib.sha256(content.encode()).hexdigest()[:12]


def records():
    """Include only visible book material and explicitly attributed revisions.

    A legacy recording, even with a different IPA, is never a second spelling
    of the printed source. An uncredited user word is not in this export.
    """
    from .queries import public_records

    rows = (
        public_records(None)
        .filter(
            edition__source__in=[JMCH, LEGACY],
            edition__scope__code="莆仙",
        )
        .values_list(
            "id",
            "entry_id",
            "edition__source",
            "headword",
            "raw",
            "book_credit__match",
            "source_key",
        )
        .order_by("id")
    )
    for pk, entry, category, headword, raw, credit, key in rows.iterator():
        if category == JMCH:
            label, pinyin, ipa = "原表", raw.get("py"), raw.get("ipa")
        elif credit:
            label = {
                "exact": "旧站同原表",
                "revised": "旧站校订",
                "unpaired": "旧站署名未对齐",
            }[credit]
            pinyin, ipa = raw.get("standard_pinyin"), raw.get("standard_ipa")
        else:
            continue
        yield Source(
            pk,
            entry,
            headword,
            (pinyin or "").strip(),
            (ipa or "").strip(),
            label,
            ("J" if category == JMCH else "X") + str(key),
        )


def distinct_sources(sources):
    originals = {
        (item.word, compact(item.py), compact(item.ipa))
        for item in sources
        if item.version == "原表"
    }
    for item in sources:
        if (
            item.version != "原表"
            and (item.word, compact(item.py), compact(item.ipa)) in originals
        ):
            continue
        yield item


class RepairGuide:
    def __init__(self):
        self.city = defaultdict(set)
        self.words = defaultdict(set)
        self.spellings = defaultdict(set)
        self.totals = defaultdict(Counter)

    @classmethod
    def build(cls, sources):
        from heritage.models import Reading
        from .queries import public_records

        guide = cls()
        for char, spelling in (
            Reading.objects.filter(locality="莆田 城里")
            .values_list("character", "pinyin")
            .iterator()
        ):
            if len(char) == 1 and re.fullmatch("[a-z]+ⁿ?[1-7]", spelling):
                guide.city[char].add(spelling)
        for row in sources:
            if row.version != "原表":
                continue
            units = citation_plan(row.py).split()
            if len(units) == len(row.word):
                guide.spellings[row.word].add(" ".join(units))
                for char, unit in zip(row.word, units):
                    guide.totals[char][unit] += 1
        for word, ipa, spelling in (
            public_records(None)
            .filter(
                edition__source=DICTIONARY,
                edition__scope__code="莆仙",
                entry__pronunciation_variants__status="reviewed",
                entry__pronunciation_variants__dialect__code="城里",
                entry__pronunciation_variants__dialect__parent__code="莆田",
            )
            .exclude(entry__pronunciation_variants__status="disputed")
            .values_list(
                "headword",
                "entry__pronunciation_variants__ipa",
                "entry__pronunciation_variants__plan_romanization",
            )
            .iterator()
        ):
            plan = citation_plan(spelling)
            if len(word) == 1 and plan and len(plan.split()) == 1:
                guide.city[word].add(plan)
            if ipa and plan and len(plan.split()) == len(word):
                guide.words[word, compact(ipa)].add(plan)
                guide.spellings[word].add(plan)
        return guide

    def suggest(self, item):
        word, py, ipa = item.word, compact(item.py), item.ipa
        if re.match(r"^[①-⑳]", py) and citation_plan(py[1:]):
            proposal = citation_plan(py[1:])
            if not audit_jmch(word, proposal, ipa)["reasons"]:
                return proposal, "去除拼音栏的义项序号，音节与实际 IPA 相合", True
        pieces = TOKEN.findall(py)
        if (
            len(pieces) != len(word)
            or not pieces
            or "□" in word
            or "".join(base + tone for base, tone in pieces) != py
        ):
            return "", "", False
        malformed = [
            i for i, (_, tone) in enumerate(pieces) if not re.fullmatch("[1-7]", tone)
        ]
        match = self.words.get((word, compact(ipa)), set())
        if len(match) == 1:
            plan = next(iter(match))
            if plan != citation_plan(py) and len(plan.split()) == len(word):

                def same_segment(before, after):
                    # Older aspirated k was sometimes respelled kh.
                    return (
                        before == after
                        or before.startswith("kh")
                        and "k" + before[2:] == after
                    )

                if (
                    all(
                        same_segment(base, unit[:-1])
                        for (base, _), unit in zip(pieces, plan.split())
                    )
                    and not audit_jmch(word, plan, ipa)["reasons"]
                ):
                    auto = bool(malformed) and all(
                        n in malformed or tone == unit[-1]
                        for n, ((_, tone), unit) in enumerate(zip(pieces, plan.split()))
                    )
                    return (
                        plan,
                        "同一词形、城里整词 IPA 和音段均对应，逐字音另有完整记录",
                        auto,
                    )
        if len(malformed) != 1:
            return "", "", False
        pos = malformed[0]
        char = word[pos]
        base, contour = pieces[pos]
        options = {u for u in self.city[char] if u[:-1] == base}
        category = TONE_CLASSES.get("城里", {}).get(contour)
        supported = [u for u in options if self.totals[char][u] >= 2]
        explicit = [u for u in supported if u[-1] == category]
        if len(explicit) == 1:
            chosen = explicit[0]
        elif len(supported) == 1 and len(options) == 1:
            chosen = supported[0]
        else:
            repeated = [
                u for u, n in self.totals[char].items() if u[:-1] == base and n >= 2
            ]
            if len(repeated) != 1:
                return "", "", False
            chosen = repeated[0]
            plan = " ".join(
                chosen if i == pos else stem + number
                for i, (stem, number) in enumerate(pieces)
            )
            return (
                plan,
                f"同字同拼写在原表另有{self.totals[char][chosen]}处作 {chosen}，本条尚需对照实读",
                False,
            )
        plan = " ".join(
            chosen if i == pos else stem + number
            for i, (stem, number) in enumerate(pieces)
        )
        note = f"第{pos + 1}字「{char}」有城里单字音 {chosen}，原表另有{self.totals[char][chosen]}处同读"
        check = audit_jmch(word, plan, ipa)
        # Do not infer from a non-final contour alone. Multiple attestations
        # and an explicit matching tone, or a unique complete match, are needed.
        auto = not check["reasons"] and (len(options) == 1 or bool(explicit))
        if not auto and len(options) == 1:
            # The two columns were independently edited. A verified written form
            # can stand on its own without claiming that the IPA voices it.
            if plan in self.spellings[word]:
                note += "，另有同词逐字音"
                auto = True
            elif explicit and self.totals[char][chosen] >= 4:
                note += "，原拼音中的调值与该字本调相符"
                auto = True
            elif (
                len(word) > 2
                and self.totals[char][chosen] >= 4
                and all("本调 " in message for message in check["reasons"])
            ):
                note += "，音段吻合"
                auto = True
        if not auto and not check["reasons"]:
            return plan, note, False
        if check["reasons"]:
            note += "。仅核逐字音，实际 IPA 仍需复核" if auto else "。需另核实际 IPA"
        return plan, note, auto


def review(item, guide):
    check = audit_jmch(item.word, item.py, item.ipa)
    suggestion, basis, automatic = "", "", False
    if check["reasons"]:
        suggestion, basis, automatic = guide.suggest(item)
    if automatic:
        label = "已整理"
        after = audit_jmch(item.word, suggestion, item.ipa)
        candidate = after["city_ipa"]
        if after["reasons"]:
            check = {**check, "reasons": [*check["reasons"], *after["reasons"]]}
    elif check["reasons"]:
        weak = all("本调 " in note for note in check["reasons"])
        label = "可核对" if weak and not suggestion else "待核"
        candidate = ""
    else:
        label, candidate = "吻合", check["city_ipa"]
    return (
        item.code,
        item.version,
        item.word,
        item.py,
        item.ipa,
        label,
        "。".join(check["reasons"]),
        suggestion,
        basis,
        candidate,
        "",
        "",
        "",
        "",
    )


def export_reviews(stream, rows):
    writer = csv.writer(stream)
    writer.writerow(COLUMNS)
    for row in sorted(rows, key=lambda r: (ORDERS.index(r[5]), r[1], r[0])):
        writer.writerow(map(clean_cell, row))
