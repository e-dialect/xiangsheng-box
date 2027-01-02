"""Prepare an offline Puxian MaterialRevision. Never write a database or resolve IDs."""

import argparse
import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path

GRAND = "paternal-grandmother"
SISTER = "wife-sister"
OLDER = "wife-older-sister"
YOUNGER = "wife-younger-sister"
SPOUSE = "wife-sister-husband"
RANK = {"大囝": "长子", "长子": "长子", "细囝": "幼子", "尾囝": "幼子"}


def require(ok, name):
    if not ok:
        raise ValueError(f"资料需另行核对：{name}")


def values(v):
    return v if isinstance(v, list) else [] if v is None else [v]


def check_edge(roles, role, field, expected):
    actual = roles[role]["relations"].get(field)
    require(sorted(values(actual)) == sorted(values(expected)), f"{role}.{field}")


def patch_parents(roles):
    check_edge(roles, "self", "fa", "father")
    check_edge(roles, "father", "mu", GRAND)
    for field, sex in (("fa", "male"), ("mu", "female")):
        target = GRAND + ("-father" if field == "fa" else "-mother")
        require(roles[target]["sex"] == sex, target)
        for sibling, branch in (("brother", "xiong"), ("sister", "jie")):
            check_edge(roles, GRAND, branch, f"{GRAND}-{sibling}")
            check_edge(roles, f"{GRAND}-{sibling}", field, target)
        require(GRAND in values(roles[target]["relations"].get("nv")), target)
        check_edge(roles, GRAND, field, None)
        roles[GRAND]["relations"][field] = target


def split_sisters(roles):
    require(OLDER not in roles and YOUNGER not in roles, "already split")
    check_edge(roles, "self", "qi", "wife")
    aggregate = roles[SISTER]
    require(aggregate["sex"] == "female", SISTER)
    check_edge(roles, SISTER, "fa", "wife-father")
    check_edge(roles, SISTER, "mu", "wife-mother")
    check_edge(roles, SISTER, "fu", SPOUSE)
    for field in ("xiong", "di"):
        check_edge(roles, SISTER, field, ["wife-older-brother", "wife-younger-brother"])
    check_edge(roles, SISTER, "jie", [SISTER, "wife"])
    check_edge(roles, SISTER, "mei", [SISTER, "wife"])

    # Keep the historic aggregate addressable. No ambiguous family path should
    # select the younger sister's term without first selecting a concrete role.
    changes = {
        ("wife", "jie"): (SISTER, OLDER),
        ("wife", "mei"): (SISTER, YOUNGER),
        ("wife-father", "nv"): (["wife", SISTER], ["wife", OLDER, YOUNGER]),
        ("wife-mother", "nv"): (["wife", SISTER], ["wife", OLDER, YOUNGER]),
        ("wife-older-brother", "jie"): (SISTER, OLDER),
        ("wife-older-brother", "mei"): ([SISTER, "wife"], [OLDER, "wife", YOUNGER]),
        ("wife-younger-brother", "jie"): ([SISTER, "wife"], [OLDER, "wife", YOUNGER]),
        ("wife-younger-brother", "mei"): (SISTER, YOUNGER),
        (SPOUSE, "qi"): (SISTER, [OLDER, YOUNGER]),
    }
    incoming = {
        (role, key)
        for role, node in roles.items()
        for key, targets in node["relations"].items()
        if SISTER in values(targets) and role != SISTER
    }
    require(incoming == set(changes), "wife-sister references")
    for (role, key), (old, new) in changes.items():
        check_edge(roles, role, key, old)
        roles[role]["relations"][key] = new

    narrow = [t for t in aggregate["terms"] if t["text"] == "阿姨囝"]
    require(len(narrow) == 1 and narrow[0].get("status") != "rolePending", SISTER)
    # A sense anchored to the old concept cannot be rebound by a role split.
    require(not any(k in narrow[0] for k in ("sense_id", "sense_entry_id")), SISTER)
    require(len(aggregate["terms"]) == 1, "additional terms need individual review")
    require(not aggregate.get("concept_code"), "existing concept needs manual review")
    aggregate["terms"].remove(narrow[0])
    for role, label, older, younger, terms in (
        (OLDER, "妻姊", OLDER, [OLDER, "wife", YOUNGER], []),
        (YOUNGER, "妻妹", [OLDER, "wife", YOUNGER], YOUNGER, narrow),
    ):
        links = deepcopy(aggregate["relations"])
        links.update(jie=older, mei=younger)
        if role == OLDER:
            links["xiong"] = "wife-older-brother"
        else:
            links["di"] = "wife-younger-brother"
        roles[role] = {
            "id": role,
            "label": label,
            "sex": "female",
            "kind": "person",
            "relations": links,
            "terms": terms,
            "note": "妻子的姐姐，当地称谓待核。" if role == OLDER else "仅指妻子的妹妹。",
        }


