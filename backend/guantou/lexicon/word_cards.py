"""Share a single public, station-scoped reading as an illustrated word card."""

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import re
import struct
import unicodedata

from django.db.models import Case, Value, When
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_safe
from PIL import Image, ImageDraw, ImageFont

from config.public_materials import material_path
from guantou.models import EntrySense, EntryWriting, PronunciationVariant
from guantou.reading_scope import reading_caption
from utils.exceptions.types.not_found import NotFoundException

from .models import SourceRecord
from .parsing import ALTERNATE_READING, number, parse_definition
from .presentation import public_evidenced_gloss
from .queries import public_concepts, public_expression_links, with_expression_details
from .reader import current_writings
from .sources import DICTIONARY, JMCH, LEGACY
from .views import dialect_data, public_object, station_scope
from .written_forms import identifier, matching_senses

PLAN = re.compile(r"[abcdeghiklmnoprstuwyz]+ⁿ?[1-7]", re.I)
HAN = re.compile(
    r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    r"\U00020000-\U0002ee5f\U0002f800-\U0002fa1f\U00030000-\U000323af]+"
)
ACCENT = "#146547"
INK = "#152f26"
SUBTLE = "#435d52"
PAPER = "#fbfaf4"
TINT = "#e2efe6"


@dataclass(frozen=True)
class Card:
    brand: str
    location: str
    headword: str
    plan: tuple[str, ...]
    gloss: str
    kind: str
    unpaired: bool = False


def plan_for(writing, spelling):
    """Neither a contour nor an unaligned syllable is an individual base tone."""
    if not HAN.fullmatch(writing):
        return ()
    compact = "".join(spelling.split())
    matches = tuple(PLAN.findall(compact))
    if "".join(matches) == compact and len(matches) == len(writing):
        return matches
    return ()


def location(dialect):
    if caption := reading_caption(dialect):
        return caption
    names = (dialect_data(dialect) or {}).get("path_names") or []
    if "莆仙话" in names:
        names = names[names.index("莆仙话") + 1 :]
        if not names:
            return ""
    return " · ".join(label for label in names if label and label != "未分类")


REGIONAL_NOTES = {
    "〔莆〕": "莆田",
    "〔莆田〕": "莆田",
    "〔仙〕": "仙游",
    "〔仙游〕": "仙游",
    "〔山里〕": "山里",
    "〔新县〕": "新县",
    "〔游洋〕": "游洋",
}


def spelling(value):
    if not isinstance(value, str) or not value.strip():
        return ()
    return tuple(
        re.split(r"[\s-]+", unicodedata.normalize("NFC", value.strip()).lower())
    )


def example_readings(sense, writing, variants):
    """Only a headword-initial example with the full, toned spelling is evidence."""
    if not isinstance(sense.examples, list) or not HAN.fullmatch(writing):
        return None
    possible = None
    for example in sense.examples:
        if not isinstance(example, dict):
            continue
        text = example.get("content") or example.get("text") or example.get("writing")
        if not isinstance(text, str) or not text.strip().startswith(writing):
            continue
        for field in (
            "base_romanization",
            "plan_romanization",
            "romanization",
            "pinyin",
        ):
            prefix = spelling(example.get(field))[: len(writing)]
            if len(prefix) != len(writing) or not all(
                part[-1:].isdigit() and any(c.isalpha() for c in part)
                for part in prefix
            ):
                continue
            matching = {
                row.pk
                for row in variants
                if prefix
                in (spelling(row.base_romanization), spelling(row.plan_romanization))
            }
            if matching:
                possible = matching if possible is None else possible & matching
    return possible


