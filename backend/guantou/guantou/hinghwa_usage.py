"""An explicit whole-entry usage label is stronger than the default city.

Never treat a place in a gloss, an example, a sense-specific note or the
recording location as a dialect designation for the whole word.
"""

import re


def is_xianyou_usage(note):
    if not isinstance(note, str):
        return False
    return (
        re.fullmatch(
            r"(?:仙[游遊](?:的)?[说說]法|（仙[游遊][说說]法）|\(仙[游遊][说說]法\))[。.]?",
            re.sub(r"\s+", "", note),
        )
        is not None
    )


def xianyou_usage_area():
    """Follow the verified county seat, but never assert a narrower recording site."""
    from .dialect_codes import resolve_dialect
    from .hinghwa_accents import ROOT
    from .reading_scope import reading_zone

    county = resolve_dialect(f"{ROOT}.仙游.城关")
    if county and county.code == "城关":
        if reading_zone(county.parent) == ("micro", "III-1a"):
            return county.parent
        if county.qualified_code == f"{ROOT}.仙游.城关":
            return county
    raise ValueError("无法确定仙游城关所属口音，请先核对原点位和微片对应关系")
