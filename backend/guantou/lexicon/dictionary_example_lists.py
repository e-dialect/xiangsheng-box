"""Printed list layouts whose members each carry their own headword slot."""

import re

HAN = r"〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af"
COUNTED = rf"蜀～[{HAN}]{{1,8}}"
MEASURE_LIST = re.compile(rf"{COUNTED}(?:丨{COUNTED})+[。]?")
TRANSLATED = rf"[{HAN}～]{{2,12}}（[{HAN}]{{1,24}}）"
TRANSLATED_LIST = re.compile(rf"{TRANSLATED}(?:、{TRANSLATED})+[。]?")
EXTENDED_USAGE = re.compile(
    rf"((?:引申为|也喻指)[{HAN}、]+)：([{HAN}～]*～[{HAN}～]*。?)"
)
LIST_MEMBER = re.compile(rf"[{HAN}～]{{2,24}}(?:（[{HAN}]{{1,32}}）)?")
SHORT_PAIR = re.compile(rf"([{HAN}]{{1,3}}～)([；。])([{HAN}]{{1,3}}～。)")
WITH_TRANSLATION = rf"[{HAN}，]*～[{HAN}，]*（[{HAN}，]{{1,48}}）"
ADJACENT = re.compile(rf"({WITH_TRANSLATION})({WITH_TRANSLATION}。)")


def split_marked_list(fragment, *, comprehensive):
    # U+2223 occurs in place of an ASCII vertical bar in one edition.
    # Do not interpret a mathematical expression or a literal 丨 as a list.
    if comprehensive and "∣" in fragment:
        pieces = fragment.split("∣")
        if all(
            "～" in item.partition("（")[0]
            and LIST_MEMBER.fullmatch(item.removesuffix("。"))
            for item in pieces
        ):
            return pieces
    pair = SHORT_PAIR.fullmatch(fragment)
    if pair:
        return [pair[1] + ("。" if pair[2] == "。" else ""), pair[3]]
    if not comprehensive:
        adjacent = ADJACENT.fullmatch(fragment)
        if adjacent:
            return list(adjacent.groups())
    return [fragment]


def split_dictionary_item(fragment):
    first, _, rest = fragment.partition("。")
    if (
        "～" in first
        and re.fullmatch(rf"[{HAN}～]+", first)
        and EXTENDED_USAGE.fullmatch(rest)
    ):
        # An explicitly introduced figurative use is not part of the
        # preceding example and does not imply a new numbered sense.
        return [first + "。", rest]
    # 丨 may itself be a character. Require the repeated numeral and slot.
    if MEASURE_LIST.fullmatch(fragment):
        return fragment.split("丨")
    if TRANSLATED_LIST.fullmatch(fragment):
        pieces = fragment.split("、")
        if all("～" in piece.partition("（")[0] for piece in pieces):
            return pieces
    return [fragment]