def sense_rank(sense, writing, variant, variants, shared, sources):
    # A usage restriction can exclude a reading, but does not by itself
    # establish a positive association between a gloss and one of several sounds.
    reviewed = sense.status == EntrySense.Status.REVIEWED
    note = sense.usage_note.strip() if reviewed else ""
    if branch := REGIONAL_NOTES.get(note):
        path = variant.dialect.qualified_code.split(".")
        if "莆仙" not in path or branch not in path:
            return 0
    mark = re.match(r"^\s*(?:【([文白])读?】|\[([文白])读?\])", sense.gloss)
    if mark:
        register = "literary" if (mark[1] or mark[2]) == "文" else "colloquial"
        if variant.reading_type not in ("general", register):
            return 0

    matches = example_readings(sense, writing, variants) if reviewed else None
    if matches is not None and variant.pk not in matches:
        return 0
    alternate = ALTERNATE_READING.fullmatch(variant.usage_note.strip())
    if alternate and alternate["sense"]:
        # Require the exact published numbered note and its unchanged sense.
        if (
            number(alternate["sense"]) != sense.sense_number
            or alternate["reading"] != variant.surface_romanization
        ):
            return 0
        if region := alternate["region"]:
            place = REGIONAL_NOTES.get(f"〔{region}〕")
            if place not in variant.dialect.qualified_code.split("."):
                return 0
        for record in sources:
            if record.edition.source != DICTIONARY:
                continue
            parsed = parse_definition(
                record.evidence.original_gloss or "", source=DICTIONARY
            )
            if any(
                item.number == sense.sense_number and item.gloss == sense.gloss
                for item in parsed.senses
            ) and any(
                item.sense_number == sense.sense_number and item.text == alternate[0]
                for item in parsed.readings
            ):
                claims = record.evidence.claim_links.exclude(relation_type="disputes")
                if (
                    claims.filter(pronunciation_variant=variant).exists()
                    and claims.filter(sense=sense).exists()
                ):
                    return 2
        return 0
    if matches is not None:
        return 2 if len(matches) == 1 else 0
    return int(len(variants) == 1 or (shared and (not note or note in REGIONAL_NOTES)))


def choose_sense(senses, writing, variant, sources):
    if not variant:
        return senses[0], True
    variants = senses[0].entry.lexicon_pronunciations
    shared = len({row.dialect_id for row in variants}) == len(variants) and all(
        row.reading_type == variant.reading_type
        and row.status != PronunciationVariant.Status.DISPUTED
        for row in variants
    )
    # Stay inside the already-authorized sense/concept scope. Never fall back
    # from a requested meaning to a different one on a polyphonic entry.
    chosen, best = senses[0], 0
    for sense in senses:
        rank = sense_rank(sense, writing, variant, variants, shared, sources)
        if rank > best:
            chosen, best = sense, rank
        if best == 2:
            break
    return chosen, bool(best)


def load_card(request, entry_id, reading, concept_id, sense_id=None):
    scope = station_scope(request)
    primary = EntryWriting.RelationType.PRIMARY
    writing = (
        current_writings()
        .filter(entry_id=entry_id)
        .order_by(
            Case(When(relation_type=primary, then=Value(0)), default=Value(1)), "id"
        )
        .values_list("writing__text", flat=True)
        .first()
    )
    if not writing:
        raise NotFoundException()
    rows = matching_senses(scope, writing).filter(entry_id=entry_id)
    if sense_id:
        # Resolve an explicit sense inside the selected public record. A stale
        # or foreign sense must never silently fall back to the first gloss.
        rows = rows.filter(pk=sense_id)
    if concept_id:
        public_object(public_concepts(scope), pk=concept_id)
        links = public_expression_links(scope).filter(concept_id=concept_id)
        rows = rows.filter(pk__in=links.values("sense_id"))
    rows = with_expression_details(rows, scope, "entry").order_by("sense_number", "id")
    senses = list(rows if reading else rows[:1])
    if not senses:
        raise NotFoundException()
    entry = senses[0].entry
    variant = next(
        (row for row in entry.lexicon_pronunciations if row.pk == reading), None
    )
    if reading and not variant:
        raise NotFoundException()
    sources = entry.lexicon_sources
    sense, paired = choose_sense(senses, writing, variant, sources)
    gloss = public_evidenced_gloss(
        sense.gloss, sources, sense_number=sense.sense_number
    )
    if any(row.edition.source in {DICTIONARY, JMCH, LEGACY} for row in sources):
        gloss = gloss.split("△", 1)[0].strip()
        stem, colon, examples = gloss.partition("：")
        if colon and stem.strip() and ("～" in examples or "|" in examples):
            gloss = stem
        gloss = gloss.rstrip("|").lstrip("①").strip()
    if sources and all(row.kind == SourceRecord.Kind.READING for row in sources):
        gloss = "单字读音"
        paired = True
    elif not paired and not sense_id:
        gloss = ""
    region = variant.dialect if variant else entry.usage_dialect
    labels = []
    if variant:
        if variant.reading_type != PronunciationVariant.ReadingType.GENERAL:
            labels.append(variant.get_reading_type_display())
        if variant.status == PronunciationVariant.Status.DISPUTED:
            labels.append("有分歧")
    return Card(
        "兴化语记" if getattr(request, "station_key", "") == "pxm" else "乡声集盒",
        location(region),
        writing,
        plan_for(writing, variant.plan_romanization) if variant else (),
        gloss,
        " · ".join(labels),
        unpaired=bool(gloss and not paired),
    )


