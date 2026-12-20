"""Build an offline, source-scoped retrieval manifest from a public catalog.

Do not use this file to assert synonymy or replace editorial relationships.
No author, recording, account, or private data is an input.
"""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import numpy as np

from cluster import shelves
from encode import model_config, embedding

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def saved(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_public_labels(values):
    return [
        t
        for t in values
        if len(t) <= 18
        and re.fullmatch(r"[\u3400-\u9fff𠀀-𯨟]+", t)
        and not re.search(
            "枪|炮|炸药|兵器|刺刀|手榴|弹药|炸弹|雷管|火铳|火器|炮弹|军械|子弹|武器", t
        )
    ]


def load_votes(words, path, data):
    votes = defaultdict(dict)
    for row in csv.reader(path.open(encoding="utf-8"), delimiter="\t"):
        idx, level, cycle, root, winner, score, *_ = row
        if int(idx) < 0 or int(idx) >= len(words) or cycle not in ("0", "1"):
            raise ValueError("Index outside the public word list")
        term = words[int(idx)]
        if level not in {"domain", "shelf"} or bool(root) != (level == "shelf"):
            raise ValueError("Invalid taxonomy level")
        if root and (root not in data or data[root]["parent"]):
            raise ValueError("Unknown domain")
        if winner != "other" and data[winner]["parent"] != (root or None):
            raise ValueError("Unknown class")
        key = (root, cycle)
        if key in votes[term] or not 0 <= float(score) <= 1:
            raise ValueError("Duplicate classification or incorrect value")
        votes[term][key] = (winner, float(score))
    for term in words:
        for cycle in ("0", "1"):
            choice = votes[term][("", cycle)][0]
            if choice != "other" and not all(
                (choice, i) in votes[term] for i in ("0", "1")
            ):
                raise ValueError("Missing child vote")
    return votes


def agreement(ballot, key):
    a, x = ballot.get((key, "0"), ("other", 0))
    b, y = ballot.get((key, "1"), ("other", 0))
    return (a, min(x, y)) if a == b and a != "other" else ("", 0)


def assign(label, row, ballot, tax):
    _, pred, level, a, b, shortlist, z, margin, _, _ = row
    if level == "seed":
        # Explicit editorial seeds precede the automatic consensus.
        return pred.split(","), "seed"
    root, p = agreement(ballot, "")
    if not root or p < 0.78:
        return [], "ambiguous-domain"
    child, q = agreement(ballot, root)
    domain_support = sum(tax[s]["parent"] == root for s in [a, b])
    ranked = shortlist.split(",")
    if domain_support == 0:
        if not (p >= 0.96 and q >= 0.90 and child in ranked):
            return [], "no-support"
    if child and q >= 0.76 and (child in (a, b) or (p >= 0.92 and child in ranked)):
        return [child], "class"
    if domain_support == 2 or (domain_support and p >= 0.93):
        return [root], "broad"
    return [], "ambiguous-class"


def membership(args, catalog, tax):
    words = load(args.words)
    if words != check_public_labels(words) or len(set(words)) != len(words):
        raise ValueError("Give only unique public labels")
    votes = load_votes(words, args.votes, tax)
    old = load(args.historical)
    linkage = load(args.families)
    families = linkage["roots"]
    reserved = linkage.get("reserved_topics", {})
    if not old:
        raise ValueError("Missing historical topic registry")
    topics = []
    buckets = {}
    inherited = defaultdict(set)
    roots = defaultdict(set)
    for pos, (key, item) in enumerate(tax.items(), 1):
        if key in reserved:
            continue
        bucket = []
        topics.append(
            dict(
                slug="official-" + key,
                title=item["title"],
                parent="official-" + item["parent"] if item["parent"] else "",
                description=item["description"],
                sort_order=pos * 10,
                members=bucket,
            )
        )
        buckets[key] = bucket
    groups = defaultdict(set)
    for slug, row in sorted(old.items()):
        key = slug.removeprefix("hinghwa-")
        root = families[key]
        topics.append(
            dict(
                slug=slug,
                title=row["title"],
                parent="official-" + root,
                description="",
                sort_order=row["sort_order"],
                members=[],
            )
        )
        for code in row["members"]:
            if code in catalog:
                inherited[code].add(slug)
                roots[code].add(root)
                groups[code].add(slug)
    matrix = {
        row[0]: row
        for row in csv.reader(args.cluster.open(encoding="utf-8"), delimiter="\t")
    }
    log = []
    for code, label in sorted(catalog.items()):
        if label not in votes or label not in matrix:
            continue
        classes, method = assign(label, matrix[label], votes[label], tax)
        for child in classes:
            domain = tax[child]["parent"] or child
            if child in reserved:
                rule = reserved[child]
                if rule["historical"] in inherited[code]:
                    continue
                # Uncurated family terms belong to the larger family, not to
                # the kinship calculator's set of attested roles.
                child = rule["parent"]
            if inherited[code] and domain not in roots[code] and method != "seed":
                continue
            if not (domain == child and domain in roots[code]):
                buckets[child].append(code)
                groups[code].add("official-" + child)
                roots[code].add(domain)
        log.append(
            [code, label, ",".join(classes), method, ",".join(sorted(roots[code]))]
        )
    return topics, groups, roots, log


def neighbor_rows(catalog, groups, roots, directory, cache, *, pick=5, window=18):
    labels = set(check_public_labels(catalog.values()))
    codes = sorted(code for code, t in catalog.items() if t in labels)
    if len(codes) < 2:
        return [], []
    words = [catalog[k] for k in codes]
    first, second = [embedding(words, directory, key, cache) for key in model_config(directory)]
    n = len(codes)
    size = min(n - 1, window)
    # Two differently trained encoders. Only a candidate appearing in both
    # local rankings can survive. Do not construct two full NxN matrices.
    proposals = []
    for start in range(0, n, 256):
        left = first[start : start + 256] @ first.T
        right = second[start : start + 256] @ second.T
        for k, (a, b) in enumerate(zip(left, right)):
            i = start + k
            a[i] = b[i] = -1
            l = np.argpartition(-a, size - 1)[:size]
            r = np.argpartition(-b, size - 1)[:size]
            byscore = lambda v, ids: sorted(
                map(int, ids), key=lambda x: (-float(v[x]), x)
            )
            ra = {idx: p + 1 for p, idx in enumerate(byscore(a, l))}
            rb = {idx: p + 1 for p, idx in enumerate(byscore(b, r))}
            options = {}
            for j in ra.keys() & rb.keys():
                one, two = float(a[j]), float(b[j])
                if not (math.isfinite(one) and math.isfinite(two)):
                    continue
                key, other = codes[i], codes[j]
                if words[i] == words[j] or min(len(words[i]), len(words[j])) < 2:
                    continue
                same = groups[key] & groups[other]
                family = roots[key] & roots[other]
                conflict = roots[key] and roots[other] and not family
                # No arbitrary second suggestion in sparse neighborhoods.
                floor = (
                    (0.62, 0.57) if same else ((0.65, 0.59) if family else (0.69, 0.64))
                )
                if conflict:
                    floor = (0.80, 0.76)
                if one < floor[0] or two < floor[1]:
                    continue
                if not family and (ra[j] + rb[j] > 13 or max(ra[j], rb[j]) > 10):
                    continue
                # Omitting a negation-sensitive recommendation is cheaper
                # than offering it as if its meaning were interchangeable.
                if (
                    any(
                        t.startswith(("不", "无", "没", "非", "未"))
                        for t in (words[i], words[j])
                    )
                    and not same
                ):
                    continue
                topic = (
                    sorted(same)[0]
                    if same
                    else ("official-" + sorted(family)[0] if family else "")
                )
                score = (
                    (one + two) / 2
                    + 0.018 * bool(family)
                    + 0.03 * bool(same)
                    + 0.025 * (1 / ra[j] + 1 / rb[j])
                )
                options[j] = (
                    round(min(1.0, score), 6),
                    topic,
                    round(one, 4),
                    round(two, 4),
                )
            proposals.append(options)
    rows = []
    log = []
    for i, options in enumerate(proposals):
        targets = [(j, val) for j, val in options.items() if i in proposals[j]]
        for rank, (j, (score, topic, one, two)) in enumerate(
            sorted(targets, key=lambda x: (-x[1][0], x[0]))[:pick], 1
        ):
            rows.append(
                dict(
                    source=codes[i],
                    target=codes[j],
                    topic=topic,
                    rank=rank,
                    score=score,
                )
            )
            log.append([words[i], words[j], topic, rank, score, one, two])
    return rows, log


def main():
    cli = argparse.ArgumentParser()
    for name in (
        "catalog",
        "words",
        "votes",
        "cluster",
        "historical",
        "taxonomy",
        "families",
        "model-dir",
        "cache",
        "out",
    ):
        cli.add_argument("--" + name, required=True, type=Path)
    cli.add_argument("--edition", required=True)
    cli.add_argument("--batch", required=True)
    args = cli.parse_args()
    tax = shelves(args.taxonomy)
    catalog = load(args.catalog)
    topics, groups, roots, classes = membership(args, catalog, tax)
    print(
        "classes",
        Counter(r[3] for r in classes),
        "covered",
        sum(bool(roots[k]) for k in catalog),
        flush=True,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "classes.tsv").open("w", encoding="utf-8", newline="") as out:
        csv.writer(out, delimiter="\t").writerows(classes)
    neighbors, pairs = neighbor_rows(catalog, groups, roots, args.model_dir, args.cache)
    with (args.out / "neighbors.tsv").open("w", encoding="utf-8", newline="") as out:
        csv.writer(out, delimiter="\t").writerows(pairs)
    print(
        "neighbors",
        len(neighbors),
        "covered",
        len({o["source"] for o in neighbors}),
        flush=True,
    )
    hashes = {
        k: digest(getattr(args, k))
        for k in ("words", "votes", "historical", "families", "cluster", "catalog")
    }
    hashes["taxonomy"] = digest(args.taxonomy)
    manifest = dict(
        batch=args.batch,
        edition=args.edition,
        method="Public lookup v1. Supplied taxonomy seeds, two local encoders and two option orders. Mutual retrieval suggestions only. "
        + json.dumps(hashes, sort_keys=True),
        catalog=catalog,
        topics=topics,
        neighbors=neighbors,
    )
    saved(args.out / "release.json", manifest)


if __name__ == "__main__":
    main()
