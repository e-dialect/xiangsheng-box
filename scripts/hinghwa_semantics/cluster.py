"""Offline suggestions for editorial review. No API calls and no database writes."""

import argparse
import csv
import json
from collections import defaultdict, Counter
from pathlib import Path
import numpy as np
from encode import model_config, embedding, norm


def shelves(path):
    out = {}
    parent = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        code, title, *terms = line.split()
        if code.startswith("@"):
            parent = code[1:]
            out[parent] = dict(
                title=title, description="".join(terms), parent=None, seeds=[]
            )
        else:
            if parent is None:
                raise ValueError("Each child shelf needs a preceding @parent")
            if len(set(terms)) < 3:
                raise ValueError("Each child shelf needs at least three distinct seeds")
            if code in out:
                raise ValueError(code)
            out[code] = dict(
                title=title,
                description="",
                parent=parent,
                seeds=list(dict.fromkeys(terms)),
            )
    return out


def scores(v, groups):
    result = []
    for idx in groups:
        # Nearest examples handle multi-modal categories; centroids encourage consistency.
        sims = v @ v[idx].T
        near = np.partition(sims, -3, axis=1)[:, -3:]
        mean = norm(v[idx].mean(axis=0, keepdims=True))
        result.append(
            0.4 * near.max(axis=1)
            + 0.35 * near.mean(axis=1)
            + 0.25 * (v @ mean.T).flatten()
        )
    return np.asarray(result).T


def predict(labels, model_dir, cache, taxonomy_path):
    taxonomy = shelves(taxonomy_path)
    cls = [t for t in taxonomy if taxonomy[t]["parent"]]
    alltext = list(
        dict.fromkeys(labels + [t for k in cls for t in taxonomy[k]["seeds"]])
    )
    index = {t: i for i, t in enumerate(alltext)}
    assignment = defaultdict(list)
    for k in cls:
        for name in taxonomy[k]["seeds"]:
            assignment[name].append(k)
    groups = [[index[t] for t in taxonomy[k]["seeds"]] for k in cls]
    sims = []
    vectors = []
    for name in model_config(model_dir):
        vec = embedding(alltext, model_dir, name, cache)
        vectors.append(vec[: len(labels)])
        sims.append(scores(vec, groups)[: len(labels)])
    one, two = sims
    # Standardize within each label, not across the two models' cosine scales.
    z = lambda a: (a - a.mean(axis=1, keepdims=True)) / np.maximum(
        1e-5, a.std(axis=1, keepdims=True)
    )
    combined = 0.5 * z(one) + 0.5 * z(two)
    result = []
    for i, t in enumerate(labels):
        top = combined[i].argsort()[::-1][:4]
        best, second = top[:2]
        m1, m2 = one[i].argmax(), two[i].argmax()
        winner = cls[best]
        explicit = assignment.get(t, [])
        gap = float(combined[i, best] - combined[i, second])
        confidence = float(combined[i, best])
        accepted = bool(explicit) or (m1 == m2 and confidence >= 2.6 and gap > 0.4)
        result.append(
            [
                t,
                ",".join(explicit) or winner,
                "seed" if explicit else ("yes" if accepted else "check"),
                cls[m1],
                cls[m2],
                ",".join(cls[j] for j in top),
                round(confidence, 2),
                round(gap, 2),
                round(float(one[i, best]), 3),
                round(float(two[i, best]), 3),
            ]
        )
    return result, vectors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("labels", "model-dir", "cache", "out", "taxonomy"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result, _ = predict(json.loads(args.labels.read_text()), args.model_dir, args.cache, args.taxonomy)
    with args.out.open("w", newline="") as f:
        csv.writer(f, delimiter="\t").writerows(result)
    print(Counter(t[2] for t in result))
