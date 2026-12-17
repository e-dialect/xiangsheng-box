"""Share a single public, station-scoped reading as an illustrated word card."""

from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
import re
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
            parsed = parse_definition(record.evidence.original_gloss or "")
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


@lru_cache(maxsize=1)
def characters():
    return frozenset(
        chr(int(code, 16))
        for code in material_path("codepoints.txt").read_text().split()
    )


def readable(text):
    compact = unicodedata.normalize("NFC", " ".join(text.split()))
    for i, char in enumerate(compact):
        if char not in characters():
            return compact[:i].rstrip() + "…" if i else ""
    return compact


def font(size):
    return ImageFont.truetype(str(material_path("wordcard.ttf")), size)


def abridge(text, face, width):
    if face.getlength(text) <= width:
        return text
    start, stop = 0, len(text)
    while start < stop:
        mid = (start + stop + 1) // 2
        if face.getlength(text[:mid] + "…") > width:
            stop = mid - 1
        else:
            start = mid
    return text[:start].rstrip() + "…"


def draw_writing(draw, card):
    writing = readable(card.headword)
    if not writing:
        raise NotFoundException()
    count = len(writing)
    paired = card.plan and count <= 10 and writing == card.headword
    hsize = min(216, int(775 / min(count, 11)))
    han = font(hsize)
    if not paired:
        draw.text(
            (500, 365), abridge(writing, han, 856), font=han, anchor="mm", fill=INK
        )
        return
    # Use the same optical centre for a character and its syllable.
    space = min(290, 892 / count)
    latin = font(min(56, round(hsize * 0.35)))
    longest = max(latin.getlength(value) for value in card.plan)
    if longest > space * 0.94:
        latin = font(int(latin.size * space * 0.94 / longest))
    for index, (char, syllable) in enumerate(zip(writing, card.plan)):
        x = round(500 + space * (index - (count - 1) / 2))
        draw.text((x, 344 - hsize // 2), syllable, font=latin, anchor="mm", fill=ACCENT)
        draw.text((x, 411), char, font=han, anchor="mm", fill=INK)


def draw_gloss(draw, text):
    text = readable(text[:130])
    if not text:
        return
    face = font(48 if len(text) < 18 else 40)
    if face.getlength(text) <= 838:
        draw.text((500, 657), text, font=face, anchor="mm", fill=INK)
        return
    first = abridge(text, face, 838)[:-1]
    if text[len(first)] in "，。！、？）》”：；":
        first = first[:-1]
    second = abridge(text[len(first) :].strip(), face, 838)
    for line, y in ((first, 626), (second, 686)):
        draw.text((500, y), line, font=face, anchor="mm", fill=INK)


def render_card(card):
    image = Image.new("RGB", (1000, 800), PAPER)
    draw = ImageDraw.Draw(image)
    small = font(36)
    label = " · ".join(filter(None, [readable(card.location), readable(card.kind)]))
    if label:
        title = abridge(label, small, 575)
        draw.rounded_rectangle(
            (54, 52, 104 + round(small.getlength(title)), 126), 37, fill=TINT
        )
        draw.text((79, 86), title, font=small, anchor="lm", fill=ACCENT)
    # The four strokes echo a small sound wave beside the product name.
    for index, height in enumerate([16, 34, 46, 24]):
        x = 731 + 13 * index
        draw.rounded_rectangle(
            (x, 90 - height // 2, x + 7, 90 + height // 2), 4, fill=ACCENT
        )
    draw.text((941, 86), card.brand, font=small, anchor="rm", fill=ACCENT)
    draw_writing(draw, card)
    draw.line((80, 561, 920, 561), fill="#d3e1d5", width=2)
    draw.rounded_rectangle((466, 558, 534, 564), 3, fill=ACCENT)
    draw_gloss(draw, card.gloss)
    if card.unpaired:
        draw.text((500, 751), "疑 · 音义对应待核", font=small, anchor="mm", fill=SUBTLE)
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
    assets = (material_path("wordcard.ttf"), material_path("codepoints.txt"))
    if any(path is None or not path.is_file() for path in assets):
        return JsonResponse({"detail": "词卡图片暂不可用"}, status=503)
    response = HttpResponse(render_card(card), content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
