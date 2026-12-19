#!/usr/bin/env python3
"""Scan public Puxian card text and build or verify its static TrueType font."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unicodedata

REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "backend/guantou/lexicon/wordcard_assets"
FAMILY = "Box Wordcard"
WEIGHT = 540
UI_TEXT = (
    "方言词卡 词义 释义 查看来源 来源 书证 录音 扫码查看 试听 查看用法"
    " 无书证 本地口音 词性 词条 词语 保存词卡 还没有书证 凭公开辞书条目"
    " 解释 会说的地方  中英混排，。；：、？！"
    "·（）《》「」〔〕—～…▲■◆●①②③④⑤⑥⑦⑧⑨⑩"
)
INPUTS = {
    "NotoSansSC.ttf": "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
    "PlangothicP1-Regular.ttf": "322a96735fd2ee13bb58337e338d891eda3c3a8231f866222e684c9a4b1b5833",
    "PlangothicP2-Regular.ttf": "33d6a17c587fcce54bab5d0aeeeacd0c632e0d2fd4754c89af401d859207d44c",
    "NotoSans.ttf": "bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d",
}


def characters(value):
    # The image renderer uses display text, not control markers or private use glyphs.
    return {
        ord(char)
        for char in unicodedata.normalize("NFC", value)
        if unicodedata.category(char) not in {"Cc", "Cf", "Co", "Cn", "Cs"}
        and not (0xFE00 <= ord(char) <= 0xFE0F or 0xE0100 <= ord(char) <= 0xE01EF)
    }


def scan(snapshot, samples):
    sys.path.insert(0, str(REPO / "backend/guantou"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    os.environ["ENV_FILE"] = os.devnull
    os.environ["SQLITE_PATH"] = (
        snapshot.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
    )

    import django

    django.setup()
    from django.db import connection
    from guantou.models import Dialect, EntryWriting, PronunciationVariant
    from lexicon.models import ConceptAlias
    from lexicon.queries import (
        public_concepts,
        public_entries,
        public_expression_links,
        public_senses,
    )
    from siteconfig.stations import root_for

    with connection.cursor() as cursor:
        cursor.execute("PRAGMA query_only=ON")
    scope = root_for("pxm").descendant_ids()
    entries = public_entries(scope)
    concepts = public_concepts(scope)
    rows = {
        "current_writing": EntryWriting.objects.filter(
            entry__in=entries, is_current=True
        )
        .exclude(status="rejected")
        .values_list("writing__text", flat=True),
        "public_gloss": public_senses(scope).values_list("gloss", flat=True),
        "preserved_linked_gloss": public_expression_links(scope)
        .filter(sense__status="draft", relation_type="exact")
        .values_list("sense__gloss", flat=True)
        .distinct(),
        "concept": concepts.values_list("label", flat=True),
        "alias": ConceptAlias.objects.filter(
            concept__in=concepts, public=True
        ).values_list("label", flat=True),
        "dialect": Dialect.objects.filter(pk__in=scope).values_list("code", flat=True),
        "plan": PronunciationVariant.objects.filter(
            entry__in=entries, dialect_id__in=scope
        )
        .exclude(status="rejected")
        .values_list("plan_romanization", flat=True),
    }
    wanted = {}
    for kind, queryset in rows.items():
        points = set()
        for text in queryset.iterator(chunk_size=5000):
            if text:
                points.update(characters(text))
        wanted[kind] = points
    wanted["ui"] = set(range(0x20, 0x7F)) | characters(UI_TEXT + " ".join(samples))
    return wanted


def outline_digests(font, wanted):
    from fontTools.pens.recordingPen import DecomposingRecordingPen

    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    expected = {}
    for code in wanted:
        glyph = cmap[code]
        pen = DecomposingRecordingPen(glyphs)
        glyphs[glyph].draw(pen)
        if glyph == ".notdef" or (not pen.value and not chr(code).isspace()):
            raise ValueError(f"Empty outline at U+{code:X}")
        expected[code] = sha256(repr(pen.value).encode()).digest()
    return expected


def crop(inputs, wanted, temp):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    coverage, expected, parts, notices = {}, {}, [], []
    for filename, fingerprint in INPUTS.items():
        path = inputs / filename
        if sha256(path.read_bytes()).hexdigest() != fingerprint:
            raise ValueError(f"Upstream SHA-256 mismatch for {filename}")
        with TTFont(path, recalcTimestamp=False) as font:
            notices.append(font["name"].getDebugName(0))
            keep = (wanted - expected.keys()) & font.getBestCmap().keys()
            coverage[filename] = len(keep)
            if not keep:
                continue
            options = subset.Options()
            options.hinting = False
            options.layout_features = []
            options.drop_tables.extend(
                ["BASE", "FFTM", "GDEF", "GPOS", "GSUB", "STAT", "prop", "vhea", "vmtx"]
            )
            cropper = subset.Subsetter(options=options)
            cropper.populate(unicodes=keep)
            cropper.subset(font)
            if "fvar" in font:
                axes = {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes}
                axes["wght"] = WEIGHT
                instantiateVariableFont(font, axes, inplace=True)
            partial = temp / filename
            font.save(partial)
            parts.append(str(partial))
        with TTFont(partial) as static_font:
            expected.update(outline_digests(static_font, keep))
    if missing := wanted - expected.keys():
        raise ValueError(
            "Uncovered card characters: "
            + " ".join(f"U+{c:X}" for c in sorted(missing))
        )
    return parts, expected, coverage, list(dict.fromkeys(notices))


def name_font(font, notices):
    table = font["name"]
    names = {
        0: "\n".join(notices),
        1: FAMILY,
        2: "Medium",
        3: "BoxWordcard-Medium-20261215",
        4: f"{FAMILY} Medium",
        5: "Version 1.000",
        6: "BoxWordcard-Medium",
        13: "SIL Open Font License, Version 1.1. See the accompanying license files.",
        14: "https://openfontlicense.org/",
    }
    table.names = [
        row
        for row in table.names
        if row.nameID not in names
        and row.nameID not in (16, 17, 18, 19, 20, 21, 22, 25)
    ]
    for name_id, value in names.items():
        table.setName(value, name_id, 3, 1, 0x0409)


def verify(path, wanted, samples, expected=None):
    from fontTools.ttLib import TTFont
    from PIL import Image, ImageDraw, ImageFont

    with TTFont(path) as font:
        mapping = set(font.getBestCmap())
        if (
            mapping != wanted
            or "fvar" in font
            or font["name"].getDebugName(1) != FAMILY
        ):
            raise ValueError("Output font identity or coverage changed")
        if expected is not None and outline_digests(font, wanted) != expected:
            raise ValueError("Merged font changed a source outline")
        for text in samples:
            difference = characters(text) - mapping
            if difference:
                raise ValueError(f"Missing required sample character in {text!r}")
    face = ImageFont.truetype(str(path), 40)
    for text in samples:
        image = Image.new("L", (780, 96), 0)
        ImageDraw.Draw(image).text(
            (12, 6), unicodedata.normalize("NFC", text), font=face, fill=255
        )
        if image.getbbox() is None:
            raise ValueError("Pillow could not render a required sample")


def build(inputs, wanted, output, samples):
    from fontTools.merge import Merger
    from fontTools.misc.timeTools import timestampSinceEpoch

    with TemporaryDirectory() as directory:
        temp = Path(directory)
        parts, expected, coverage, notices = crop(inputs, wanted, temp)
        path = temp / "wordcard.ttf"
        with Merger().merge(parts) as font:
            name_font(font, notices)
            stamp = timestampSinceEpoch(
                datetime(2026, 12, 15, tzinfo=timezone.utc).timestamp()
            )
            font["head"].created = font["head"].modified = stamp
            font["head"].fontRevision = 1.0
            font["OS/2"].usWeightClass = WEIGHT
            font.recalcTimestamp = False
            font.save(path)
        verify(path, wanted, samples, expected)
        data = path.read_bytes()
    output.write_bytes(data)
    print(
        json.dumps(
            {
                "codepoints": len(wanted),
                "source_coverage": coverage,
                "bytes": len(data),
                "sha256": sha256(data).hexdigest(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    scan_parser = modes.add_parser("scan")
    scan_parser.add_argument("snapshot", type=Path)
    scan_parser.add_argument(
        "--codepoints", type=Path, default=ASSETS / "codepoints.txt"
    )
    build_parser = modes.add_parser("build")
    build_parser.add_argument("sources", type=Path)
    check_parser = modes.add_parser("check")
    for sub in (build_parser, check_parser):
        sub.add_argument("--codepoints", type=Path, default=ASSETS / "codepoints.txt")
        sub.add_argument("--output", type=Path, default=ASSETS / "wordcard.ttf")
    for sub in (scan_parser, build_parser, check_parser):
        sub.add_argument("--samples", type=Path, required=True, help="Authorized UTF-8 render samples, one per line")
    args = parser.parse_args()
    samples = [line.strip() for line in args.samples.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not samples:
        parser.error("--samples must contain at least one nonempty line")

    if args.command == "scan":
        groups = scan(args.snapshot, samples)
        joined = sorted(set().union(*groups.values()))
        lines = [
            " ".join(f"{code:X}" for code in joined[begin : begin + 14])
            for begin in range(0, len(joined), 14)
        ]
        args.codepoints.write_text("\n".join(lines) + "\n", encoding="ascii")
        print(
            json.dumps(
                {
                    **{name: len(group) for name, group in groups.items()},
                    "union": len(joined),
                }
            )
        )
        return
    wanted = {
        int(code, 16) for code in args.codepoints.read_text(encoding="ascii").split()
    }
    if args.command == "build":
        build(args.sources, wanted, args.output, samples)
    else:
        verify(args.output, wanted, samples)
        print(f"{len(wanted)} character mappings and required Pillow samples verified")


if __name__ == "__main__":
    main()
