"""Promote only corroborated classifier decisions. Never rewrite a meaning."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from check_connections import RELATIONS, cases


def filehash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def checked_decisions(questions, filename):
    votes = defaultdict(dict)
    with filename.open(encoding="utf-8") as f:
        for ix, order, label, amount in csv.reader(f, delimiter="\t"):
            n = int(ix)
            if (
                n < 0
                or n >= len(questions)
                or order not in {"0", "1"}
                or order in votes[n]
            ):
                raise ValueError("Invalid vote index")
            kind = questions[n][0]
            if (
                label not in (RELATIONS if kind == "pair" else ("yes", "no"))
                or not 0 <= float(amount) <= 1
            ):
                raise ValueError("Unknown or nonfinite review")
            votes[n][order] = (label, float(amount))
    approved = {}
    for i, (kind, a, b) in enumerate(questions):
        first, second = votes[i]["0"], votes[i]["1"]
        if min(first[1], second[1]) < 0.8 or "no" in {first[0], second[0]}:
            continue
        approved[i] = (first[0], second[0])
    return approved


def independent_voters(paths, eligible):
    if len(paths) < 2 or len(set(map(filehash, paths))) != len(paths):
        raise ValueError("Require independent ballot files")
    result = []
    for path in paths:
        ballot = read(path)
        if set(ballot) != set(map(str, eligible)) or set(ballot.values()) - (
            set(RELATIONS) | {"related"}
        ):
            raise ValueError("Ballot coverage differs from the frozen candidate set")
        result.append(ballot)
    return result


def resolve(primary, extra):
    if not extra or "no" in extra or "no" in primary:
        return ""
    # Two prompt permutations are one model. They earn at most one vote.
    agreed = [primary[0]] if primary[0] == primary[1] else []
    counts = Counter([*extra, *agreed])
    best, n = counts.most_common(1)[0]
    if n >= 2 and best in {"similar", "contrast", "context"}:
        return best
    if n >= 2 and best == "family":
        return "family"
    if n >= 2 and best == "category" and agreed == ["category"]:
        return "category"
    return "related"


def release(provisional, questions, votes, experts):
    if questions != cases(provisional):
        raise ValueError("The public candidate list changed")
    catalog = provisional["catalog"]
    accepted = set()
    links = {}
    for i, result in votes.items():
        mode, a, b = questions[i]
        if mode == "topic":
            accepted.add((a, b))
        else:
            reason = resolve(result, [v[str(i)] for v in experts])
            if reason:
                links[a, b] = reason
    topics = {t["slug"]: t for t in provisional["topics"]}
    current = defaultdict(set)
    for slug, t in topics.items():
        if slug.startswith("hinghwa-"):
            continue
        scope = t["title"]
        if t["parent"]:
            scope = topics[t["parent"]]["title"] + "／" + scope
        members = [code for code in t["members"] if (catalog[code], scope) in accepted]
        t["members"] = members
        for code in members:
            current[code].add(slug)
            if t["parent"]:
                current[code].add(t["parent"])
    final = []
    counts = Counter()
    for row in provisional["neighbors"]:
        key, other = row["source"], row["target"]
        labels = tuple(sorted((catalog[key], catalog[other])))
        reason = links.get(labels)
        if not reason:
            continue
        topic = row["topic"]
        if topic.startswith("official-") and topic not in current[key] & current[other]:
            topic = ""
        counts[key] += 1
        final.append({**row, "topic": topic, "rank": counts[key], "reason": reason})
    return {**provisional, "neighbors": final}


def main():
    parser = argparse.ArgumentParser()
    for param in ("provisional", "questions", "checks", "out"):
        parser.add_argument("--" + param, required=True, type=Path)
    parser.add_argument("--expert", default=[], type=Path, action="append")
    parser.add_argument("--export-pairs", action="store_true")
    args = parser.parse_args()
    questions = read(args.questions)
    approved = checked_decisions(questions, args.checks)
    ids = [i for i in approved if questions[i][0] == "pair"]
    if args.export_pairs:
        with args.out.open("w", encoding="utf-8", newline="") as out:
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            for i in sorted(ids):
                writer.writerow([i, *questions[i][1:]])
        return
    result = release(
        read(args.provisional),
        questions,
        approved,
        independent_voters(args.expert, ids),
    )
    hashes = [
        filehash(x)
        for x in (args.provisional, args.questions, args.checks, *args.expert)
    ]
    result["method"] += (
        "; two orderings for relation/shelf verification, two independent model ballots per accepted pair, abstain on veto, no equivalence assertions. SHA-256 "
        + ",".join(hashes)
    )
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            dict(
                joins=sum(len(x["members"]) for x in result["topics"]),
                neighbors=len(result["neighbors"]),
                concepts=len({r["source"] for r in result["neighbors"]}),
                reasons=Counter(r["reason"] for r in result["neighbors"]),
            )
        )
    )


if __name__ == "__main__":
    main()
