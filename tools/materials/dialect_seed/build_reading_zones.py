"""Compile the public name index, without the phonetic tables or administrative locations."""

import argparse
import json
from pathlib import Path


def compile_index(taxonomy, dialects):
    spec = json.loads(taxonomy.read_text(encoding="utf-8"))
    seed = json.loads(dialects.read_text(encoding="utf-8"))
    names = {}
    for key, count in [("macros", 5), ("subzones", 15), ("microzones", 50)]:
        rows = spec[key]
        for row in rows:
            code = row["code"]
            parent = row.get("macro") or row.get("sub")
            if code in names or (parent and parent not in names):
                raise ValueError(f"Invalid taxonomy path {code}")
            names[code] = row["name_2char"]
        if len({row["name_2char"] for row in rows}) != count or len(rows) != count:
            raise ValueError(f"Expected {count} distinct {key}")
    by_key = {row["key"]: row for row in seed}
    points = {}
    for node in seed:
        tag = node.get("external_refs", {}).get("taxonomy_v2", {})
        if not tag.get("micro_code"):
            continue
        path = []
        while node:
            path.insert(0, node["code"])
            node = by_key[node["parent"]] if node.get("parent") else None
            if len(path) > len(seed):
                raise ValueError("Cycle in dialects.json")
        code = ".".join(path[2:])
        if path[:2] != ["闽", "莆仙"] or not code or code in points:
            raise ValueError(f"Invalid legacy point {code}")
        for tier in ["macro", "sub", "micro"]:
            if names[tag[f"{tier}_code"]] != tag[f"{tier}_2char"]:
                raise ValueError(f"{code} does not agree with the canonical index")
        points[code] = tag["micro_code"]
    if points.get("莆田.城里") != "I-1a" or points.get("仙游.城关") != "III-1a":
        raise ValueError("Unexpected city alignment")
    return {"names": names, "points": dict(sorted(points.items()))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--taxonomy", required=True, type=Path)
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    text = (
        json.dumps(
            compile_index(args.taxonomy, args.seed), ensure_ascii=False, indent=2
        )
        + "\n"
    )
    if args.check:
        if args.output.read_text(encoding="utf-8") != text:
            raise SystemExit("Public zone index is outdated")
    else:
        args.output.write_text(text, encoding="utf-8")
