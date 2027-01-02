"""Prepare a scoped offline MaterialRevision. Never write a database or resolve IDs."""

import argparse
import hashlib
import json
import os
import re
import tempfile
from copy import deepcopy
from pathlib import Path

GRAND = "paternal-grandmother"
SISTER = "wife-sister"
OLDER = "wife-older-sister"
YOUNGER = "wife-younger-sister"
SPOUSE = "wife-sister-husband"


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
        for sibling, branch in (
            ("brother", "xiong"),
            ("brother", "di"),
            ("sister", "jie"),
            ("sister", "mei"),
        ):
            check_edge(roles, GRAND, branch, f"{GRAND}-{sibling}")
            check_edge(roles, f"{GRAND}-{sibling}", field, target)
        require(GRAND in values(roles[target]["relations"].get("nv")), target)
        # A station may have published only the structural fix first.
        if values(roles[GRAND]["relations"].get(field)):
            check_edge(roles, GRAND, field, target)
        else:
            roles[GRAND]["relations"][field] = target


def split_sisters(roles, decisions):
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
        for key, targets in node.get("relations", {}).items()
        if SISTER in values(targets) and role != SISTER
    }
    require(incoming == set(changes), "wife-sister references")
    for (role, key), (old, new) in changes.items():
        check_edge(roles, role, key, old)
        roles[role]["relations"][key] = new

    allocated = {OLDER: [], YOUNGER: []}
    terms = aggregate["terms"]
    require(not aggregate.get("concept_code"), "resolve concept scope before splitting")
    require(len(terms) == len(decisions), "unreviewed terms")
    for term in terms:
        # A site-local sense remains anchored to its original concept. Never
        # copy it to a new concept on the strength of a matching spelling.
        require(term.get("status") != "rolePending", SISTER)
        require(not any(k in term for k in ("sense_id", "sense_entry_id")), SISTER)
        matches = [d for d in decisions if d["text"] == term["text"]]
        require(len(matches) == 1, "missing or ambiguous editorial decision")
        rule = matches[0]
        require(rule.get("evidence", "").strip(), "evidence")
        targets = rule["roles"]
        require(
            isinstance(targets, list) and targets and len(set(targets)) == len(targets),
            SISTER,
        )
        for target in targets:
            require(target in allocated, target)
            allocated[target].append(deepcopy(term))
    require(len({t["text"] for t in terms}) == len(terms), "ambiguous homographs")
    aggregate["terms"] = []
    for role, label, older, younger in (
        (OLDER, "妻姊", OLDER, [OLDER, "wife", YOUNGER]),
        (YOUNGER, "妻妹", [OLDER, "wife", YOUNGER], YOUNGER),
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
            "terms": allocated[role],
            "note": ("妻子的姐姐" if role == OLDER else "妻子的妹妹")
            + ("。" if allocated[role] else "，当地称谓待核。"),
        }


def policy_at(policies, code):
    # A reference requires bilateral opt-in, even for child points. Only
    # semantic decisions may be reused; site records always come from the
    # target pack. Never find an agreement by prefix, label, or pronunciation.
    require(bool(code) and code in policies, "no policy at this point")
    local = policies[code]
    shared = local.get("reference")
    if shared is None:
        return local
    require(
        set(local) <= {"reference", "evidence", "forms"}
        and local.get("evidence", "").strip(),
        code,
    )
    source = policies.get(shared, {})
    allowed = source.get("also_for", [])
    require(
        "reference" not in source and isinstance(allowed, list) and code in allowed,
        code,
    )
    require(source.get("evidence", "").strip(), shared)
    # A form correspondence is a reviewed, directed pair within a specific
    # role. A code on one side never licenses a homograph in a different role.
    result = deepcopy(source)
    seen = set()
    for item in local.get("forms", []):
        role, original, target = item["role"], item["from"], item["to"]
        require(
            item.get("evidence", "").strip() and original.strip() and target.strip(),
            code,
        )
        require((role, original) not in seen, "ambiguous correspondence")
        seen.add((role, original))

    def translated(role, text):
        used.add((role, text))
        return next(
            (
                f["to"]
                for f in local.get("forms", [])
                if (f["role"], f["from"]) == (role, text)
            ),
            text,
        )

    used = set()
    for decision in result.get("sisters", []):
        decision["text"] = translated(SISTER, decision["text"])
    for category in ("required", "unbound"):
        for role, texts in result.get(category, {}).items():
            result[category][role] = [translated(role, text) for text in texts]
            require(len(set(result[category][role])) == len(texts), role)
    for role, cues in result.get("conditions", {}).items():
        result["conditions"][role] = {
            translated(role, text): hint for text, hint in cues.items()
        }
        require(len(result["conditions"][role]) == len(cues), role)
    require(seen <= used, "unused correspondence")
    return result


