"""Offline SQLite release preparation. Never opens an input database for writing."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

LEGACY = "hinghwa-legacy"
BOOK = "jmch"
SYSTEM = "hinghwa-dict-backend"
BOUNDARY = re.compile(r"(?<=[0-9])[ \t]+(?=[^\s\d])")
FIELDS = {
    LEGACY: ("word", "definition", "standard_pinyin", "standard_ipa"),
    BOOK: ("zi", "zou", "py", "ipa"),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def signature(values):
    return tuple(
        v.strip() if i < 2 else BOUNDARY.sub("", v.strip())
        for i, v in enumerate(values)
    )


def witnesses(db):
    records = {}
    frequencies = Counter()
    for row in db.execute("""
        SELECT r.id,r.source_key,r.headword,r.entry_id,r.raw,r.owns_entry,
               d.scope_id,d.source,d.edition,d.public,e.original_gloss,
               e.original_writing,e.original_text,e.original_pronunciation
        FROM lexicon_sourcerecord r JOIN lexicon_dictionaryedition d ON d.id=r.edition_id
        JOIN guantou_evidencerecord e ON e.id=r.evidence_id
        WHERE d.source IN ('hinghwa-legacy','jmch') AND r.kind='entry'
    """):
        raw = json.loads(row["raw"])
        values = tuple(raw.get(k) for k in FIELDS[row["source"]])
        if not all(isinstance(v, str) for v in values):
            raise ValueError("Unexpected edition format")
        head, gloss, spelling, ipa = values
        key = signature(values)
        unique_key = row["source"], row["scope_id"], key
        frequencies[unique_key] += 1
        valid = (
            str(raw["id"]) == row["source_key"]
            and row["public"]
            and head.strip() == row["headword"]
            and head == row["original_writing"]
            and gloss == row["original_gloss"] == row["original_text"]
            and row["original_pronunciation"]
            == " / ".join(filter(None, (ipa, spelling)))[:240]
        )
        records[row["id"]] = (row, values, unique_key, valid)
    return records, frequencies


def group(db, table, column="entry_id"):
    rows = defaultdict(list)
    for row in db.execute(f"SELECT * FROM {table}"):
        rows[row[column]].append(row)
    return rows


def risk_index(db):
    # New foreign references are blockers by default. Retain all user-owned links.
    risks = defaultdict(set)
    allowed = {
        "guantou_entry": {
            "guantou_entrywriting",
            "guantou_entrysense",
            "guantou_pronunciationvariant",
            "lexicon_sourcerecord",
            "guantou_evidencelink",
        },
        "guantou_entrysense": {"guantou_evidencelink", "lexicon_sourcesenseanchor"},
        "guantou_pronunciationvariant": {"guantou_evidencelink"},
        "guantou_entrywriting": set(),
        "guantou_writingform": {"guantou_entrywriting"},
    }
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        if not re.fullmatch(r"\w+", table):
            raise ValueError("Unexpected table name")
        for fk in db.execute(f'PRAGMA foreign_key_list("{table}")'):
            ref, column = fk["table"], fk["from"]
            if ref not in allowed or table in allowed[ref]:
                continue
            if not re.fullmatch(r"\w+", column):
                raise ValueError("Unexpected reference")
            for (pk,) in db.execute(
                f'SELECT DISTINCT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL'
            ):
                risks[ref, pk].add(table)
    for table in (
        "guantou_curationaction",
        "files_mediareference",
        "files_mediaillustration",
    ):
        for (pk,) in db.execute(f"SELECT target_id FROM {table}"):
            for ref in allowed:
                risks[ref, pk].add(table)
    return risks


def plan(db):
    db.row_factory = sqlite3.Row
    records, freq = witnesses(db)
    entries = {r["id"]: r for r in db.execute("SELECT * FROM guantou_entry")}
    ledger = {r["source_id"]: r for r in db.execute("""
        SELECT id,source_id,target_id,metadata FROM guantou_legacyimportrecord
        WHERE source_table='word_word' AND target_model='guantou.Entry'
        AND source_system='hinghwa-dict-backend' AND action='created'""")}
    proofs = {
        r["id"]: r
        for r in db.execute(
            """
        SELECT p.id,p.original_gloss,p.original_writing,p.original_pronunciation,
               p.source_metadata,p.citation FROM guantou_evidencerecord p
        WHERE p.source_type='legacy' AND p.citation LIKE 'hinghwa-dict-backend:word_word:%'"""
        )
    }
    links = defaultdict(list)
    for r in db.execute(
        """SELECT id,entry_id,sense_id,pronunciation_variant_id,evidence_id,relation_type
                         FROM guantou_evidencelink"""
    ):
        for col in ("entry_id", "sense_id", "pronunciation_variant_id"):
            if r[col]:
                links[col, r[col]].append(r)
    senses = group(db, "guantou_entrysense")
    variants = group(db, "guantou_pronunciationvariant")
    spellings = group(db, "guantou_entrywriting")
    forms = {r["id"]: r for r in db.execute("SELECT * FROM guantou_writingform")}
    refs = Counter(r["writing_id"] for rs in spellings.values() for r in rs)
    risks = risk_index(db)
    issues = {
        r[0]
        for r in db.execute(
            "SELECT record_id FROM lexicon_sourceissue WHERE NOT resolved"
        )
    }
    examples = {
        row[0]
        for row in db.execute("SELECT DISTINCT record_id FROM lexicon_sourceexample")
    }
    occurrences = Counter(
        r[0] for r in db.execute("SELECT entry_id FROM lexicon_sourcerecord")
    )
    regions = {
        r[0]: (r[1], r[2])
        for r in db.execute("SELECT id,code,parent_id FROM guantou_dialect")
    }
    results, reasons, flags = [], Counter(), Counter()

    def classify(credit):
        l, lv, lk, left_ok = records[credit["record_id"]]
        r, rv, rk, right_ok = records[credit["original_id"]]
        a, b = l["entry_id"], r["entry_id"]
        x, y = entries[a], entries[b]
        if not (
            left_ok
            and right_ok
            and lk[0] == LEGACY
            and rk[0] == BOOK
            and lk[1:] == rk[1:]
            and freq[lk] == freq[rk] == 1
            and all(lk[2])
            and not l["owns_entry"]
            and r["owns_entry"]
            and l["edition"] == r["edition"]
            and occurrences[a] == occurrences[b] == 1
            and x["visibility"]
            and y["visibility"]
            and x["status"] == "draft"
            and y["status"] == "reviewed"
        ):
            return "source_or_state"
        key = l["source_key"]
        led = ledger.get(key)
        proof = proofs.get(credit["proof_id"])
        meta = json.loads(led["metadata"]) if led else {}
        marker = {"legacy": {"system": SYSTEM, "table": "word_word", "id": int(key)}}
        if not (
            led
            and led["target_id"] == a
            and json.loads(x["metadata"]) == marker
            and proof
            and proof["id"] == meta["evidence_record_id"]
            and proof["citation"] == f"{SYSTEM}:word_word:{key}"
            and proof["original_writing"] == lv[0]
            and proof["original_gloss"] == lv[1]
            and proof["original_pronunciation"] == (lv[2] or lv[3])
        ):
            return "ledger"
        facts = json.loads(proof["source_metadata"])
        if not (
            facts.get("visibility") is True
            and facts.get("standard_pinyin") == lv[2]
            and facts.get("standard_ipa") == lv[3]
            and not facts.get("annotation")
            and not x["identity_note"]
            and not y["identity_note"]
        ):
            return "annotation_or_revision"
        if len(senses[a]) != 1 or len(senses[b]) != 1:
            return "polysemy"
        s, t = senses[a][0], senses[b][0]
        if not (
            s["id"] == meta["sense_id"]
            and s["status"] == "draft"
            and t["status"] == "reviewed"
            and x["summary"]
            == s["gloss"]
            == y["summary"]
            == t["gloss"]
            == lv[1]
            == rv[1]
            and s["sense_number"] == t["sense_number"] == 1
            and not s["usage_note"]
            and not t["usage_note"]
            and not json.loads(s["examples"])
            and not json.loads(t["examples"])
            and not s["bound_pronunciation_id"]
            and not t["bound_pronunciation_id"]
        ):
            return "meaning_or_examples"
        if len(variants[a]) != 1 or len(variants[b]) != 1:
            return "additional_reading"
        v, w = variants[a][0], variants[b][0]
        if not (
            v["id"] == meta["standard_pronunciation_variant_id"]
            and v["status"] == "draft"
            and w["status"] == "reviewed"
            and not v["usage_note"]
            and all(
                v[k] == w[k]
                for k in (
                    "ipa_context",
                    "reading_type",
                    "surface_romanization",
                    "plan_romanization",
                    "plan_alternates",
                    "plan_note",
                    "plan_version",
                    "plan_search",
                )
            )
            and all(
                (z["base_romanization"], z["ipa"]) == (raw[2].strip(), raw[3].strip())
                for z, raw in ((v, lv), (w, rv))
            )
        ):
            return "pronunciation"
        point = v["dialect_id"]
        if not (
            point == w["dialect_id"] == y["usage_dialect_id"]
            and x["usage_dialect_id"] in (point, l["scope_id"])
            and regions[point][0] == "城里"
            and regions[l["scope_id"]][0] == "莆仙"
        ):
            return "region"
        ancestor = point
        for _ in range(len(regions)):
            if not ancestor or ancestor == l["scope_id"]:
                break
            ancestor = regions[ancestor][1]
        if ancestor != l["scope_id"]:
            return "region"
        if len(spellings[a]) != 1 or len(spellings[b]) != 1:
            return "additional_form"
        u, z = spellings[a][0], spellings[b][0]
        f, g = forms[u["writing_id"]], forms[z["writing_id"]]
        if meta.get("archived_writing_form_id"):
            if f["id"] == g["id"] == meta["writing_form_id"]:
                return "existing"
            return "stale_mapping"
        if not (
            u["id"] == meta["entry_writing_id"]
            and f["id"] == meta["writing_form_id"]
            and refs[f["id"]] == 1
            and not f["shared"]
            and not f["language_tag"]
            and g["language_tag"] == "zh"
            and not json.loads(g["metadata"])
            and json.loads(f["metadata"]) == marker
            and f["text"] == g["text"] == l["headword"] == r["headword"]
            and f["normalized_text"] == g["normalized_text"]
            and f["form_type"] == g["form_type"]
            and u["status"] == "draft"
            and z["status"] == "reviewed"
            and all(
                i["is_current"]
                and i["relation_type"] == "primary"
                and not i["type_note"]
                for i in (u, z)
            )
            and u["verified_form_type"] == z["verified_form_type"]
        ):
            return "writing"
        evidence = [
            link
            for col, pk in (
                ("entry_id", a),
                ("sense_id", s["id"]),
                ("pronunciation_variant_id", v["id"]),
            )
            for link in links[col, pk]
        ]
        if (
            len(evidence) != 3
            or sorted(e["id"] for e in evidence) != sorted(meta["evidence_link_ids"])
            or any(
                e["relation_type"] != "submitted" or e["evidence_id"] != proof["id"]
                for e in evidence
            )
        ):
            return "additional_evidence"
        if issues.intersection((l["id"], r["id"])):
            return "source_issue"
        for ref, pk in (
            ("guantou_entry", a),
            ("guantou_entry", b),
            ("guantou_entrysense", s["id"]),
            ("guantou_pronunciationvariant", v["id"]),
            ("guantou_entrywriting", u["id"]),
            ("guantou_writingform", f["id"]),
        ):
            if risks[ref, pk]:
                flags.update(risks[ref, pk])
                return "linked"
        # Unaligned occurrences have a null sense FK and escape the FK scan.
        if examples.intersection((l["id"], r["id"])):
            return "source_example"
        results.append((a, b, led["id"], u["id"], f["id"], g["id"]))
        return "eligible"

    for row in db.execute(
        "SELECT * FROM lexicon_legacybookcredit WHERE match='exact' ORDER BY id"
    ):
        reasons[classify(row)] += 1
    return results, dict(reasons), dict(flags)


def compact(db, rows):
    # Keep the legacy item's ID, authorship, immutable proof, dialect, sense,
    # recording and pronunciation IDs. Only a generated, unshared form is freed.
    for old, book, ledger, edge, form, shared in rows:
        for sql, params in [
            (
                "UPDATE guantou_entrywriting SET writing_id=? WHERE id=? AND writing_id=? AND entry_id=?",
                (shared, edge, form, old),
            ),
            (
                """UPDATE guantou_legacyimportrecord SET metadata=json_set(metadata,
                '$.writing_form_id',?,'$.archived_writing_form_id',?)
                WHERE id=? AND target_id=? AND json_extract(metadata,'$.writing_form_id')=?""",
                (shared, form, ledger, old, form),
            ),
            (
                "DELETE FROM guantou_writingform WHERE id=? AND shared=0 AND NOT EXISTS(SELECT 1 FROM guantou_entrywriting WHERE writing_id=?)",
                (form, form),
            ),
        ]:
            if db.execute(sql, params).rowcount != 1:
                raise ValueError("Snapshot changed during compaction")


def validate(db):
    if (
        db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Integrity check failed")


def prepare(source, destination=None, confirm=None):
    source = source.resolve(strict=True)
    if any(Path(str(source) + ext).exists() for ext in ("-wal", "-journal", "-shm")):
        raise ValueError("Use a frozen standalone backup")
    before = digest(source)
    with sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        validate(db)
        rows, reasons, blocked = plan(db)
    db.close()
    token = hashlib.sha256(json.dumps([before, rows]).encode()).hexdigest()
    report = dict(
        source_sha256=before,
        plan_sha256=token,
        reasons=reasons,
        linked_blockers=blocked,
    )
    if destination is None:
        return report
    if not rows or token != confirm or destination.exists():
        raise ValueError("Require non-empty matching plan and a new output folder")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp)
        output = root / "candidate.sqlite3"
        shutil.copyfile(source, output)
        output.chmod(0o600)
        if digest(output) != before:
            raise ValueError("Input changed")
        with sqlite3.connect(output) as target:
            target.execute("PRAGMA foreign_keys=ON")
            target.execute("BEGIN IMMEDIATE")
            compact(target, rows)
            validate(target)
            if plan(target)[0]:
                raise ValueError("Non-idempotent plan")
        target.execute("VACUUM")
        validate(target)
        target.close()
        report.update(
            candidate_sha256=digest(output),
            before_bytes=source.stat().st_size,
            after_bytes=output.stat().st_size,
        )
        (root / "audit.json").write_text(
            json.dumps(dict(report, mapping=rows), indent=2)
        )
        destination.mkdir(mode=0o700)
        (root / "audit.json").rename(destination / "audit.json")
        output.rename(destination / output.name)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("backup", type=Path)
    cli.add_argument("--new-directory", type=Path)
    cli.add_argument("--confirm")
    args = cli.parse_args()
    print(json.dumps(prepare(args.backup, args.new_directory, args.confirm), indent=2))
