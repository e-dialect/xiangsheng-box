"""Dictionary-specific syntax belongs here, before indexing and presentation."""

import re

from .parsing import HAN_EXAMPLE, RELATION, SCOPE, definition_sections
from .presentation import book_body
from .sources import DICTIONARY, JMCH, LEGACY

FINAL_PARENS = re.compile(r"^(.*?)(?:（([^（）]+)）|\(([^()]+)\))([。！？.!?；;]*)$")
NON_TRANSLATION = ("喻", "音", "读作", "字", "又读", "按", "参见", "《")


def example_fragments(value):
    """The vertical bar and triangle delimit examples outside parentheses."""
    stack = []
    start = 0
    for index, char in enumerate(value):
        if char in "（(":
            stack.append("）" if char == "（" else ")")
        elif stack and char == stack[-1]:
            stack.pop()
        elif not stack and char in "|｜△":
            if value[start:index].strip():
                yield value[start:index].strip()
            start = index + 1
    if value[start:].strip():
        yield value[start:].strip()


def split_translation(raw):
    match = FINAL_PARENS.fullmatch(raw)
    if match is None or not match[1].strip():
        return raw, None, None
    translation = match[2] or match[3]
    if translation.startswith(NON_TRANSLATION):
        return match[1].strip() + match[4], None, translation
    return match[1].strip() + match[4], translation, None


def documented_examples(record):
    original = record.evidence.original_gloss or record.evidence.original_text
    if record.edition.source not in {DICTIONARY, JMCH, LEGACY}:
        return {}
    body = book_body(original)
    output = {}
    for number, section in definition_sections(body.strip())[0]:
        location = SCOPE.match(section)
        if location:
            section = section[location.end() :].strip()
        if RELATION.match(section):
            continue
        fields = HAN_EXAMPLE.split(section, maxsplit=1)
        if len(fields) > 1:
            examples = fields[1]
        elif "△" in section:
            examples = section.partition("△")[2]
        else:
            continue
        output[number] = list(example_fragments(examples))
    return output


def restore_headword(text, writing):
    if not writing:
        return text, ()
    pieces = []
    ranges = []
    previous = offset = 0
    for match in re.finditer(r"[～~]", text):
        prefix = text[previous : match.start()]
        pieces.extend((prefix, writing))
        offset += len(prefix)
        ranges.append((offset, offset + len(writing)))
        offset += len(writing)
        previous = match.end()
    pieces.append(text[previous:])
    return "".join(pieces), tuple(ranges)
