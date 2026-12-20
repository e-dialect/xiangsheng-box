"""Reading-register annotations verified against the legacy point-specific tables."""

from dataclasses import dataclass
from unicodedata import normalize

from config.public_materials import read_material


@dataclass(frozen=True)
class RegisterEvidence:
    locality: str
    character: str
    traditional: str
    pinyin: str
    legacy_ipa: str
    register: str
    table: str
    # The archival table's own ID, independent of the legacy ID.
    source_row: int
    source_ipa: str


# The dictionary keys are word_character source IDs, never local database PKs.
# A blank source_ipa is an empty cell in the source, not an inferred transcription.
_READINGS = {
    int(key): RegisterEvidence(**row)
    for key, row in read_material("character-register.json", {}).items()
}


def reading_register_fields(row):
    fields = {"reading_type": row.reading_type}
    source = _READINGS.get(row.source_id)
    if not source or row.reading_type.strip():
        return fields
    ipa = normalize("NFC", row.ipa)
    if (
        row.locality,
        row.character,
        row.traditional,
        row.pinyin,
        ipa,
    ) != (
        source.locality,
        source.character,
        source.traditional,
        source.pinyin,
        source.legacy_ipa,
    ):
        return fields
    if source.source_ipa and source.source_ipa != ipa:
        return fields
    note = (
        "字形、拼音及带调音标一致。"
        if source.source_ipa
        else "字形和拼音一致，该表未列音标。"
    )
    return {
        "reading_type": {"文": "literary", "白": "colloquial"}[source.register],
        "reading_type_evidence": f"{source.table}注明「{source.register}」，{note}",
    }
