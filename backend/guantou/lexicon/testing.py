"""Small, invented fixtures for testing code without installing a dialect pack."""

from unittest.mock import patch

from guantou import reading_scheme
from guantou.models import Dialect

from . import citation_evidence


def add_test_localities():
    """Exercise the importer's lookup keys without shipping a settlement directory."""
    root = Dialect.objects.get(code="莆仙", parent__code="闽")
    for branch, point in [
        ("莆田", "城里"),
        ("仙游", "城关"),
        ("山里", "游洋"),
        ("山里", "新县"),
    ]:
        parent = Dialect.objects.get(parent=root, code=branch)
        Dialect.objects.get_or_create(
            parent=parent, code=point, defaults={"name": "合成点" + point}
        )


def use_test_rules(case):
    """Provide only the syllables and tone pairs exercised by these tests."""
    finals = {
        "a": "a",
        "aʔ": "ah",
        "uai": "uai",
        "iau": "iao",
        "ai": "ai",
        "ua": "ua",
        "iŋ": "ing",
    }
    case.enterContext(
        patch.dict(
            reading_scheme.INITIALS,
            {"tsh": "c", "p": "b", "t": "d", "k": "g", "n": "n", "m": "m"},
        )
    )
    case.enterContext(patch.dict(reading_scheme.FINALS, finals))
    case.enterContext(
        patch.object(reading_scheme, "_JMCH_FINALS", frozenset(finals.values()))
    )
    case.enterContext(
        patch.dict(
            reading_scheme.TONE_CLASSES,
            {
                "城里": dict(
                    zip(
                        ("533", "13", "453", "42", "21", "1", "4"),
                        "1234567",
                        strict=True,
                    )
                )
            },
        )
    )
    case.enterContext(
        patch.dict(
            citation_evidence.TONE_TABLE,
            {
                "1": ["", "5", "", "", "", "", ""],
                "2": ["", "5", "", "", "", "", ""],
                "4": ["H", "", "", "", "", "", ""],
                "7": ["", "6", "", "", "", "", ""],
            },
        )
    )


def use_test_literary(case):
    case.enterClassContext(
        patch.dict(
            reading_scheme.LITERARY_OPEN,
            {"in": "in", "ian": "ieng", "iu": "iu", "o": "o"},
        )
    )
    add_test_localities()
