"""Parse layout conventions without modifying the source snapshot."""

import re
from dataclasses import dataclass, field

from .sources import DICTIONARY, JMCH, LEGACY, LITERARY, UNKNOWN

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
NUMBER = rf"[{CIRCLED}]|[1-9][0-9]?"
REGION = r"〔(?P<region>仙游游洋|山里游洋|莆田新县|山里新县|游洋|新县|山里|仙|莆)〕"
WRITING = r"(?:“(?P<quoted>[^”]+)”|【(?P<bracketed>[^】]+)】)"
RELATION = re.compile(
    rf"(?:义(?P<source>{NUMBER})\s*)?"
    rf"(?:{REGION}\s*)?(?P<type>义同|同(?=【)|也说|也叫|亦说|又说|说|参看|另见)"
    rf"\s*{WRITING}(?:\s*(?:的)?义?(?P<target>{NUMBER}))?"
)
ALTERNATE_READING = re.compile(
    rf"(?:义(?P<sense>{NUMBER})\s*)?(?:{REGION}\s*)?"
    r"(?:也念|又念|念)\s*(?P<reading>[^，。；、\s]+)"
)
SCOPE = re.compile(rf"^({REGION})")
SEE_READING = re.compile(r"^另见\s*(?P<reading>[^，。；、\s]+)")
TARGET_NUMBER = re.compile(rf"义?(?P<number>{NUMBER})$")
MARKER = re.compile(r"([◆■▲●])")
HAN_EXAMPLE = re.compile(r"[:：]")


def number(marker):
    if not marker:
        return None
    return CIRCLED.index(marker) + 1 if marker in CIRCLED else int(marker)


@dataclass
class ParsedSense:
    number: int
    gloss: str
    examples: list[str] = field(default_factory=list)
    usage_note: str = ""
    region: str | None = None


@dataclass
class Reference:
    source_number: int | None
    target_writing: str
    target_number: int | None
    kind: str
    region: str | None
    text: str
    target_reading: str = ""


@dataclass
class Reading:
    romanization: str
    region: str | None
    sense_number: int | None
    text: str


@dataclass
class ParsedDefinition:
    senses: list[ParsedSense] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    readings: list[Reading] = field(default_factory=list)
    notes: str = ""
    issues: list[tuple[str, str, int | None]] = field(default_factory=list)


def _balanced(section):
    pairs = {"（": "）", "(": ")", "“": "”", "【": "】", "《": "》"}
    stack = []
    for char in section:
        if char in pairs:
            stack.append(pairs[char])
        elif char in pairs.values():
            if not stack or stack.pop() != char:
                return False
    return not stack


def _example_section(text):
    fields = HAN_EXAMPLE.split(text, maxsplit=1)
    if len(fields) != 2 or not re.search("[～~]", fields[1]):
        return False
    gloss = fields[0]
    return bool(re.match(r"^[（(\u3400-\u9fff]", gloss)) and not gloss.startswith(
        ("参看", "参见", "另见", "同【", "义同", "見", "见【", "参照", "注：")
    )


def _numbered_examples(body, source):
    """Recognise a complete printed run whose examples abut the next heading."""
    markers = "".join(re.findall(rf"[{CIRCLED}]", body))
    if markers == "②":
        # An unnumbered opening sense is only safe when *both* sections
        # have a complete, independent example including a headword slot.
        first, second = body.split("②")
        if first.endswith("。") and all(
            _example_section(part) and _balanced(part) for part in (first, second)
        ):
            return [(1, first), (2, second)]
        return None
    if len(markers) < 2 or not CIRCLED.startswith(markers):
        return None
    prefix, *parts = re.split(rf"[{CIRCLED}]", body)
    if re.fullmatch(r"(?:副词[。，]|量词。(?:用于)?)", prefix):
        # Keep the printed lead-in in the first gloss so that existing
        # source-addresses stay valid. Do not copy it onto later senses.
        if not _example_section(parts[0]) or not all(
            _example_section(part) or re.fullmatch(r"用于[\u3400-\u9fff]+。", part)
            for part in parts[1:]
        ):
            return None
        parts[0] = prefix + "①" + parts[0]
    elif prefix:
        # Some works put the first heading *after* its short gloss.
        if (
            len(parts) != 2
            or not parts[0].endswith("。")
            or not re.fullmatch(r"[\u3400-\u9fff]{1,12}[:：]", prefix)
        ):
            return None
        parts[0] = prefix + parts[0]
        if not all(map(_example_section, parts)):
            return None
    if not prefix and all(s.endswith(tuple("。！？!?；;\n")) for s in parts[:-1]):
        # The ordinary parser handles standard headings and references.
        return None
    if not all(s.strip() and _balanced(s) for s in parts):
        return None
    for i, current in enumerate(parts[1:]):
        previous = parts[i]
        if previous[-1] in "。！？!?；;\n":
            continue
        # Never turn a translation, quotation, figure or reference into
        # a new definition. Check BOTH sides of the nonstandard boundary.
        if not _example_section(previous) or previous.endswith(
            ("参见", "参看", "另见", "义同", "参照", "之义")
        ):
            return None
        if not previous.endswith(("）", ")", "|", "｜")) and not (
            source in (JMCH, LEGACY)
            and re.search(r"[～~][\u3400-\u9fff]{0,2}$", previous)
        ):
            return None
        if not _example_section(current):
            # A short, example-less intervening gloss can end at the next
            # regular header, but never at an unverified terminal numeral.
            if not (
                source in (JMCH, LEGACY)
                and i + 2 < len(parts)
                and re.fullmatch(r"[\u3400-\u9fff]{2,10}；", current)
                and _example_section(parts[i + 2])
            ):
                return None
    return [
        (n, (item.rstrip("|｜") if n < len(parts) else item).strip())
        for n, item in enumerate(parts, 1)
    ]


