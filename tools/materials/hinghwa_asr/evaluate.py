"""Score a frozen short-speech model against the original on matching PCM.

This is an offline, retrospective evaluation. The phonetic target has no tone.
Character retrieval counts *groups* of homophones, not unique transcriptions.
No utterance, account, speaker ID or per-sample hypothesis is exported.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import time
from types import SimpleNamespace

import numpy as np
from .prepare import (
    PhoneEngine,
    clips,
    read_wave,
    NoSignal,
    log_mel,
    speech_window,
    phones,
)


def edit_distance(reference, hypothesis):
    d = list(range(len(reference) + 1))
    for i, symbol in enumerate(hypothesis, 1):
        prev, d = d, [i]
        for j, expected in enumerate(reference, 1):
            d.append(min(prev[j] + 1, d[-1] + 1, prev[j - 1] + int(symbol != expected)))
    return d[-1]


def metadata(root):
    # Only one archival site matches a supported application point exactly.
    # The city syllable pack doesn't identify a written character.
    items = {}
    for name in ["legacy/test.jsonl", "survey/segments.jsonl"]:
        path = root / name
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if name.startswith("survey"):
                if row["site"] != os.environ["BOX_SURVEY_HOLDOUT"]:
                    continue
                site = os.getenv("BOX_CHENGGUAN", "site-b")
            else:
                site = row["site"]
            digest = hashlib.sha256(read_wave(path.parent, row)).digest()
            items[digest] = site, row["kind"], row["text"]
    return items


def rollout(args):
    from heritage.phone_engine import phone_runs, PXM_VERSION
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    from siteconfig.stations import root_for
    from heritage.phone_search import rank_candidates, lexemes, sites

    np.seterr(invalid="raise")
    ids = set(root_for("pxm").descendant_ids())
    models = {"original": PhoneEngine(args.model), "puxian": PhoneEngine(args.trained)}
    trained = models["puxian"]
    if not trained.adapted or models["original"].adapted:
        raise ValueError("Expected the baseline and the trained model")
    retrieval = {}
    for point in sites(ids):
        for kind in ("character", "word"):
            if kind == "word" and not point["words"]:
                continue
            options = list(lexemes(point, kind, ids))
            written = {x[0] for x in options}
            sequences = {phones(x[1], trained.symbols) for x in options}
            retrieval[point["code"], kind] = options, written, sequences
    extra = metadata(args.data)
    result = defaultdict(Counter)
    latency = defaultdict(list)
    seen = set()
    for name in ("city", "legacy", "survey"):
        with np.load(args.features / (name + ".npz"), allow_pickle=False) as z:
            target_hashes = {v.tobytes() for v in z["fingerprints"][z["group"] == 2]}
        params = SimpleNamespace(
            corpus=name, data=args.city if name == "city" else args.data / name
        )
        for partition, pcm, target in clips(params, trained, Counter()):
            key = hashlib.sha256(pcm).digest()
            if partition != 2 or key not in target_hashes:
                continue
            if key in seen:
                raise ValueError("Repeated held-out PCM")
            seen.add(key)
            target_hashes.remove(key)
            site, kind, text = extra.get(key, ("", "", ""))
            if name == "city":
                site, kind = os.getenv("BOX_CITY", "site-a"), "character"
            match = retrieval.get((site, kind))
            for version, model in models.items():
                stats = result[version + "/" + name]
                start = time.perf_counter()
                wav = speech_window(
                    np.frombuffer(pcm, "<i2").astype(np.float32) / 32768.0
                )
                mel = log_mel(wav)
                logits, lengths = model.session.run(
                    None, {"x": mel[None], "x_lens": np.array([len(mel)], np.int64)}
                )
                latency[version].append((time.perf_counter() - start) * 1e3)
                posterior = np.exp(logits[0, : int(lengths[0])].astype(np.float64))
                posterior[:, 0] += posterior[:, 1:4].sum(axis=1)
                posterior[:, 1:4] = 0
                predicted = tuple(n for n, _ in phone_runs(posterior))
                stats.update(
                    n=1,
                    exact=int(predicted == target),
                    tokens=len(target),
                    edits=edit_distance(target, predicted),
                )
                if not match:
                    continue
                options, written, sequences = match
                metric = result[version + "/" + name + "/" + kind]
                covered = (text in written) if text else (target in sequences)
                metric.update(n=1, covered=int(covered))
                try:
                    probs, rough = model.infer(pcm)
                    rows = rank_candidates(probs, rough, model, options)
                except NoSignal:
                    metric.update(rejected=1)
                    continue
                hits = []
                for row in rows:
                    hits.append(
                        any(item["text"] == text for item in row["items"])
                        if text
                        else tuple(model.symbols[ch] for ch in row["phones"]) == target
                    )
                total = sum(len(row["items"]) for row in rows)
                metric.update(
                    proposals=1,
                    hit1=int(hits[0]),
                    hit4=int(any(hits)),
                    items=total,
                    unsupported_offer=int(not covered),
                )
        if target_hashes:
            raise ValueError("Missing held-out audio")
        print("finished", name, len(seen), flush=True)
    data = {
        "version": PXM_VERSION,
        "scores": dict(result),
        "n": len(seen),
        "cpu_ms_p50_p95": {
            k: np.percentile(v, [50, 95]).tolist() for k, v in latency.items()
        },
    }
    args.out.write_text(json.dumps(data, indent=2, sort_keys=True))
    print(data["cpu_ms_p50_p95"])


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    for key in ("city", "data", "model", "trained", "features", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    rollout(p.parse_args())
