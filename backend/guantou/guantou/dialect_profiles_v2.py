"""Public projections of the dialect directory. Never serialize arbitrary references."""

MACRO_ZONES = {
    "I": ("洋面", "洋面清口片"),
    "II": ("山海", "山海古鼻片"),
    "III": ("仙溪", "仙溪圆唇片"),
    "IV": ("北山", "北山咬舌片"),
    "V": ("下路", "下路展唇片"),
}

PROFILE_FIELDS = ("distribution", "features", "sources")
LEVELS = ("macro", "sub", "micro")
DIRECTORY_FIELDS = ("anchor_site", "level") + tuple(
    f"{level}_{suffix}" for level in LEVELS for suffix in ("code", "4char", "2char")
)
TAXONOMY_FIELDS = DIRECTORY_FIELDS + (
    "iff_rule",
    "generation",
    "mother_lineage",
    "mnemonic_20",
)


def _section(refs, name):
    value = refs.get(name) if isinstance(refs, dict) else None
    return value if isinstance(value, dict) else {}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def public_taxonomy_v2(external_refs, *, detail=False):
    taxonomy = _section(external_refs, "taxonomy_v2")
    return {
        key: taxonomy[key]
        for key in (TAXONOMY_FIELDS if detail else DIRECTORY_FIELDS)
        if _text(taxonomy.get(key)) and (key != "level" or taxonomy[key] in LEVELS)
    }


def public_dialect_refs(external_refs):
    profile = _section(external_refs, "profile")
    fields = {
        key: value
        for key, value in profile.items()
        if key in PROFILE_FIELDS
        and (
            _text(value) or isinstance(value, list) and value and all(map(_text, value))
        )
    }
    result = {"profile": fields} if fields else {}
    taxonomy = public_taxonomy_v2(external_refs, detail=True)
    if taxonomy:
        result["taxonomy_v2"] = taxonomy
    return result


def public_display_names(external_refs):
    """Optional editorial place labels, never a recording's location or free-form profile."""
    display = _section(external_refs, "display")

    def short_label(value):
        if (
            not _text(value)
            or len(value) > 24
            or value.strip().endswith(
                ("乡", "镇", "街道", "社区", "村", "组", "门牌", "巷", "弄", "号")
            )
        ):
            return False
        return all(char.isalpha() or char in "· -ʼ" for char in value.strip())

    result = {}
    common = display.get("common_name")
    if short_label(common):
        result["common_name"] = common.strip()
    names = display.get("region_name")
    if isinstance(names, str):
        names = [names]
    if isinstance(names, list) and 0 < len(names) <= 2 and all(map(short_label, names)):
        result["region_name"] = [name.strip() for name in names]
    return result
