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
from guantou.models import EntryWriting, PronunciationVariant
from utils.exceptions.types.not_found import NotFoundException

from .models import SourceRecord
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
    names = (dialect_data(dialect) or {}).get("path_names") or []
    if "莆仙话" in names:
        names = names[names.index("莆仙话") + 1 :]
        if not names:
            names = ["莆仙话"]
        if len(names) == 1:
            names.append("未分类")
    return " · ".join(names)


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
    sense = public_object(
        with_expression_details(rows, scope, "entry").order_by("sense_number", "id")
    )
    entry = sense.entry
    variant = next(
        (row for row in entry.lexicon_pronunciations if row.pk == reading), None
    )
    if reading and not variant:
        raise NotFoundException()
    sources = entry.lexicon_sources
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