FALLBACK_MATERIAL_NAMES = ("wordcard.ttf", "rare-han.ttf", "box-rare-han.ttf")
FALLBACK_FONT_ENV = "BOX_WORDCARD_FALLBACK_FONTS"
FONT_EXTENSIONS = (".ttf", ".ttc", ".otf")
SYSTEM_FALLBACK_FONTS = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-microhei/wqy-microhei.ttc",
    "/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    *(
        (str(Path(os.environ["WINDIR"]) / "Fonts" / "msyh.ttc"),)
        if os.name == "nt" and os.environ.get("WINDIR")
        else ()
    ),
)


@dataclass(frozen=True)
class FontCoverage:
    path: str
    ranges: tuple[tuple[int, int], ...]
    starts: tuple[int, ...]

    def covers(self, char):
        code = ord(char)
        index = bisect_right(self.starts, code) - 1
        return index >= 0 and self.ranges[index][0] <= code <= self.ranges[index][1]


def _merge_ranges(ranges):
    if not ranges:
        return ()
    ordered = sorted(ranges)
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _intersect_ranges(left, right):
    result = []
    i = j = 0
    while i < len(left) and j < len(right):
        start = max(left[i][0], right[j][0])
        end = min(left[i][1], right[j][1])
        if start <= end:
            result.append((start, end))
        if left[i][1] < right[j][1]:
            i += 1
        else:
            j += 1
    return tuple(result)


def _parse_cmap_format4(data, offset):
    if offset + 14 > len(data):
        return []
    fmt, length, _lang, seg_count_x2 = struct.unpack_from(">HHHH", data, offset)
    if fmt != 4 or length < 16 or offset + length > len(data):
        return []
    seg_count = seg_count_x2 // 2
    header_end = offset + 16 + seg_count * 8
    if header_end > offset + length:
        return []
    end_codes = struct.unpack_from(f">{seg_count}H", data, offset + 14)
    start_codes = struct.unpack_from(
        f">{seg_count}H", data, offset + 16 + seg_count * 2
    )
    id_deltas = struct.unpack_from(f">{seg_count}h", data, offset + 16 + seg_count * 4)
    range_offsets_pos = offset + 16 + seg_count * 6
    id_range_offsets = struct.unpack_from(f">{seg_count}H", data, range_offsets_pos)
    ranges = []
    for i in range(seg_count):
        start, end = start_codes[i], end_codes[i]
        if start == 0xFFFF and end == 0xFFFF:
            break
        if start > end:
            continue
        delta = id_deltas[i]
        range_offset = id_range_offsets[i]
        if range_offset == 0:
            zero_cp = (-delta) & 0xFFFF
            if start <= zero_cp <= end:
                if start < zero_cp:
                    ranges.append((start, zero_cp - 1))
                if zero_cp < end:
                    ranges.append((zero_cp + 1, end))
            else:
                ranges.append((start, end))
        else:
            entry_pos = range_offsets_pos + i * 2
            run_start = None
            for cp in range(start, end + 1):
                glyph_pos = entry_pos + range_offset + (cp - start) * 2
                if glyph_pos + 2 > offset + length:
                    break
                raw_glyph = struct.unpack_from(">H", data, glyph_pos)[0]
                mapped = raw_glyph != 0 and ((raw_glyph + delta) & 0xFFFF) != 0
                if mapped and run_start is None:
                    run_start = cp
                elif not mapped and run_start is not None:
                    ranges.append((run_start, cp - 1))
                    run_start = None
            if run_start is not None:
                ranges.append((run_start, end))
    return ranges


def _parse_cmap_format12(data, offset):
    if offset + 16 > len(data):
        return []
    fmt, _reserved, length, _lang, num_groups = struct.unpack_from(
        ">HHIII", data, offset
    )
    if fmt != 12 or length < 16 or offset + length > len(data):
        return []
    groups_end = offset + 16 + num_groups * 12
    if groups_end > offset + length:
        return []
    ranges = []
    pos = offset + 16
    for _ in range(num_groups):
        start_cp, end_cp, start_gid = struct.unpack_from(">III", data, pos)
        pos += 12
        if start_cp > end_cp:
            continue
        if start_gid == 0:
            if start_cp < end_cp:
                ranges.append((start_cp + 1, end_cp))
        else:
            ranges.append((start_cp, end_cp))
    return ranges