def contains_multiple_senses(gloss):
    """A whole-word recording cannot settle a multi-sense transcription.

    At this stage only the gloss is available. Use the broader transcription
    grammar to exclude unqualified audio, never to assign a new sense to it.
    """
    return "②" in gloss and len(parse_definition(gloss, source=LEGACY).senses) > 1


def definition_sections(body, *, source=None):
    # Only apply printed syntax to known editions and their transcription.
    # The caller retains the original archival entry and its review status.
    if source in (DICTIONARY, JMCH, LEGACY) and "②" in body:
        sections = _numbered_examples(body, source)
        if sections:
            return sections, None
    if not body.startswith(CIRCLED[0]):
        return [(1, body)], None
    expected = 0
    headers = []
    for match in re.finditer(rf"[{CIRCLED}]", body):
        marker = match.group()
        if marker != CIRCLED[expected]:
            continue
        # A numbered reference in a gloss is not a section boundary.
        if match.start() != 0 and (
            body[match.start() - 1] not in "。！？!?；;\n"
            or body[match.start() :].startswith(marker + "”")
        ):
            continue
        headers.append(match)
        expected += 1
        if expected == len(CIRCLED):
            break
    headers_end = [match.start() for match in headers[1:]] + [len(body)]
    sections = [
        (index, body[header.end() : end].strip())
        for index, (header, end) in enumerate(zip(headers, headers_end), 1)
    ]
    dangling = re.search(rf"[。！？!?；;\n][{CIRCLED}]", sections[-1][1])
    return sections, dangling.group() if dangling else None


