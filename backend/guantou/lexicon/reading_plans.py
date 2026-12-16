"""Reversible interpretation of book readings. Immutable rows remain in SourceRecord.raw."""

from guantou.reading_scheme import (
    dictionary_plan,
    jmch_fields,
    literary_plan,
    marginal_plan,
    plan_values,
)

from .sources import DICTIONARY, JMCH, LITERARY

BOOK_NOTE = "大词典拼音"
JMCH_NOTE = "jmch 原表 IPA 与拼音"
LITERARY_NOTE = "文读字汇方言拼音"


def source_reading(
    source, regions, region, ipa, romanization, note, headword, guide=None
):
    """Only the two county-seat IPA columns have a guaranteed narrow location."""
    dialect = regions[region]
    spelling = dict(surface_romanization=romanization)
    if source == JMCH and note == JMCH_NOTE and region == "城里":
        spelling = jmch_fields(ipa, romanization)
    elif source == LITERARY and note == LITERARY_NOTE:
        spelling.update(
            plan_values(literary_plan(romanization), "文读字汇转写 · 数字为调号")
        )
    elif source == DICTIONARY and note == BOOK_NOTE and region in {"莆", "仙"}:
        place = "城里" if region == "莆" else "城关"
        dialect = regions[place]
        plan, context, provenance = dictionary_plan(ipa, place, headword, guide)
        msg = provenance
        if region == "仙" and plan:
            msg += " · 仙游城关" if msg else "仙游城关"
        spelling.update(ipa_context=context, **plan_values(plan, msg))
    elif source == DICTIONARY and note != BOOK_NOTE and not ipa:
        plan = marginal_plan(romanization, region, headword, guide)
        note_text = (
            "据原书另读转写" if len(headword) == 1 else "据原书另读与当地字音推定"
        )
        if any(not word[-1].isdigit() for word in plan.split()):
            note_text += " · 部分本调待核"
        spelling.update(**plan_values(plan, note_text))
    return dict(dialect=dialect, **spelling)