def parse_cmap_ranges(data):
    """Extract sorted inclusive Unicode codepoint ranges from TTF/OTF/TTC bytes."""
    if len(data) < 12:
        return None
    if data[:4] == b"ttcf":
        num_fonts = struct.unpack_from(">I", data, 8)[0]
        if num_fonts < 1 or len(data) < 16:
            return None
        font_offset = struct.unpack_from(">I", data, 12)[0]
    else:
        font_offset = 0
    if font_offset + 12 > len(data):
        return None
    if data[font_offset : font_offset + 4] not in {
        b"\x00\x01\x00\x00",
        b"OTTO",
        b"true",
        b"typ1",
    }:
        return None
    num_tables = struct.unpack_from(">H", data, font_offset + 4)[0]
    records_pos = font_offset + 12
    if records_pos + num_tables * 16 > len(data):
        return None
    cmap_offset = cmap_length = None
    for i in range(num_tables):
        pos = records_pos + i * 16
        if data[pos : pos + 4] == b"cmap":
            cmap_offset, cmap_length = struct.unpack_from(">II", data, pos + 8)
            break
    if cmap_offset is None or cmap_offset + 4 > len(data):
        return None
    cmap_end = min(len(data), cmap_offset + cmap_length)
    _version, num_subtables = struct.unpack_from(">HH", data, cmap_offset)
    sub_pos = cmap_offset + 4
    if sub_pos + num_subtables * 8 > cmap_end:
        return None
    seen_offsets = set()
    ranges = []
    for i in range(num_subtables):
        platform_id, encoding_id, rel_offset = struct.unpack_from(
            ">HHI", data, sub_pos + i * 8
        )
        is_unicode = (platform_id == 0 and encoding_id in {0, 1, 2, 3, 4, 6}) or (
            platform_id == 3 and encoding_id in {1, 10}
        )
        if not is_unicode:
            continue
        sub_offset = cmap_offset + rel_offset
        if sub_offset in seen_offsets or sub_offset + 2 > cmap_end:
            continue
        seen_offsets.add(sub_offset)
        sub_fmt = struct.unpack_from(">H", data, sub_offset)[0]
        if sub_fmt == 4:
            ranges.extend(_parse_cmap_format4(data, sub_offset))
        elif sub_fmt == 12:
            ranges.extend(_parse_cmap_format12(data, sub_offset))
    return _merge_ranges(ranges)


@lru_cache(maxsize=32)
def _cached_cmap_ranges(path_str, _mtime_ns, _size):
    try:
        return parse_cmap_ranges(Path(path_str).read_bytes())
    except OSError:
        return None


@lru_cache(maxsize=8)
def _cached_codepoints_ranges(path_str, _mtime_ns, _size):
    try:
        raw = Path(path_str).read_text(encoding="utf-8")
    except OSError:
        return None
    points = []
    for token in raw.split():
        try:
            points.append((int(token, 16), int(token, 16)))
        except ValueError:
            continue
    return _merge_ranges(points)


