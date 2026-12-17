#!/usr/bin/env python3
"""Aggregate pairs of attested readings for the public Hinghwa accent catalogue.

Supply a licensed matrix and matching JSON configuration.
Only columns explicitly marked observed enter this calculation. The workbook's
alignment row is the comparison unit, so separate readings of a glyph stay
separate. Tone numerals denote source tone categories, not measured pitches.
"""

import argparse
import csv
from itertools import combinations
import json
from pathlib import Path
import re
from typing import NamedTuple
import unicodedata

class Sample(NamedTuple):
    column: str
    key: str
    code: str
    label: str


def load_config(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    samples = tuple(Sample(**point) for point in data["samples"])
    if not samples or len({p.column for p in samples}) != len(samples) or len({p.key for p in samples}) != len(samples):
        raise ValueError("Provide unique sample keys and column names")
    examples = data.get("examples", {})
    if not isinstance(data["source"], str) or not data["source"].strip():
        raise ValueError("Provide the source attribution")
    if any(len(text) != 2 or not isinstance(pair, list) or len(pair) != 2
           or not all(isinstance(key, str) and key for key in pair) for text, pair in examples.items()):
        raise ValueError("Example pairs require two characters and two row identifiers")
    return samples, data["source"], examples


def comparable_reading(reading):
    segment, _, tone = unicodedata.normalize("NFC", reading or "").rpartition("-")
    onset, _, rime = segment.partition("-")
    # Normalize transcription marks, never the tone-class field itself.
    onset = onset.strip("-").lower()
    rime = re.sub("[0-9]+", "", rime).strip("-")
    if not onset or not rime or len(tone) != 1 or tone not in "12345678":
        raise ValueError("实测字条缺少声母、韵母或调类")
    return (onset, rime), tone


def selected_examples(observations, pairs):
    result = {}
    for text, (a, b) in pairs.items():
        if a not in observations or b not in observations:
            continue
        if observations[a][0] != text[0] or observations[b][0] != text[1]:
            raise ValueError("例字与原表行号不符")
        first, second = observations[a][1], observations[b][1]
        if first[1] != second[1]:
            raise ValueError("例字的调类不同，不可同时用于两种比较口径")
        result[text] = first == second
    return {"examples": result} if result else {}


def summarize(stream, samples, source, example_pairs=None):
    example_pairs = example_pairs or {}
    reader = csv.DictReader(stream, delimiter="\t")
    expected = {"row_idx"}
    for point in samples:
        expected.update((f"{point.column}_status", f"{point.column}_reading"))
    fields = reader.fieldnames or []
    if not expected.issubset(fields) or len(fields) != len(set(fields)):
        raise ValueError("符合来源字段的实测矩阵缺失或列名重复")
    sampled_rows = set()
    selected_rows = {i for pair in example_pairs.values() for i in pair}
    examples = {point.key: {} for point in samples}
    site_counts = {point.key: 0 for point in samples}
    pair_counts = {(a.key, b.key): [0, 0, 0] for a, b in combinations(samples, 2)}
    for row in reader:
        row_id = row["row_idx"]
        if not row_id or row_id in sampled_rows or None in row:
            raise ValueError("矩阵包含未对齐或重复的字条")
        sampled_rows.add(row_id)
        observed = []
        for point in samples:
            status = row[f"{point.column}_status"]
            if status == "imputed":
                continue
            if status != "observed":
                raise ValueError("矩阵缺失读音来源标记")
            segment, tone = comparable_reading(row[f"{point.column}_reading"])
            if row_id in selected_rows and "head" in fields:
                examples[point.key][row_id] = (row["head"], (segment, tone))
            observed.append((point.key, segment, tone))
            site_counts[point.key] += 1
        for (a, segment_a, tone_a), (b, segment_b, tone_b) in combinations(observed, 2):
            counts = pair_counts[a, b]
            counts[0] += 1
            if segment_a == segment_b:
                counts[1] += int(tone_a == tone_b)
                counts[2] += 1
    if not all(site_counts.values()):
        raise ValueError("至少一个调查点缺少实测字条")
    return {
        "source": source,
        "points": [
            dict(
                code=point.code,
                sample=point.label,
                key=point.key,
                **selected_examples(examples[point.key], example_pairs),
            )
            for point in samples
        ],
        "pairs": [
            dict(a=a, b=b, common=common, identical=identical, segmental=segmental)
            for (a, b), (common, identical, segmental) in pair_counts.items()
            if common
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path, help="带有实测与插补标记的 TSV")
    parser.add_argument("--config", required=True, type=Path, help="External source, samples and optional example-pair JSON")
    args = parser.parse_args()
    with args.matrix.open(encoding="utf-8", newline="") as stream:
        result = summarize(stream, *load_config(args.config))
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
