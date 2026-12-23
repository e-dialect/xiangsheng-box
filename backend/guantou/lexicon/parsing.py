"""Parse layout conventions without modifying the source snapshot."""

import re
from dataclasses import dataclass, field

from .sources import LITERARY, UNKNOWN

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


def definition_sections(body):
    # The numbered run must begin with ①. Other circled numerals can be
    # references embedded in unnumbered prose, and skipped labels are flagged.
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


def parse_definition(text):
    body, separator, annotation = text.strip().partition("‖")
    # Some editions append marked notes directly without a double bar.
    first_marker = MARKER.search(body)
    if first_marker:
        remainder = body[first_marker.start() :]
        body = body[: first_marker.start()]
        annotation = remainder + (separator + annotation if separator else "")
    parsed = ParsedDefinition(notes=annotation)
    sections, dangling = definition_sections(body.strip())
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
    return parse_definition(text)
