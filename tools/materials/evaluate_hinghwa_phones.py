"""Evaluate the local frozen phone matcher on labelled original speech.

Run with the backend Python, --lexicon pointing to a local application SQLite
snapshot, --model to the public ZIPA model, and --output to a private JSON
aggregate. --city-pack accepts the known 16 kHz original city syllable pack.
--clips accepts a local UTF-8 CSV (site,kind,text,path) supplied by the owner;
site is the full dialect code, kind is character/word, text is the recorded
prompt, and path is a file inside --media-root. No audio or row-level results
are written. --survey-data accepts an authorized local survey directory and reports each supplied site separately. A pack syllable has a reference IPA, never a known spoken graph.
"""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend/guantou"
CITY = os.getenv("BOX_CITY", "site-a")
CHENGGUAN = os.getenv("BOX_CHENGGUAN", "site-b")
YOUYANG = os.getenv("BOX_YOUYANG", "site-c")
POINTS = (CITY, CHENGGUAN, YOUYANG)
PACK_SHA = os.getenv("BOX_PACK_SHA", "")
AUDIO_SHA = os.getenv("BOX_AUDIO_SHA", "")


def digest(data):
    return sha256(data).hexdigest()


def city_clips(folder, model, phones):
    import numpy as np

    raw = (folder / "manifest.json").read_bytes()
    audio = (folder / "audio.f32le").read_bytes()
    if digest(raw) != PACK_SHA or digest(audio) != AUDIO_SHA:
        raise ValueError("Unrecognized city pack")
    manifest = json.loads(raw)
    if manifest["rate"] != 16000 or manifest["audio_sha256"] != AUDIO_SHA:
        raise ValueError("City pack schema mismatch")

    def samples(key):
        offset, n = manifest["clips"][key]
        block = audio[offset : offset + 4 * n]
        if len(block) != 4 * n or digest(block) != key:
            raise ValueError("City clip digest mismatch")
        values = np.frombuffer(block, dtype="<f4").astype("float64")
        if not np.all(np.isfinite(values)):
            raise ValueError("Invalid city PCM")
        return np.clip(np.rint(values * 32767), -32767, 32767).astype("<i2").tobytes()

    for row in manifest["entries"]:
        if row["origin"] == "真人原声":
            ref = "".join(model.labels[i] for i in phones(row["ipa"], model.symbols))
            yield CITY, "syllable", ref, samples(row["file"])
    # The whole-word sources identify a district, not the survey point.
    for text, row in manifest["wordAudio"].items():
        if row["origin"] == "真人词音" and row["source"] and row["source"] == os.environ.get("BOX_DISTRICT_SOURCE"):
            yield CITY, "district_word", text, samples(row["file"])


def local_prompt_clips(path, root, decoder, decode, no_signal, counts):
    root = root.resolve(strict=True)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(
            stream, delimiter="\t" if path.suffix.lower() == ".tsv" else ","
        )
        if not {"site", "kind", "text", "path"}.issubset(reader.fieldnames or ()):
            raise ValueError("Expected site,kind,text,path CSV columns")
        for row in reader:
            site, kind, text = row["site"], row["kind"], row["text"].strip()
            if site not in POINTS:
                counts["outside_exact_points"] += 1
                continue
            if (
                kind not in ("character", "word")
                or not text
                or (kind == "character") != (len(text) == 1)
            ):
                counts["missing_task_or_gold"] += 1
                continue
            final = (root / row["path"]).resolve()
            if not final.is_relative_to(root):
                raise ValueError("Clip outside local media root")
            if not final.is_file() or final.stat().st_size > 10 * 1024 * 1024:
                counts["file_missing_or_oversized"] += 1
                continue
            try:
                pcm = decode(final.read_bytes(), decoder)
            except no_signal:
                counts["decode_rejected"] += 1
                yield site, kind, text, None
                continue
            yield site, kind, text, pcm