def parse_definition(text, *, source=None):
    body, separator, annotation = text.strip().partition("‖")
    # Some editions append marked notes directly without a double bar.
    first_marker = MARKER.search(body)
    if first_marker:
        remainder = body[first_marker.start() :]
        body = body[: first_marker.start()]
        annotation = remainder + (separator + annotation if separator else "")
    parsed = ParsedDefinition(notes=annotation)
    sections, dangling = definition_sections(body.strip(), source=source)
    if dangling:
        parsed.issues.append(("irregular-sense-number", dangling, None))
    if not body.strip():
        parsed.issues.append(("empty-definition", text, None))
    for sense_number, section in sections:
        scope = SCOPE.match(section)
        content = section[scope.end() :].strip() if scope else section
        relation = RELATION.match(content)
        gloss, *examples = (
            [content] if relation else HAN_EXAMPLE.split(content, maxsplit=1)
        )
        parsed.senses.append(
            ParsedSense(
                sense_number,
                gloss.strip(),
                examples=(
                    [
                        item.strip("。 ")
                        for item in examples[0].split("|")
                        if item.strip("。 ")
                    ]
                    if examples
                    else []
                ),
                usage_note=scope.group() if scope else "",
                region=scope.group("region") if scope else None,
            )
        )
        if relation:
            parsed.references.append(make_reference(relation, sense_number))
        elif content.startswith(("义同", "参看", "另见")):
            reading = SEE_READING.match(content)
            if reading and looks_like_reading(reading.group("reading")):
                parsed.references.append(
                    Reference(
                        sense_number,
                        "",
                        None,
                        "see_also",
                        None,
                        content,
                        reading.group("reading"),
                    )
                )
            else:
                parsed.issues.append(("unparsed-reference", content, sense_number))
    note_parts = MARKER.split(annotation)
    default = parsed.senses[0].number if len(parsed.senses) == 1 else None
    # Unmarked notes may contain a clearly introduced reference after the
    # first sentence (for example 借用字。义⑥也说“押矺”).
    split_notes = [("", note_parts[0])] + list(zip(note_parts[1::2], note_parts[2::2]))
    for mark, fragment in split_notes:
        parsed_count = 0
        for sentence in re.split(r"(?<=[。！？；])", fragment):
            sentence = sentence.strip()
            if not sentence:
                continue
            if mark == "▲":
                for match in ALTERNATE_READING.finditer(sentence):
                    parsed.readings.append(
                        Reading(
                            match.group("reading"),
                            match.group("region"),
                            number(match.group("sense")) or default,
                            match.group(),
                        )
                    )
                    parsed_count += 1
                continue
            match = RELATION.match(sentence)
            if match:
                parsed.references.append(make_reference(match, default, mark))
                parsed_count += 1
            elif mark == "●":
                reading = SEE_READING.match(sentence)
                if reading and looks_like_reading(reading.group("reading")):
                    parsed.references.append(
                        Reference(
                            default,
                            "",
                            None,
                            "see_also",
                            None,
                            sentence,
                            reading.group("reading"),
                        )
                    )
                    parsed_count += 1
        if mark and not parsed_count:
            parsed.issues.append(("unparsed-marker", mark + fragment.strip(), default))
    return parsed


def looks_like_reading(value):
    return bool(re.search(r"[0-9]", value) and not re.search(r"[\u3400-\u9fff]", value))


def make_reference(match, default_number, mark=""):
    data = match.groupdict()
    writing = data["quoted"] or data["bracketed"]
    target_number = number(data["target"])
    embedded_number = TARGET_NUMBER.search(writing)
    if embedded_number:
        target_number = target_number or number(embedded_number.group("number"))
        writing = writing[: embedded_number.start()]
    relation = {
        "义同": "same_meaning",
        "同": "same_meaning",
        "参看": "see_also",
        "另见": "see_also",
    }.get(data["type"], "regional" if mark == "■" or data["region"] else "alternative")
    return Reference(
        number(data["source"]) or default_number,
        writing.strip(),
        target_number,
        relation,
        data["region"],
        match.group(),
    )


def parse_source_definition(source, text, note=""):
    if source in (LITERARY, UNKNOWN):
        return ParsedDefinition(senses=[ParsedSense(1, text.strip(), usage_note=note)])
    return parse_definition(text, source=source)


def reviewed_sections(text, senses):
    """Validate existing editorial splits of a numbered transcription.

    This is a read-time check, not a new import grammar. Never reinterpret a
    section by itself: every heading, gloss and example must line up in order.
    """
    if not 2 <= len(senses) <= len(CIRCLED) or "②" not in text:
        return {}
    prefix, *parts = re.split(rf"[{CIRCLED}]", text.strip())
    if (
        prefix not in ("", "量词。", "副词，")
        or len(parts) != len(senses)
        or "".join(re.findall(rf"[{CIRCLED}]", text)) != CIRCLED[: len(parts)]
    ):
        return {}
    result = {}
    seen = set()
    for i, part in enumerate(parts, 1):
        sense = senses.get(i)
        if not sense or sense.status != "reviewed":
            return {}
        gloss, *tail = re.split("[：△]", part, maxsplit=1)
        # This fallback certifies the printed full-width heading separator
        # only. An ASCII colon in a potential gloss must not be accepted as
        # prose and expose the following example as the source excerpt.
        if ":" in gloss:
            return {}
        original = prefix + CIRCLED[0] + gloss if prefix and i == 1 else gloss
        if i == 1:
            gloss = prefix + gloss
        # Retain the original excerpt separately, allowing only doubled
        # stops or separator punctuation at a printed heading.
        gloss = gloss.strip()
        if gloss.startswith(("。", "，")):
            gloss = gloss[1:]
        if gloss.endswith("。。"):
            gloss = gloss[:-1]
        examples = [s.strip() for s in tail[0].split("|")] if tail else []
        if (
            not gloss
            or gloss != sense.gloss
            or gloss in seen
            or examples != sense.examples
            or any("～" not in s for s in examples)
        ):
            return {}
        seen.add(gloss)
        result[i] = original.strip()
    return result
