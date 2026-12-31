"""Additional complete example lists in the literary character dictionary."""

import re

HAN = r"〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af"
CLAUSE = rf"[{HAN}]{{1,12}}"
WORD = rf"[{HAN}～]{{2,4}}"
LIST = re.compile(
    rf"(?P<label>{CLAUSE}(?:[，、]{CLAUSE}){{0,2}})[：:]"
    rf"(?P<words>{WORD}(?:[，、；]{WORD})*)"
)
SPECIAL_LABEL = re.compile(
    r"地名|人名|名用字|姓名|姓|国名|水名|山名|村名|县名|街名|旧名|地在|通假|同音|读音|读作|又读|异体|误作|今作|方言|吴语|粤语"
)
EXAMPLE_FIRST = re.compile(
    rf"(?P<words>{WORD}(?:[，、]{WORD})*)，(?P<note>[{HAN}]{{2,24}})。"
)
SPECIAL_NOTE = re.compile(
    r"名|姓|注音|读|同字|又作|另见|原作|旧作|见于|写作|古同|族|今称|简称|地区|地处|位于|人物|书画家"
    r"|皇|上古|神话|传说|朝|氏|诸侯|将军|帝|之子|妃|大臣|诗人|[省市县镇乡村国]|人$|在"
    r"|王后|宠后|高僧|首领|音译|山别称|山$|峡口"
    r"|^(今|即|古称|旧称|相传|又叫|也叫|见|参看|本作|同|字|系|亦作|俗作|简作|用于)"
)


def examples_before_note(gloss, headword):
    """Index an explicit leading form, never infer what the following note defines."""
    match = EXAMPLE_FIRST.fullmatch(gloss.strip())
    if not match or SPECIAL_LABEL.search(gloss) or SPECIAL_NOTE.search(match["note"]):
        return []
    words = re.split("[，、]", match["words"])
    for word in words:
        if (
            "～" not in word
            or word.startswith(("又作", "亦作", "见", "即", "通假", "另见", "同上"))
            or word.replace("～", headword).endswith(
                tuple("省市县镇乡村河水州湖山溪江海庙城洲")
            )
        ):
            return []
    return words


def additional_fragments(gloss, headword):
    """Accept only complete labelled lists, all members explicitly marked."""
    if not isinstance(gloss, str) or not re.fullmatch(rf"[{HAN}]", headword):
        return []
    match = LIST.fullmatch(gloss.strip().removesuffix("。"))
    if not match:
        return examples_before_note(gloss, headword)
    if SPECIAL_LABEL.search(match["label"]):
        return []
    words = re.split("[，、；]", match["words"])
    # A plain label and one word are already handled by the original parser.
    if len(words) == 1 and not re.search("[，、]", match["label"]):
        return []
    if any("～" not in word for word in words):
        return []
    if any(
        len(word) >= 3 and word.replace("～", headword).endswith(tuple("省市县镇乡村"))
        for word in words
    ):
        return []
    return words
