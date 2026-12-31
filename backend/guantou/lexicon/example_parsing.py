"""Dictionary-specific syntax belongs here, before indexing and presentation."""

import re

from .dictionary_example_lists import (
    EXTENDED_USAGE,
    split_dictionary_item,
    split_marked_list,
)
from .parsing import HAN_EXAMPLE, RELATION, SCOPE, definition_sections
from .presentation import book_body
from .sources import DICTIONARY, JMCH, LEGACY

FINAL_PARENS = re.compile(r"^(.*?)(?:（([^（）]+)）|\(([^()]+)\))([。！？.!?；;]*)$")
NON_TRANSLATION = ("喻", "音", "读作", "字", "又读", "按", "参见", "《")


def inline_example_field(text, source):
    """Return a demonstrable example tail without rewriting the stored gloss."""
    if source in (JMCH, LEGACY):
        stem, sep, value = text.rpartition("，如")
        if (
            stem
            and sep
            and "～" not in stem
            and "|" in value
            and all(
                re.fullmatch(r"[\u3400-\u9fff]{1,6}～。?", item)
                for item in value.split("|")
            )
        ):
            return stem, value
    if source == DICTIONARY:
        ref = RELATION.match(text)
        if ref and ref["type"] == "义同":
            parts = HAN_EXAMPLE.split(text, maxsplit=1)
            if (
                len(parts) == 2
                and "。" not in parts[0]
                and re.fullmatch(
                    r"[\u3400-\u9fff]*～[\u3400-\u9fff]*(?:（[^（）]+）)?。?", parts[1]
                )
            ):
                return tuple(parts)
        # Plain gloss with a short trailing usage. Exclude name definitions,
        # numeric ranges, citations, secondary headers and embedded punctuation.
        match = re.fullmatch(
            r"([\u3400-\u9fff]+(?:；[\u3400-\u9fff]+)*)[；，]([\u3400-\u9fff]*～[\u3400-\u9fff]*。)",
            text,
        )
        if (
            match
            and len(match[2]) >= 3
            and not match[2].endswith(
                ("谓～。", "称～。", "叫～。", "曰～。", "作～。")
            )
        ):
            return match.groups()
    return None


def book_fragments(value):
    # Some transcriptions lack a closing parenthesis before a double
    # separator. Preserve the damaged original, never supply a translation.
    left, sep, right = value.partition("|△")
    if (
        sep
        and "～" in left
        and "～" in right
        and "|" not in right
        and left.count("（") == left.count("）") + 1
        and right.count("（") == right.count("）")
        and left.count("(") == left.count(")")
        and right.count("(") == right.count(")")
    ):
        yield from example_fragments(left)
        yield from example_fragments(right)
    else:
        yield from example_fragments(value)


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


def split_translation(raw, *, printed=False):
    if printed:
        extended = EXTENDED_USAGE.fullmatch(raw)
        if extended:
            return extended[2], None, extended[1]
        # Keep the complete damaged fragment in SourceExample. Separate an
        # explicitly labelled note or doubled opening bracket, without
        # classifying an incomplete annotation as a translation.
        damaged = re.fullmatch(
            r"([^（）|△]*～[^（）|△]*)（(?:（([^（）|△]+)）|(歇后语，[^（）|△]+))", raw
        )
        if damaged:
            return damaged[1], None, damaged[2] or damaged[3]
    match = FINAL_PARENS.fullmatch(raw)
    if match is None or not match[1].strip():
        return raw, None, None
    translation = match[2] or match[3]
    if translation.startswith(NON_TRANSLATION):
        return match[1].strip() + match[4], None, translation
    return match[1].strip() + match[4], translation, None


def printed_parts(text, source):
    fragments = list(book_fragments(text))
    if source not in (DICTIONARY, JMCH, LEGACY):
        return fragments
    if source == DICTIONARY:
        fragments = [
            part for fragment in fragments for part in split_dictionary_item(fragment)
        ]
    return [
        item
        for fragment in fragments
        for item in split_marked_list(fragment, comprehensive=source == DICTIONARY)
    ]


def covered_projections(examples, source, shown):
    """Only suppress a stored list backed by this printed sense in full."""
    if source not in (DICTIONARY, JMCH, LEGACY) or len(shown) < 2:
        return set()
    covered = set()
    for example in examples:
        # parse_definition strips the final stop, but some printed list
        # grammars require it. Compare against the actual rendered fragments.
        for candidate in (example, example + "。"):
            parts = printed_parts(candidate, source)
            if len(parts) > 1 and all(part in shown for part in parts):
                covered.add(example)
                break
    return covered


def documented_examples(record, *, legacy_slots=False):
    original = record.evidence.original_gloss or record.evidence.original_text
    if record.edition.source not in {DICTIONARY, JMCH, LEGACY}:
        return {}
    body = book_body(original)
    output = {}
    for number, section in definition_sections(
        body.strip(), source=record.edition.source
    )[0]:
        location = SCOPE.match(section)
        if location:
            section = section[location.end() :].strip()
        inline = inline_example_field(section, record.edition.source)
        fields = HAN_EXAMPLE.split(section, maxsplit=1)
        if inline:
            examples = inline[1]
        elif RELATION.match(section):
            continue
        elif len(fields) > 1:
            examples = fields[1]
        elif "△" in section:
            examples = section.partition("△")[2]
        else:
            continue
        # A v1 slot precedes any splitting of a printed list. Its position
        # cannot be used to index the flattened v2 fragments.
        output[number] = (
            list(example_fragments(examples))
            if legacy_slots
            else printed_parts(examples, record.edition.source)
        )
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
