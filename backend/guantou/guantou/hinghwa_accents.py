"""Public Puxian accent groups and mappings from administrative places.

The groups describe linguistic relationships. They are independent of the
Dialect parent tree used by permissions, saved links and existing evidence.
"""

from functools import lru_cache

from config.public_materials import read_material

ROOT = "闽.莆仙"

_MATERIAL = read_material("accent-directory.json", {})
GROUPS = _MATERIAL.get("GROUPS", {})

BRANCH_CODES = {"putian": "莆田", "xianyou": "仙游", "mountain": "山里"}
BRANCHES = {
    group: BRANCH_CODES.get(parent, BRANCH_CODES.get(group))
    or BRANCH_CODES[GROUPS[parent][0]]
    for group, (parent, *_) in GROUPS.items()
}

MOVED = _MATERIAL.get("MOVED", {})

MEMBERS = _MATERIAL.get("MEMBERS", {})

BOUNDARIES = _MATERIAL.get("BOUNDARIES", {})

UNSPLIT = {name for name, options in BOUNDARIES.values()}
UNSPLIT_GROUPS = _MATERIAL.get("UNSPLIT_GROUPS", {})

PLACE_NAMES = _MATERIAL.get("PLACE_NAMES", {})

PLACE_HINTS = _MATERIAL.get("PLACE_HINTS", {})

PRECISE = {
    name: (slice_key, hint)
    for _, options in BOUNDARIES.values()
    for _, _, name, slice_key, hint in options
}
SLICE_KEYS = {
    **{name: key for key, names in MEMBERS.items() for name in names.split()},
    **{name: key for name, (key, _) in PRECISE.items()},
}


def point_code(name):
    group = SLICE_KEYS[name]
    coastal = name in PRECISE and GROUPS[group][0] == "jiewai"
    branch_code = f"{ROOT}.{BRANCHES[group]}"
    return f"{branch_code}.界外.{name}" if coastal else f"{branch_code}.{name}"


@lru_cache(maxsize=1)
def _town_accents():
    # The directory's first suggestion can be a single village. A saved
    # township is only evidence for the unsplit point, never that suggestion.
    result = {}
    for place in accent_catalog()["places"]:
        if place["level"] != "town":
            continue
        code = next(
            (
                row["dialect_leaf"]
                for row in place["sub_areas"]
                if row["key"] == "unsure"
            ),
            place["default_dialect"],
        )
        if code:
            result[place["county"], place["name"]] = code
    return result


def saved_accent_code(county, town):
    """An old '发音默认地点' describes a preference, not a recorded location."""
    replacements = {
        (county, old): new for county, old, new in _MATERIAL.get("TOWN_ALIASES", [])
    }
    return _town_accents().get((county, replacements.get((county, town), town)))


def group_path(key):
    result = []
    while key:
        result.append(key)
        key = GROUPS[key][0]
    return result


def dialect_catalog():
    """Public points only. In particular, town-only records remain town-only."""
    values = []
    for key, names in MEMBERS.items():
        for name in (
            *names.split(),
            *(n for n, group in SLICE_KEYS.items() if n in PRECISE and group == key),
        ):
            code = point_code(name)
            display_group = UNSPLIT_GROUPS.get(name, key)
            path = group_path(display_group)
            branch = f"{ROOT}.{BRANCHES[key]}"
            parent = code.rpartition(".")[0]
            aliases = []
            if name in MOVED:
                aliases.append(f"{ROOT}.{MOVED[name]}.{name}")
            for old_branch in _MATERIAL.get("HISTORIC_BRANCHES", {}).get(name, []):
                aliases.append(f"{ROOT}.{old_branch}.{name}")
            is_unsplit = name in UNSPLIT
            features = [PRECISE[name][1]] if name in PRECISE else GROUPS[key][3]
            hint = GROUPS[key][4]
            if is_unsplit:
                features = []
                hint = "该地点的早期或泛称资料未细分，可在知道具体片区时另选。"
            values.append(
                {
                    "code": code,
                    "label": name,
                    "slice_key": display_group,
                    "dialect_slice": " › ".join(
                        GROUPS[item][1] for item in reversed(path)
                    ),
                    "features": list(features),
                    "hint": hint,
                    "aliases": aliases,
                    "is_unsplit": is_unsplit,
                    "reference_path": [code, *path[:-1], branch, ROOT],
                    "fallback_codes": list(dict.fromkeys([parent, branch, ROOT])),
                }
            )
    return values


def accent_catalog():
    """Build the public directory without database ids or private data."""
    dialects = dialect_catalog()
    points = {item["label"]: item for item in dialects}
    groups = {}
    for key, (parent, label, default, features, hint) in GROUPS.items():
        entity = f"{ROOT}.{BRANCH_CODES[key]}" if key in BRANCH_CODES else None
        if key == "jiewai":
            entity = f"{ROOT}.莆田.界外"
        group = groups[key] = {
            "key": key,
            "label": label,
            "dialect_code": entity,
            "default_dialect": point_code(default) if default else None,
            "features": list(features),
            "hint": hint,
            "children": [],
        }
        if parent:
            groups[parent]["children"].append(group)

    records = read_material("places.json", {}).get("places", [])
    cities = {
        item["full_name"]: item["name"] for item in records if item["level"] == "city"
    }
    districts = {
        item["full_name"]: item["name"]
        for item in records
        if item["level"] == "district"
    }
    places = []
    for record in records:
        number = record["code"].removeprefix("pxm-")
        name = PLACE_NAMES.get(number)
        default = point_code(name) if name else None
        sub_areas = []
        if number in BOUNDARIES:
            _, options = BOUNDARIES[number]
            for index, (key, label, point, slice_key, hint) in enumerate(options):
                sub_areas.append(
                    {
                        "key": key,
                        "label": label,
                        "slice_key": slice_key,
                        "dialect_slice": points[point]["dialect_slice"],
                        "dialect_leaf": point_code(point),
                        "hint": hint,
                        "is_default": index == 0,
                    }
                )
            sub_areas.append(
                {
                    "key": "unsure",
                    "label": "不确定 / 全镇（不细分）",
                    "slice_key": points[name]["slice_key"],
                    "dialect_slice": points[name]["dialect_slice"],
                    "dialect_leaf": default,
                    "hint": "适用于只知道所属乡镇的情况。",
                    "is_default": False,
                }
            )
            default = sub_areas[0]["dialect_leaf"]
        full_name = record["full_name"]
        places.append(
            {
                "code": record["code"],
                "name": record["name"],
                "full_name": full_name,
                "province": "福建省",
                "prefecture": next(
                    (v for k, v in cities.items() if full_name.startswith(k)), None
                ),
                "county": next(
                    (v for k, v in districts.items() if full_name.startswith(k)), None
                ),
                "level": record["level"],
                "default_dialect": default,
                "sub_areas": sub_areas,
                "hint": PLACE_HINTS.get(number, ""),
            }
        )
    return {
        "root": ROOT,
        "branches": [groups[key] for key in BRANCH_CODES if key in groups],
        "places": places,
        "dialects": dialects,
    }
