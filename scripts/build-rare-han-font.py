#!/usr/bin/env python3
"""Create the Box display fallback from pinned Open Font License inputs."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fontTools import subset
from fontTools.merge import Merger
from fontTools.misc.timeTools import timestampSinceEpoch
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ASSETS = (
    Path(__file__).resolve().parents[1] / "backend/guantou/guantou/static/guantou/fonts"
)
FAMILY = "Box Rare Han"
FILENAME = "box-rare-han-20261215.woff"
# Keep original releases outside the repository. See the README beside the font.
INPUTS = {
    "PlangothicP1-Regular.ttf": "322a96735fd2ee13bb58337e338d891eda3c3a8231f866222e684c9a4b1b5833",
    "PlangothicP2-Regular.ttf": "33d6a17c587fcce54bab5d0aeeeacd0c632e0d2fd4754c89af401d859207d44c",
    "NotoSansSC.ttf": "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
}


def extension_han(code):
    return (
        0x3400 <= code <= 0x4DBF
        or 0x20000 <= code <= 0x2A6DF
        or 0x2A700 <= code <= 0x2EE5F
        or 0x30000 <= code <= 0x3347F
    )


def outline_digest(font, code):
    glyphs = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyphs)
    glyphs[font.getBestCmap()[code]].draw(pen)
    if not pen.value:
        raise ValueError(f"Font has an empty outline at U+{code:X}")
    return sha256(repr(pen.value).encode()).hexdigest()


def crop(sources, wanted, temp):
    partials, expected, notices = [], {}, []
    for filename, fingerprint in INPUTS.items():
        path = sources / filename
        if sha256(path.read_bytes()).hexdigest() != fingerprint:
            raise ValueError(f"Upstream SHA-256 mismatch for {filename}")
        with TTFont(path, recalcTimestamp=False) as font:
            notices.append(font["name"].getDebugName(0))
            keep = wanted.intersection(font.getBestCmap()) - expected.keys()
            if not keep:
                continue
            options = subset.Options()
            options.hinting = False
            options.layout_features = []
            options.name_IDs = ["*"]
            options.name_languages = ["*"]
            options.drop_tables.extend(
                ["BASE", "FFTM", "GDEF", "GPOS", "GSUB", "STAT", "prop", "vhea", "vmtx"]
            )
            cropper = subset.Subsetter(options=options)
            cropper.populate(unicodes=keep)
            cropper.subset(font)
            if "fvar" in font:
                instantiateVariableFont(font, {"wght": 400}, inplace=True)
            partial = temp / filename
            font.save(partial)
            partials.append(str(partial))
        # Instancing a variable font writes rounded TrueType points. Compare the
        # merged output to the serialized static source outlines.
        with TTFont(partial) as static_font:
            expected.update((code, outline_digest(static_font, code)) for code in keep)
    if missing := wanted - expected.keys():
        raise ValueError(
            "Uncovered ideographs: " + ", ".join(f"U+{c:X}" for c in sorted(missing))
        )
    return partials, expected, list(dict.fromkeys(notices))


def rename(font, notices):
    table = font["name"]
    names = {
        0: "\n".join(notices),
        1: FAMILY,
        2: "Regular",
        3: "BoxRareHan-Regular-20261215",
        4: f"{FAMILY} Regular",
        5: "Version 1.000",
        6: "BoxRareHan-Regular",
        13: "SIL Open Font License, Version 1.1. See the accompanying license files.",
        14: "https://openfontlicense.org/",
    }
    table.names = [
        name
        for name in table.names
        if name.nameID not in names
        and name.nameID not in (16, 17, 18, 19, 20, 21, 22, 25)
    ]
    for name_id, value in names.items():
        table.setName(value, name_id, 3, 1, 0x0409)


def build(sources, codepoints, output):
    wanted = {
        int(token, 16) for token in codepoints.read_text(encoding="ascii").split()
    }
    if 0x27026 not in wanted or any(not extension_han(code) for code in wanted):
        raise ValueError("Expected U+27026 and an extension-only codepoint set")
    with TemporaryDirectory() as folder:
        temp = Path(folder)
        partials, expected, notices = crop(sources, wanted, temp)
        artifact = temp / FILENAME
        with Merger().merge(partials) as font:
            rename(font, notices)
            stamp = timestampSinceEpoch(
                datetime(2026, 12, 15, tzinfo=timezone.utc).timestamp()
            )
            font["head"].created = font["head"].modified = stamp
            font["head"].fontRevision = 1.0
            font.recalcTimestamp = False
            font.flavor = "woff"
            font.save(artifact)
        with TTFont(artifact) as font:
            mapped = set().union(
                *(cmap.cmap for cmap in font["cmap"].tables if cmap.isUnicode())
            )
            if mapped != wanted or set(font.getBestCmap()) != wanted:
                raise ValueError(
                    "Output Unicode mappings differ from the exact codepoint set"
                )
            for code, fingerprint in expected.items():
                if outline_digest(font, code) != fingerprint:
                    raise ValueError(f"Output outline changed at U+{code:X}")
        data = artifact.read_bytes()
    output.write_bytes(data)
    print(
        f"{len(wanted)} ideographs · {len(data)} bytes · SHA-256 {sha256(data).hexdigest()}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sources", type=Path, help="Directory containing the pinned input fonts"
    )
    parser.add_argument(
        "--codepoints", type=Path, default=ASSETS / "box-rare-han-codepoints.txt"
    )
    parser.add_argument("--output", type=Path, default=ASSETS / FILENAME)
    args = parser.parse_args()
    build(args.sources, args.codepoints, args.output)


if __name__ == "__main__":
    main()
