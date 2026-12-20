"""Optional citation examples for the offline speech tool."""

import re
from dataclasses import dataclass

from config.public_materials import read_material

from .accent_formants import normalize

TONES = dict(zip("1234567", ("阴平", "阳平", "上声", "阴去", "阳去", "阴入", "阳入")))


SPELLING = re.compile(r"[a-z]+ⁿ?[1-7]")


def legacy(text, ipa, tone, pk, source_spelling):
    spelling = (
        source_spelling
        if (
            SPELLING.fullmatch(source_spelling)
            and TONES.get(source_spelling[-1]) == tone
        )
        else ""
    )
    return {
        "text": text,
        "ipa": normalize(ipa),
        "tone": tone,
        "style": "citation",
        "sources": [f"兴化语记单字表 · 单字记录 {pk}"],
        "source_ipa": ipa,
        "source_spelling": source_spelling,
        "spelling": spelling,
        "spelling_basis": "source" if spelling else "",
        "spelling_note": "",
        "evidence_type": "source_transcription",
    }


@dataclass(frozen=True)
class Site:
    label: str
    dialect_code: str
    detail: str
    examples: tuple
    legacy_places: tuple = ()
    styles: tuple = ("citation",)


SITES = {
    key: Site(
        label=row["label"],
        dialect_code=row["dialect_code"],
        detail=row.get("detail", ""),
        examples=tuple(row.get("examples", [])),
        legacy_places=tuple(row.get("legacy_places", [])),
        styles=tuple(row.get("styles", ["citation"])),
    )
    for key, row in read_material("accent-examples.json", {}).items()
}
