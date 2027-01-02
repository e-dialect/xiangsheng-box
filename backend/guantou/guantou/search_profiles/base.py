"""Language-neutral hooks. Search keys must never be sent as evidence."""

from dataclasses import dataclass
from typing import Sequence

from ..reading_scheme import flat_spelling


@dataclass(frozen=True, slots=True)
class PhoneticCandidate:
    key: str
    tone: str = ""
    weight: float = 1.0
    match_kind: str = "plan"
    reason: str = ""


@dataclass(frozen=True, slots=True)
class SyllabicReading:
    onset: str
    nucleus: str
    coda: str
    tone: str = ""


class BaseDialectSearchProfile:
    root_code = ""
    plan_prefix = ""
    supports_voice_phone_lookup = False

    def dialect_trigger_aliases(self) -> dict[str, str]:
        return {}

    def looks_like_romanization(self, token: str) -> bool:
        return token.isascii() and any(ch.isalpha() for ch in token)

    def split_and_normalize_phonetic(
        self, raw_phonetic: str
    ) -> list[list[PhoneticCandidate]]:
        return [
            [PhoneticCandidate(flat_spelling(token) or token, match_kind="original")]
            for token in raw_phonetic.split()[:8]
        ]

    def sound_parts(self, plan):
        """Only profiles with a citation-form parser can offer sound filters."""
        return None

    def checked(self, raw):
        return False

    def checked_match(self, raw, plan):
        return True

    def prefix_keys(self, raw):
        key = flat_spelling(raw)
        return [key] if key else []

    def phonetic_keys(self, raw):
        key = flat_spelling(raw) or raw.strip()
        return [PhoneticCandidate(key, match_kind="original")] if key else []

    def expand_mandarin_homophone_chars(self, han_text: str) -> list[PhoneticCandidate]:
        return []

    def han_keys(self, raw, local_lookup=None):
        return self.expand_mandarin_homophone_chars(raw)

    def expand_reverse_sandhi(
        self, syllables: Sequence[SyllabicReading]
    ) -> list[PhoneticCandidate]:
        return []

    def syllable_similarity(
        self, query_syl: SyllabicReading, target_syl: SyllabicReading
    ) -> float:
        return float(query_syl == target_syl)

    def bucket_keys(self, plan):
        return ()

    def similarity(self, raw, plan):
        return float(raw == plan)
