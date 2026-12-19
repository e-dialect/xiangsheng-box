"""Export only aggregate phonological correspondences, never glyphs or word lists.

Run from the repository root with python3 -m tools.materials.derive_puxian_rules
with a TSV, --config and BOX_PUBLIC_MATERIALS_DIR. JSON goes to stdout.
"""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

# Use the same mapping as the Django app, without starting the server.
import sys

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend" / "guantou"))
from guantou.reading_scheme import INITIALS, FINALS, dictionary_syllable
from tools.materials.derive_hinghwa_phonology import load_config, comparable_reading

MIN_SUPPORT = 5
# HINGHWA_ACCENTS_AND_SOURCES: the survey has no separate 阳上 (4).
SURVEY_CLASSES = dict(
    zip("1235678", ("阴平", "阳平", "上声", "阴去", "阳去", "阴入", "阳入"))
)
PLAN_CLASS = {name: str(index) for index, name in enumerate(SURVEY_CLASSES.values(), 1)}
FIELDS = ("initial", "final", "tone", "joint")


def parts(value):
    (initial, final), tone = comparable_reading(value)
    if tone not in SURVEY_CLASSES:
        raise ValueError("未知调查调类")
    return initial, final, tone, (final, tone)


def spelling(field, value):
    if field == "initial":
        return INITIALS.get(value.replace("ʰ", "h").replace("ʦ", "ts"))
    if field == "tone":
        return PLAN_CLASS[SURVEY_CLASSES[value]]
    if field == "final":
        return dictionary_syllable(value) or None
    final, tone = value
    body = spelling("final", final)
    return body + spelling("tone", tone) if body else None


def unanimous(counts, field):
    # Count before transliteration: a minority or unspellable outcome must
    # block a rule even when a lossy spelling would conceal disagreement.
    choices = defaultdict(set)
    for source, outcomes in counts.items():
        key = spelling(field, source)
        if key is None:
            continue
        if len(outcomes) != 1 or sum(outcomes.values()) < MIN_SUPPORT:
            choices[key].add(None)
        else:
            choices[key].add(spelling(field, next(iter(outcomes))))
    return {
        key: next(iter(values))
        for key, values in choices.items()
        if len(values) == 1 and None not in values
    }


def derive(stream, samples):
    if len(samples) < 2:
        raise ValueError("至少需要一个基准点和一个对照点")
    anchor, *targets = samples
    groups = defaultdict(list)
    counts = {}
    for target in targets:
        groups[target.code].append(target)
        counts[target] = [defaultdict(Counter) for _ in FIELDS]
    seen = set()
    for row in csv.DictReader(stream, delimiter="\t"):
        row_id = row["row_idx"]
        if not row_id or row_id in seen or None in row:
            raise ValueError("实测字条未对齐")
        seen.add(row_id)
        if row[f"{anchor.column}_status"] == "imputed":
            continue
        if row[f"{anchor.column}_status"] != "observed":
            raise ValueError("未知调查来源")
        source = parts(row[f"{anchor.column}_reading"])
        for target in targets:
            status = row[f"{target.column}_status"]
            if status == "imputed":
                continue
            if status != "observed":
                raise ValueError("未知调查来源")
            dest = parts(row[f"{target.column}_reading"])
            for table, before, after in zip(counts[target], source, dest):
                table[before][after] += 1

    result = {}
    for code, sites in groups.items():
        rules = {}
        for index, field in enumerate(FIELDS):
            tables = [unanimous(counts[site][index], field) for site in sites]
            # A shared dialect code (界山) requires independent agreement in
            # every survey village. No voting between sampling sites.
            rules[field] = {
                key: value
                for key, value in tables[0].items()
                if all(other.get(key) == value for other in tables[1:])
            }
        # Keep a conditional correspondence only when it adds information.
        rules["joint"] = {
            key: value
            for key, value in rules["joint"].items()
            if key[:-1] not in rules["final"] or key[-1] not in rules["tone"]
        }
        # Store unchanged categories explicitly. Missing never means unchanged.
        result[code] = {
            field: [
                sorted(k for k, v in table.items() if k == v),
                {k: v for k, v in table.items() if k != v},
            ]
            for field, table in rules.items()
        }
    if not seen or any(not tables[0] for tables in counts.values()):
        raise ValueError("采点缺少共同实测字条")
    return {"source": anchor.code, "targets": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    samples, _, _ = load_config(args.config)
    if not INITIALS or not FINALS:
        parser.error(
            "BOX_PUBLIC_MATERIALS_DIR must provide reading-scheme.json with INITIALS and FINALS"
        )
    with args.matrix.open(encoding="utf-8-sig", newline="") as stream:
        result = derive(stream, samples)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