def check_terms(roles):
    for key in ("father-older-brother-wife", "father-older-paternal-cousin-wife"):
        require(any(t["text"] == "阿姆" for t in roles[key]["terms"]), key)
    for key in ("husband-older-brother-wife", "husband-younger-brother-wife"):
        for term in roles[key]["terms"]:
            require(term["text"] != "伯叔婶", key)
            require(term.get("status") == "rolePending", key)
            require(not any(term.get(k) for k in ("entry_id", "sense_id", "recording_id")), key)
    unverified = roles["wife-younger-brother-wife"]["terms"]
    require(any(t["text"] == "阿妗囝" for t in unverified), "missing unverified term")
    for term in unverified:
        if term["text"] == "阿妗囝":
            # Site Entry PKs are unrelated to historical word numbers.
            require(
                term.get("status") == "missingWord"
                and not any(term.get(k) for k in ("entry_id", "sense_id", "sense_entry_id", "recording_id")),
                "unverified wife-younger-brother-wife",
            )
    for term in roles["son"]["terms"]:
        condition = RANK.get(term["text"])
        if condition:
            # displayDefinition survives both detailed and compact reverse views.
            hint = f"仅用于{condition}，排行未定时请先核对。"
            old = term.get("displayDefinition", "")
            if hint not in old:
                term["displayDefinition"] = hint + old
            require(len(term["displayDefinition"]) <= 1000, "rank note")


def revise(original, base, version):
    require(original["dialect"] == "闽.莆仙" and original["kind"] == "kinship", "pack")
    require(original["version"] == base != version, "base")
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", version), "version")
    for key in ("title", "source", "rights", "accent"):
        require(original[key].strip(), key)
    require("source_url" in original, "source_url")
    draft = deepcopy(original)
    payload = draft["payload"]
    require(payload["schema"] == 1 and payload["selfId"] == "self", "schema")
    roles = {n["id"]: n for n in payload["nodes"]}
    require(len(roles) == len(payload["nodes"]), "duplicate role")
    patch_parents(roles)
    split_sisters(roles)
    check_terms(roles)
    payload["nodes"] = list(roles.values())
    require(len(roles) <= 150, "node limit")
    for node in roles.values():
        for target in node["relations"].values():
            require(set(values(target)) <= roles.keys(), "dangling role")
    require(len(json.dumps(payload, ensure_ascii=False).encode()) <= 180000, "size")
    draft["version"] = version
    return draft


def prepare(source, output, base, version, sha256):
    raw = source.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha256, "sha256")
    draft = revise(json.loads(raw), base, version)
    result = (json.dumps(draft, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    require(len(result) <= 192000, "file size")
    try:
        with output.open("xb") as dest:
            dest.write(result)
    except FileExistsError:
        require(output.read_bytes() == result, "output conflict")
    return hashlib.sha256(result).hexdigest()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    for option in ("base", "version", "sha256"):
        cli.add_argument("--" + option, required=True)
    print(prepare(**vars(cli.parse_args())))