def _file_stamp(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    if not path.is_file():
        return None
    return stat.st_mtime_ns, stat.st_size


def _candidate_font_paths():
    candidates = []
    wordcard_path = material_path("wordcard.ttf")
    for name in FALLBACK_MATERIAL_NAMES:
        path = material_path(name)
        if path is not None:
            candidates.append((path, path == wordcard_path))
    raw_env = os.environ.get(FALLBACK_FONT_ENV, "")
    for entry in raw_env.split(os.pathsep):
        cleaned = entry.strip()
        if cleaned and cleaned.lower().endswith(FONT_EXTENSIONS):
            candidates.append((Path(cleaned), False))
    for system_path in SYSTEM_FALLBACK_FONTS:
        candidates.append((Path(system_path), False))
    return candidates


def available_fonts():
    """Return the controlled fallback chain of readable local font files."""
    codepoints_path = material_path("codepoints.txt")
    cp_stamp = _file_stamp(codepoints_path) if codepoints_path is not None else None
    codepoints_ranges = (
        _cached_codepoints_ranges(str(codepoints_path), cp_stamp[0], cp_stamp[1])
        if cp_stamp is not None
        else None
    )
    chain = []
    seen = set()
    for path, is_primary in _candidate_font_paths():
        stamp = _file_stamp(path)
        if stamp is None:
            continue
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        cmap_ranges = _cached_cmap_ranges(resolved, stamp[0], stamp[1])
        if is_primary and codepoints_ranges is not None:
            ranges = (
                codepoints_ranges
                if cmap_ranges is None
                else _intersect_ranges(cmap_ranges, codepoints_ranges)
            )
        elif cmap_ranges is not None:
            ranges = cmap_ranges
        else:
            continue
        seen.add(resolved)
        chain.append(FontCoverage(resolved, ranges, tuple(r[0] for r in ranges)))
    return tuple(chain)


def is_filtered_char(char):
    code = ord(char)
    if unicodedata.category(char) in {"Cc", "Cf", "Cs", "Co"}:
        return True
    return 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF


def pick_font_path(char, font_chain):
    for spec in font_chain:
        if spec.covers(char):
            return spec.path
    return None


def pick_latin_font_path(font_chain):
    for spec in font_chain:
        if spec.covers("a") and spec.covers("1"):
            return spec.path
    return font_chain[0].path


def readable(text, font_chain=None):
    chain = available_fonts() if font_chain is None else font_chain
    compact = unicodedata.normalize("NFC", " ".join(str(text or "").split()))
    if not compact:
        return ""
    output = []
    for char in compact:
        if is_filtered_char(char):
            continue
        if char == " ":
            output.append(char)
        elif not chain or pick_font_path(char, chain) is not None:
            output.append(char)
        else:
            output.append("□")
    return "".join(output).strip()


@lru_cache(maxsize=64)
def _load_font(path, size):
    return ImageFont.truetype(path, size)


def font(size, path=None):
    if path is None:
        chain = available_fonts()
        path = chain[0].path if chain else str(material_path("wordcard.ttf"))
    return _load_font(path, size)


def split_font_runs(text, font_chain):
    """Group adjacent characters that share the same fallback font."""
    runs = []
    for char in text:
        if char == " ":
            path = runs[-1][0] if runs and not runs[-1][2] else font_chain[0].path
            missing = False
        else:
            resolved = pick_font_path(char, font_chain)
            if resolved is not None:
                path, missing = resolved, False
            else:
                path, missing = font_chain[0].path, True
        if runs and not missing and not runs[-1][2] and runs[-1][0] == path:
            prev_path, prev_text, _ = runs[-1]
            runs[-1] = (prev_path, prev_text + char, False)
        else:
            runs.append((path, char, missing))
    return runs


def _run_width(path, text, size, missing):
    if missing:
        return size * 0.72 * len(text)
    return _load_font(path, size).getlength(text)


def measure_runs(runs, size):
    return sum(_run_width(path, text, size, missing) for path, text, missing in runs)


def abridge_runs(text, font_chain, size, width):
    if measure_runs(split_font_runs(text, font_chain), size) <= width:
        return text
    start, stop = 0, len(text)
    while start < stop:
        mid = (start + stop + 1) // 2
        candidate = text[:mid] + "…"
        if measure_runs(split_font_runs(candidate, font_chain), size) > width:
            stop = mid - 1
        else:
            start = mid
    return text[:start].rstrip() + "…"


def draw_runs(draw, position, text, font_chain, size, anchor, fill):
    runs = split_font_runs(text, font_chain)
    total = measure_runs(runs, size)
    x, y = position
    if anchor[0] == "m":
        x -= total / 2
    elif anchor[0] == "r":
        x -= total
    for path, segment, missing in runs:
        width = _run_width(path, segment, size, missing)
        if missing:
            pad = max(2, round(size * 0.08))
            half = max(3, round(size * 0.34))
            draw.rectangle(
                (
                    round(x + pad),
                    round(y - half),
                    round(x + width - pad),
                    round(y + half),
                ),
                outline=fill,
                width=max(2, size // 24),
            )
        else:
            draw.text(
                (x, y), segment, font=_load_font(path, size), anchor="lm", fill=fill
            )
        x += width


def draw_writing(draw, card, font_chain):
    writing = readable(card.headword, font_chain)
    if not writing:
        raise NotFoundException()
    count = len(writing)
    paired = bool(card.plan and count <= 10 and len(card.plan) == count)
    hsize = min(216, int(775 / min(count, 11)))
    if not paired:
        fitted = abridge_runs(writing, font_chain, hsize, 856)
        draw_runs(draw, (500, 365), fitted, font_chain, hsize, anchor="mm", fill=INK)
        return
    # Use the same optical centre for a character and its syllable.
    space = min(290, 892 / count)
    latin_path = pick_latin_font_path(font_chain)
    latin = _load_font(latin_path, min(56, round(hsize * 0.35)))
    longest = max(latin.getlength(value) for value in card.plan)
    if longest > space * 0.94:
        latin = _load_font(
            latin_path, max(12, int(latin.size * space * 0.94 / longest))
        )
    for index, (char, syllable) in enumerate(zip(writing, card.plan)):
        x = round(500 + space * (index - (count - 1) / 2))
        draw.text((x, 344 - hsize // 2), syllable, font=latin, anchor="mm", fill=ACCENT)
        draw_runs(draw, (x, 411), char, font_chain, hsize, anchor="mm", fill=INK)


def draw_gloss(draw, text, font_chain):
    text = readable(text[:130], font_chain)
    if not text:
        return
    size = 48 if len(text) < 18 else 40
    if measure_runs(split_font_runs(text, font_chain), size) <= 838:
        draw_runs(draw, (500, 657), text, font_chain, size, anchor="mm", fill=INK)
        return
    first = abridge_runs(text, font_chain, size, 838)[:-1]
    if len(first) < len(text) and text[len(first)] in "，。！、？）》”：；":
        first = first[:-1]
    second = abridge_runs(text[len(first) :].strip(), font_chain, size, 838)
    for line, y in ((first, 626), (second, 686)):
        draw_runs(draw, (500, y), line, font_chain, size, anchor="mm", fill=INK)


def render_card(card, font_chain=None):
    chain = available_fonts() if font_chain is None else font_chain
    if not chain:
        raise RuntimeError("No usable word card font available")
    if not readable(card.headword, chain):
        raise NotFoundException()
    image = Image.new("RGB", (1000, 800), PAPER)
    draw = ImageDraw.Draw(image)
    small_size = 36
    label = " · ".join(
        filter(None, [readable(card.location, chain), readable(card.kind, chain)])
    )
    if label:
        title = abridge_runs(label, chain, small_size, 575)
        title_width = measure_runs(split_font_runs(title, chain), small_size)
        draw.rounded_rectangle((54, 52, 104 + round(title_width), 126), 37, fill=TINT)
        draw_runs(draw, (79, 86), title, chain, small_size, anchor="lm", fill=ACCENT)
    # The four strokes echo a small sound wave beside the product name.
    for index, height in enumerate([16, 34, 46, 24]):
        x = 731 + 13 * index
        draw.rounded_rectangle(
            (x, 90 - height // 2, x + 7, 90 + height // 2), 4, fill=ACCENT
        )
    draw_runs(
        draw,
        (941, 86),
        readable(card.brand, chain),
        chain,
        small_size,
        anchor="rm",
        fill=ACCENT,
    )
    draw_writing(draw, card, chain)
    draw.line((80, 561, 920, 561), fill="#d3e1d5", width=2)
    draw.rounded_rectangle((466, 558, 534, 564), 3, fill=ACCENT)
    draw_gloss(draw, card.gloss, chain)
    if card.unpaired:
        draw_runs(
            draw,
            (500, 751),
            readable("疑 · 音义对应待核", chain),
            chain,
            small_size,
            anchor="mm",
            fill=SUBTLE,
        )
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


@require_safe
def word_card(request):
    # Do not allow caller-provided text, links, media paths or drawing parameters.
    try:
        if any(
            key not in {"entry_id", "reading", "concept_id", "sense_id"}
            or len(values) != 1
            for key, values in request.GET.lists()
        ):
            raise ValueError
        entry_id = identifier(request, "entry_id")
        if not entry_id:
            raise ValueError
        reading = identifier(request, "reading")
        concept = identifier(request, "concept_id")
        sense = identifier(request, "sense_id")
    except ValueError:
        return JsonResponse({"detail": "请指定公开词条和读音"}, status=400)
    card = load_card(request, entry_id, reading, concept, sense)
    font_chain = available_fonts()
    if not font_chain:
        return JsonResponse({"detail": "词卡图片暂不可用"}, status=503)
    response = HttpResponse(render_card(card, font_chain), content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