SURVEY_MANIFEST = os.getenv("BOX_SURVEY_MANIFEST", "")
SURVEY_MEMBERS = os.getenv("BOX_SURVEY_MEMBERS", "")


def survey_clips(folder, decoder, decode, no_signal, counts, model, phones):
    """Read the externally pinned survey archive (no extraction or cache writes).

    Match survey ID, written target and recording name before using a label.
    Profile every site separately. Only the configured survey point matches an exact
    supported application point. Long files stay in its end-to-end denominator.
    """
    manifest = folder / os.getenv("BOX_SURVEY_INDEX", "local_audio_manifest.json")
    ledger = folder / "archive_member_sha256.json"
    if filehash(manifest) != SURVEY_MANIFEST or filehash(ledger) != SURVEY_MEMBERS:
        raise ValueError("Survey freeze mismatch")
    root = (folder / "extracted").resolve(strict=True)
    members = json.loads(ledger.read_text())
    tables = {}
    for row in json.loads(manifest.read_text()):
        site, kind = row["site"], row["task"]
        stats = counts.setdefault(site, {}).setdefault(kind, Counter())
        stats["total"] += 1
        stats["seconds"] += row["seconds"]
        stats["within_5_seconds"] += row["seconds"] <= 5
        stats["group_" + row["speaker_bin"]] += 1
        if row["dedup"] != "keep" or row["qc"] != "pass":
            stats["excluded_" + row["dedup"] + "_" + row["qc"]] += 1
            continue
        if kind not in ("character", "word"):
            continue
        path = (root / row["path"]).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError("Survey path outside media root")
        if path.parent not in tables:
            files = list(path.parent.glob("*.csv"))
            if (
                len(files) != 1
                or filehash(files[0]) != members[str(files[0].relative_to(root))]
            ):
                raise ValueError("Survey table digest mismatch")
            values = defaultdict(set)
            with files[0].open(encoding="utf-8-sig", newline="") as stream:
                for cells in csv.reader(stream):
                    if len(cells) < (4 if kind == "word" else 3):
                        continue
                    key, prompt = (
                        unicodedata.normalize("NFC", v.strip()) for v in cells[:2]
                    )
                    local = (
                        unicodedata.normalize("NFC", cells[2].strip())
                        if kind == "word"
                        else prompt
                    )
                    ipa = cells[3 if kind == "word" else 2].strip()
                    values[key].add((prompt, local, ipa))
            tables[path.parent] = values
        key, sep, rest = path.stem.partition("_")
        labels = tables[path.parent].get(key, set())
        if not sep or len(labels) != 1:
            stats["label_unresolved"] += 1
            continue
        prompt, local, ipa = next(iter(labels))
        rest = unicodedata.normalize("NFC", rest)
        if (
            not local
            or not prompt
            or not rest.startswith(prompt)
            or (kind == "word" and local not in rest[len(prompt) :])
        ):
            stats["label_unresolved"] += 1
            continue
        stats["aligned_text"] += 1
        stats["nonempty_ipa"] += bool(ipa)
        stats["app_projectable_ipa"] += bool(phones(ipa, model.symbols))
        if site != os.getenv("BOX_SURVEY_POINT", "point-b"):
            continue
        # Reject oversized clips intact, just as the application does. The
        # archival float PCM hash is already independently frozen in manifest.
        pcm = None
        if row["seconds"] <= 5:
            data = path.read_bytes()
            if digest(data) != row["mp3_sha256"]:
                raise ValueError("Survey MP3 digest mismatch")
            try:
                pcm = decode(data, decoder)
            except no_signal:
                stats["decode_rejected"] += 1
        yield CHENGGUAN, "survey_" + kind, local, pcm