def apply_conditions(roles, policy):
    for role, texts in policy.get("required", {}).items():
        require(set(texts) <= {t["text"] for t in roles[role]["terms"]}, role)
    for role in policy.get("placeholders_only", []):
        for t in roles[role]["terms"]:
            require(t.get("status") == "rolePending", role)
            require(
                not any(
                    t.get(k)
                    for k in ("entry_id", "sense_id", "sense_entry_id", "recording_id")
                ),
                role,
            )
    for role, texts in policy.get("unbound", {}).items():
        for text in texts:
            found = [t for t in roles[role]["terms"] if t["text"] == text]
            require(len(found) == 1 and found[0].get("status") == "missingWord", role)
            require(
                not any(
                    found[0].get(k)
                    for k in ("entry_id", "sense_id", "sense_entry_id", "recording_id")
                ),
                role,
            )
    for role, cues in policy.get("conditions", {}).items():
        for text, hint in cues.items():
            found = [t for t in roles[role]["terms"] if t["text"] == text]
            require(len(found) == 1 and hint.strip(), role)
            term = found[0]
            old = term.get("displayDefinition", "")
            if hint not in old:
                term["displayDefinition"] = hint + old
            require(len(term["displayDefinition"]) <= 1000, role)


def revise(original, base, version, policies):
    require(original["kind"] == "kinship", "pack")
    policy = policy_at(policies, original["dialect"])
    require(policy.get("evidence", "").strip(), "policy evidence")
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
    require(type(policy.get("grandparents", False)) is bool, "grandparents")
    if policy.get("grandparents"):
        patch_parents(roles)
    if "sisters" in policy:
        split_sisters(roles, policy["sisters"])
    apply_conditions(roles, policy)
    require(draft != original or len(roles) > len(payload["nodes"]), "empty change")
    require("_mapping_base" not in payload, "reviewed revision requires revalidation")
    payload["nodes"] = list(roles.values())
    require(len(roles) <= 150, "node limit")
    for node in roles.values():
        for target in node.get("relations", {}).values():
            require(set(values(target)) <= roles.keys(), "dangling role")
    require(len(json.dumps(payload, ensure_ascii=False).encode()) <= 180000, "size")
    draft["version"] = version
    return draft


def prepare(source, output, base, version, sha256, policies):
    raw = source.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == sha256, "sha256")
    draft = revise(json.loads(raw), base, version, policies)
    result = (
        json.dumps(draft, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode()
    require(len(result) <= 192000, "file size")
    # Publish only a complete file. A link on the same filesystem fails
    # atomically if another editor has already created the destination.
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        pending = Path(staging) / "draft"
        with pending.open("xb") as dest:
            pending.chmod(0o600)
            if dest.write(result) != len(result):
                raise OSError("incomplete draft")
            dest.flush()
            os.fsync(dest.fileno())
        try:
            os.link(pending, output)
        except FileExistsError:
            require(output.read_bytes() == result, "output conflict")
    return hashlib.sha256(result).hexdigest()


def main(defaults=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--policies",
        type=Path,
        required=defaults is None,
        help="Complete scoped policy JSON, replaces defaults",
    )
    for option in ("base", "version", "sha256"):
        cli.add_argument("--" + option, required=True)
    args = cli.parse_args()
    if args.policies:
        args.policies = json.loads(args.policies.read_text(encoding="utf-8"))
    else:
        args.policies = defaults
    print(prepare(**vars(args)))


if __name__ == "__main__":
    main()