def deduplicate(clips):
    """Remove the full exact-PCM cluster on conflicting labels or sites."""
    unique = {}
    fingerprint = sha256()
    conflicts = set()
    missing = []
    count = 0
    for site, kind, gold, pcm in clips:
        count += 1
        fingerprint.update(
            json.dumps(
                [site, kind, gold, digest(pcm) if pcm is not None else None],
                ensure_ascii=False,
            ).encode()
            + b"\n"
        )
        if pcm is None:
            missing.append((site, kind, gold, pcm))
            continue
        key = digest(pcm)
        if key in unique and unique[key][:3] != (site, kind, gold):
            conflicts.add(key)
        else:
            unique[key] = (site, kind, gold, pcm)
    rows = [row for key, row in unique.items() if key not in conflicts]
    return rows + missing, {
        "source_rows": count,
        "distinct_decoded_pcm": len(unique),
        "conflicting_pcm_excluded": len(conflicts),
        "undecodable_rows": len(missing),
        "cohort_sha256": fingerprint.hexdigest(),
    }


def record(score, gold, kind, covered, groups):
    score["eligible"] += 1
    score["vocabulary_covered"] += int(covered)
    score["suggested"] += bool(groups)
    score["abstained"] += not groups

    def hit(group):
        if kind == "syllable":
            return group["phones"] == gold
        return any(item["text"] == gold for item in group["items"])

    hits = [hit(g) for g in groups]
    score["correct_first_group"] += bool(hits and hits[0])
    score["correct_any_returned_group"] += any(hits)
    if covered:
        score["covered_suggested"] += bool(groups)
        score["covered_correct_first_group"] += bool(hits and hits[0])
        score["covered_correct_any_returned_group"] += any(hits)
    if groups:
        score["suggested_first_group_total_homophones"] += groups[0]["homophones"]
        score["correct_first_group_unique_item"] += bool(
            hits and hits[0] and groups[0]["homophones"] == 1
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in (
        "lexicon",
        "model",
        "output",
        "city-pack",
        "clips",
        "media-root",
        "survey-data",
    ):
        p.add_argument(
            "--" + name, type=Path, required=name in ("lexicon", "model", "output")
        )
    p.add_argument("--ffmpeg")
    args = p.parse_args()
    if not any((args.city_pack, args.clips, args.survey_data)):
        p.error("Specify --city-pack, --clips or --survey-data")
    if args.survey_data and not args.ffmpeg:
        p.error("--survey-data requires --ffmpeg")
    if args.clips and (not args.media_root or not args.ffmpeg):
        p.error("--clips requires --media-root and --ffmpeg")
    if args.output.exists():
        p.error("Choose a new output path")
    os.environ.update(
        ENV_FILE="/dev/null",
        SQLITE_PATH=args.lexicon.resolve(strict=True).as_uri() + "?mode=ro",
        DJANGO_SETTINGS_MODULE="config.settings",
    )
    for key in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ[key] = "1"
    sys.path.insert(0, str(BACKEND))
    import django

    django.setup()
    from heritage.phone_search import lexemes, rank_candidates, sites
    from heritage.phone_engine import FILES, decode, engine, NoSignal, phones

    model = engine(args.model.resolve(strict=True))
    import itertools

    survey_counts = {}
    survey_scores = {}
    inventory = Counter()
    streams = []
    if args.city_pack:
        streams.append(city_clips(args.city_pack, model, phones))
    if args.clips:
        streams.append(
            local_prompt_clips(
                args.clips, args.media_root, args.ffmpeg, decode, NoSignal, inventory
            )
        )
    if args.survey_data:
        streams.append(
            survey_clips(
                args.survey_data,
                args.ffmpeg,
                decode,
                NoSignal,
                survey_counts,
                model,
                phones,
            )
        )
    rows, dedup = deduplicate(itertools.chain.from_iterable(streams))
    lookup = {p["code"]: p for p in sites(None)}
    metrics = {code: {} for code in POINTS}
    acoustic_bins = defaultdict(Counter)
    pack_score = {}
    district_score = {}
    for code in POINTS:
        for kind in (
            "syllable",
            "district_word",
            "character",
            "word",
            "survey_character",
            "survey_word",
        ):
            clips = [r for r in rows if r[:2] == (code, kind)]
            score = Counter()
            if clips:
                site = lookup.get(code)
                forms = (
                    list(
                        lexemes(
                            site,
                            (
                                "word"
                                if kind in ("word", "district_word", "survey_word")
                                else "character"
                            ),
                            None,
                        )
                    )
                    if site
                    else []
                )
                if kind == "syllable":
                    covered = {
                        "".join(model.labels[i] for i in phones(r[1], model.symbols))
                        for r in forms
                    }
                    covered.discard("")
                else:
                    covered = {r[0] for r in forms}
                for _, _, gold, pcm in clips:
                    score["within_audio_limit_decoded"] += pcm is not None
                    score["within_audio_limit_in_vocabulary"] += (
                        pcm is not None and gold in covered
                    )
                    groups = []
                    rough = None
                    if pcm is None:
                        score["no_decodable_audio"] += 1
                    elif not forms:
                        score["no_point_vocabulary"] += 1
                    else:
                        try:
                            posterior, rough = model.infer(pcm)
                            groups = rank_candidates(posterior, rough, model, forms)
                        except NoSignal:
                            score[
                                (
                                    "acoustic_rejection"
                                    if rough is None
                                    else "ranking_rejection"
                                )
                            ] += 1
                    if kind == "syllable":
                        score["greedy_phone_match"] += gold == rough
                        for tag in (
                            (
                                "checked"
                                if gold.endswith(("ʔ", "p", "t", "k"))
                                else "non_checked"
                            ),
                            ("aspirated" if "ʰ" in gold else "non_aspirated"),
                            (
                                "lateral_onset"
                                if gold.startswith("ɬ")
                                else "other_onset"
                            ),
                        ):
                            record(
                                acoustic_bins[tag], gold, kind, gold in covered, groups
                            )
                    record(score, gold, kind, gold in covered, groups)
            if kind == "syllable":
                if code == CITY:
                    pack_score = dict(score)
            elif kind == "district_word":
                if code == CITY:
                    district_score = dict(score)
            elif kind.startswith("survey_"):
                if code == CHENGGUAN:
                    survey_scores[kind.removeprefix("survey_")] = dict(score)
            else:
                metrics[code][kind] = (
                    dict(score) if score else {"eligible": 0, "vocabulary_covered": 0}
                )
    result = {
        "version": 5,
        "training_performed": False,
        "pretraining_overlap": "unknown",
        "speaker_independence": "unverified",
        "model_sha256": FILES,
        "survey_archive": {
            "census_by_original_site": survey_counts,
            "exact_site": CHENGGUAN,
            "metrics": survey_scores,
        },
        "district_word_controls": {
            "reference_lexicon": CITY,
            "site_verified_per_clip": False,
            "metrics": district_score,
        },
        "city_pack_syllables": {
            "reference_lexicon": CITY,
            "site_verified_per_clip": False,
            "metrics": pack_score,
            "strata": dict(acoustic_bins),
        },
        "deduplication": dedup,
        "intake": dict(inventory),
        "results": metrics,
        "evaluator_sha256": filehash(Path(__file__)),
        "lexicon_sha256": filehash(args.lexicon),
        "backend_sha256": {
            name: filehash(BACKEND / "heritage" / name)
            for name in ("phone_engine.py", "phone_search.py")
        },
        "input_sha256": {
            **({"city_manifest": PACK_SHA} if args.city_pack else {}),
            **(
                {"survey_manifest": SURVEY_MANIFEST, "survey_members": SURVEY_MEMBERS}
                if args.survey_data
                else {}
            ),
            **({"prompt_manifest": filehash(args.clips)} if args.clips else {}),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def filehash(path):
    with path.open("rb") as f:
        h = sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


if __name__ == "__main__":
    main()
