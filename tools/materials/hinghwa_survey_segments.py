"""Select single, dominant or repeated survey readings using audio alone for private local research.

Provide an installed audio decoder adapter and local inputs. The frozen
research manifest and per-file checksums must agree. The output is a private
directory of WAVs and a JSONL manifest, with no train/test assignment. These
segments inherit survey-level IPA and tone; their boundaries and labels have
not been adjudicated by listeners. The fixed ZIPA model is used only for QC.
"""

import argparse
from collections import Counter, defaultdict
import csv
import importlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata
import wave

for name in (
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OMP_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[name] = "1"
sys.dont_write_bytecode = True

import numpy as np

from evaluate_hinghwa_phones import SURVEY_MANIFEST, SURVEY_MEMBERS, digest, filehash

RATE = 16000
HOP = 160
WINDOW = 400
SHOULDER = 0.07
TONES = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
SYLLABLE = re.compile(r"([^0-9\s]+)(0|[1-5]{1,3})\s*")
VOWELS = set("iyɯeøɛœæaɑɒɔouəɐɤɨɪʊ")


def transcribed(ipa, inventory):
    text = unicodedata.normalize("NFD", ipa.translate(TONES)).strip()
    offset = 0
    units = []
    while offset < len(text):
        m = SYLLABLE.match(text, offset)
        if not m:
            return []
        segment = (
            re.sub(r"^(?:Ø\u0301?|∅)", "", m[1])
            .replace("ʦ", "ts")
            .replace("ɡ", "g")
            .replace("̍", "̩")
        )
        segment = re.sub(r"^(ts|[ptk])h", r"\1ʰ", segment)
        if not segment or not all(c in inventory for c in segment):
            return []
        units.append(segment)
        offset = m.end()
    return units if 1 <= len(units) <= 6 else []


def survey_rows(folder, exclusions):
    root = (folder / "extracted").resolve(strict=True)
    ledger = folder / "archive_member_sha256.json"
    manifest = folder / os.getenv("BOX_SURVEY_INDEX", "local_audio_manifest.json")
    if filehash(ledger) != SURVEY_MEMBERS or filehash(manifest) != SURVEY_MANIFEST:
        raise ValueError("Survey freeze mismatch")
    members = json.loads(ledger.read_text())
    tables = {}
    for row in json.loads(manifest.read_text()):
        kind = row["task"]
        if kind not in ("character", "word"):
            exclusions["sentence_not_isolated"] += 1
            continue
        if row["dedup"] != "keep" or row["qc"] != "pass":
            exclusions["archive_qc_or_duplicate"] += 1
            continue
        path = (root / row["path"]).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError("Unexpected path outside archive")
        if path.parent not in tables:
            files = list(path.parent.glob("*.csv"))
            if (
                len(files) != 1
                or filehash(files[0]) != members[str(files[0].relative_to(root))]
            ):
                raise ValueError("Survey table digest mismatch")
            table = defaultdict(set)
            with files[0].open(encoding="utf-8-sig", newline="") as stream:
                for cells in csv.reader(stream):
                    if len(cells) < (3 if kind == "character" else 4):
                        continue
                    number, prompt, third = (
                        unicodedata.normalize("NFC", s.strip()) for s in cells[:3]
                    )
                    local, ipa = (
                        (prompt, third)
                        if kind == "character"
                        else (third, cells[3].strip())
                    )
                    table[number].add((prompt, local, ipa))
            tables[path.parent] = table
        number, sep, rest = path.stem.partition("_")
        options = tables[path.parent].get(number, set())
        if not sep or len(options) != 1:
            exclusions["ambiguous_survey_row"] += 1
            continue
        prompt, local, ipa = next(iter(options))
        rest = unicodedata.normalize("NFC", rest)
        if not (local and ipa and prompt and rest.startswith(prompt)) or (
            kind == "word" and local not in rest[len(prompt) :]
        ):
            exclusions["prompt_or_transcription_unconfirmed"] += 1
            continue
        if filehash(path) != row["mp3_sha256"]:
            raise ValueError("Survey member changed")
        yield row, path, local, ipa


def runs(mask):
    ends = np.diff(np.r_[False, mask, False].astype(np.int8))
    return zip(np.flatnonzero(ends == 1), np.flatnonzero(ends == -1))


def features(samples):
    from scipy.signal import windows

    frame = np.lib.stride_tricks.sliding_window_view(
        np.pad(samples, (0, WINDOW)), WINDOW
    )[::HOP]
    db = 10 * np.log10(np.maximum(1e-12, (frame**2).mean(1)))
    spectra = np.abs(np.fft.rfft(frame * windows.hann(WINDOW, sym=False), n=512)) ** 2
    cuts = np.unique(np.round(np.geomspace(3, 230, 33)).astype(int))
    bands = np.stack(
        [
            np.log(np.maximum(1e-8, spectra[:, a:b].mean(1)))
            for a, b in zip(cuts, cuts[1:])
        ],
        axis=1,
    )
    return db, bands


def islands(db, kind):
    peak = float(np.quantile(db, 0.96))
    if peak < -54:
        return []
    threshold = max(-58, peak - 33, min(float(np.quantile(db, 0.12)) + 10, peak - 17))
    active = db > threshold
    for a, b in runs(~active):
        if a > 0 and b < len(active) and b - a <= (13 if kind == "character" else 22):
            active[a:b] = True
    return [(a, b) for a, b in runs(active) if b - a >= 8]


def profile(span, bands, centre):
    a, b = span
    x = bands[a:b] - centre
    x -= x.mean(axis=1, keepdims=True)
    sample = np.linspace(0, len(x) - 1, max(15, min(28, len(x) // 2)))
    vec = np.column_stack([np.interp(sample, np.arange(len(x)), v) for v in x.T])
    vec /= np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-8)
    return vec


def repeat_similarity(x, y):
    # Symmetric, locally time-warped spectral comparison. Restrict each match
    # to its quarter of the normalized time axis so onset/coda cannot trade.
    rel = np.abs(
        np.linspace(0, 1, len(x))[:, None] - np.linspace(0, 1, len(y))[None, :]
    )
    sim = np.where(rel <= 0.20, x @ y.T, -1)
    return float((sim.max(1).mean() + sim.max(0).mean()) / 2)


def evidence(parts, posterior, symbols):
    if len(posterior) < len(parts):
        return None
    # Distinct monotonically ordered frames must support the nuclei of the
    # labelled syllables. Do not replace a local vowel with one from another
    # survey or trust a repeated spoken prompt solely because it repeats.
    cursor = 0
    peaks = []
    for i, part in enumerate(parts):
        nuclei = [symbols[c] for c in part if c in VOWELS]
        if not nuclei:
            nuclei = [symbols[c] for c in part if c in "ŋmn"]
        if not nuclei:
            return None
        end = len(posterior) - (len(parts) - i - 1)
        likelihood = posterior[cursor:end, nuclei].max(1)
        candidates = np.flatnonzero(likelihood >= 0.06)
        if not len(candidates):
            return None
        # First plausible nucleus leaves frames for following syllables. Use
        # only the local peak around that nucleus when scoring the pair.
        k = int(candidates[0])
        window = min(len(likelihood), k + 4)
        best = k + int(np.argmax(likelihood[k:window]))
        peaks.append(float(likelihood[best]))
        cursor += best + 1
    expected = set("".join(parts)) - set("̩̃ʰ")
    supported = sum(posterior[:, symbols[c]].max() >= 0.06 for c in expected)
    if supported / max(1, len(expected)) < 0.45:
        return None
    return float(np.mean(peaks))


def posterior_span(posterior, span, n_samples):
    a, b = span
    start = max(0, int(a * HOP * len(posterior) / n_samples) - 1)
    stop = min(
        len(posterior),
        int(np.ceil((b * HOP + WINDOW) * len(posterior) / n_samples)) + 1,
    )
    return posterior[start:stop]


def dominant_event(power, span):
    # A file can contain a small click or distant movement outside the word.
    # Keep a sole dominant utterance only when there is little energy outside
    # both its shoulders and no other sustained source of comparable level.
    a, b = span
    other = np.r_[power[: max(0, a - 7)], power[min(len(power), b + 7) :]]
    if not len(other):
        return True
    win = min(7, len(other))
    return bool(
        other.sum() <= 0.12 * power[a:b].sum()
        and np.convolve(other, np.ones(win) / win, "valid").max()
        <= 0.14 * power[a:b].max()
    )


def protect(k, spans, n_samples):
    a, b = spans[k]
    left = max(0, a * HOP - round(SHOULDER * RATE))
    right = min(n_samples, (b - 1) * HOP + WINDOW + round(SHOULDER * RATE))
    if k:
        left = max(left, ((spans[k - 1][1] + a) * HOP + WINDOW) // 2)
    if k + 1 < len(spans):
        right = min(right, ((b + spans[k + 1][0]) * HOP + WINDOW) // 2)
    return left, right


def choose(samples, kind):
    """Audio-only selection: cannot access IPA, prompt, site, or model scores."""
    db, bands = features(samples)
    spans = islands(db, kind)
    if not spans:
        return [], "no_speech_island"
    power = 10 ** (db / 10)
    # A sustained word or a long single citation can have internal closures.
    # Bound gross continuous utterances without depending on reference length.
    eligible = [
        k
        for k, (a, b) in enumerate(spans)
        if 9 <= b - a <= (160 if kind == "character" else 380)
    ]
    if len(spans) == 1 and eligible:
        return [protect(0, spans, len(samples))], "single_island"
    if not eligible:
        return [], "duration_outside_prompt_task"
    dominant = [k for k in eligible if dominant_event(power, spans[k])]
    if len(dominant) == 1:
        return [protect(dominant[0], spans, len(samples))], "dominant_island"
    centre = (
        np.median(bands[np.concatenate([np.arange(a, b) for a, b in spans])], axis=0)
        * 0.78
    )
    profiles = {k: profile(spans[k], bands, centre) for k in eligible}
    pairs = []
    for j in eligible:
        for i in eligible:
            if i >= j:
                continue
            lengths = [spans[k][1] - spans[k][0] for k in (i, j)]
            if min(lengths) / max(lengths) < 0.63:
                continue
            similarity = repeat_similarity(profiles[i], profiles[j])
            # Match relative timing and spectral shape. No target phone
            # information is used here, including for ambiguous multi-islands.
            if similarity >= 0.66:
                pairs.append((similarity, i, j))
    if not pairs:
        return [], "multiple_unresolved_islands"
    pairs.sort(reverse=True)
    best, i, j = pairs[0]
    if any(
        score >= best - 0.05 and not {i, j}.intersection((u, v))
        for score, u, v in pairs
    ):
        return [], "competing_repeated_groups"
    return [protect(k, spans, len(samples)) for k in sorted((i, j))], "acoustic_repeat"


def archive_phone_review(posterior, lo, hi, n, parts, symbols):
    """Post-selection annotation only. ZIPA supplies no tone observations."""
    if not parts:
        return "unsupported_transcription"
    start = max(0, int(lo * len(posterior) / n) - 1)
    end = min(len(posterior), int(np.ceil(hi * len(posterior) / n)) + 1)
    strength = evidence(parts, posterior[start:end], symbols)
    return (
        "nuclei_supported"
        if strength is not None and strength >= 0.18
        else "unconfirmed"
    )


def write_wav(path, pcm):
    with path.open("xb") as handle, wave.open(handle, "wb") as f:
        f.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        f.writeframes(pcm)


def validate_output(out, manifest):
    """Verify every private WAV before publishing the manifest to its local consumer."""
    hset = set()
    paths = set()
    sources = defaultdict(list)
    selection = Counter()
    reviews = Counter()
    duration = []
    for line in manifest.read_text().splitlines():
        row = json.loads(line)
        site = row["site"]
        source = row["source_key"]
        relative = row["path"]
        if (
            not row["group"].startswith(site + "/")
            or not re.fullmatch("[0-9a-f]{28}", source)
            or not re.fullmatch("clips/" + source + r"-[12]\.wav", relative)
            or relative in paths
        ):
            raise ValueError("Invalid output identity")
        paths.add(relative)
        with wave.open(str(out / relative), "rb") as wf:
            if (
                wf.getnchannels(),
                wf.getsampwidth(),
                wf.getframerate(),
                wf.getcomptype(),
            ) != (1, 2, RATE, "NONE"):
                raise ValueError("Invalid WAV format")
            n = wf.getnframes()
            block = wf.readframes(n)
        if (
            n != row["end_sample"] - row["start_sample"]
            or n <= 0
            or len(block) != 2 * n
            or digest(block) in hset
        ):
            raise ValueError("Invalid or duplicate output PCM")
        hset.add(digest(block))
        sources[source].append(
            (
                row["start_sample"],
                row["end_sample"],
                site,
                row["group"],
                row["kind"],
                row["text"],
                row["ipa"],
            )
        )
        selection[row["selection"]] += 1
        reviews[row["phone_review"]] += 1
        duration.append(n)
    for spans in sources.values():
        spans.sort()
        if (
            len(spans) > 2
            or len({span[2:] for span in spans}) != 1
            or (len(spans) == 2 and spans[0][1] > spans[1][0])
        ):
            raise ValueError("Conflicting output source labels or overlapping cuts")
    if (
        not duration
        or {str(f.relative_to(out)) for f in (out / "clips").glob("*")} != paths
    ):
        raise ValueError("Unlisted or missing WAVs")
    return {
        "unique_pcm": len(hset),
        "source_recordings": len(sources),
        "paired_sources": sum(len(v) == 2 for v in sources.values()),
        "seconds": round(sum(duration) / RATE, 3),
        "min_seconds": round(min(duration) / RATE, 3),
        "max_seconds": round(max(duration) / RATE, 3),
        "selection": dict(selection),
        "post_selection_phone_review": dict(reviews),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--survey-data", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--posteriors", type=Path, required=True)
    parser.add_argument("--decoder-module", required=True, help="Installed local adapter exporting read_audio and ZipaCPU")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.survey_data.resolve(strict=True)
    out = args.output
    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error("Output must be an empty private directory")
    (out / "clips").mkdir(mode=0o700)
    decoder = importlib.import_module(args.decoder_module)
    read_audio = decoder.read_audio
    model = decoder.ZipaCPU(args.model_dir)
    symbols = {s: i for i, s in enumerate(model.inventory)}
    cache = args.posteriors.resolve(strict=True)
    skipped = Counter()
    count = defaultdict(Counter)
    selected = set()
    seen = set()
    total = 0
    rows = survey_rows(root, skipped)
    temp = out / "segments.jsonl.partial"
    with temp.open("x", encoding="utf8") as f:
        for row, path, text, ipa in rows:
            site = Path(row["path"]).parts[0]
            kind = row["task"]
            category = count[(site, kind)]
            category["eligible_rows"] += 1
            samples, _, _ = read_audio(path)
            if digest(samples.astype("<f4").tobytes()) != row["pcm_sha256"]:
                raise ValueError("Decoded waveform changed")
            spans, reason = choose(samples, kind)
            if not spans:
                skipped[reason] += 1
                continue
            # All boundaries are frozen before examining any reference IPA.
            parts = transcribed(ipa, symbols)
            probpath = cache / (row["pcm_sha256"] + ".npy")
            posterior = (
                np.load(probpath, allow_pickle=False)
                if probpath.is_file()
                else model.infer(samples)
            )
            if (
                posterior.ndim != 2
                or posterior.shape[1] != len(symbols)
                or not np.allclose(posterior.sum(1), 1, atol=1e-4)
            ):
                raise ValueError("Invalid acoustic cache")
            posterior = posterior.copy()
            posterior[:, 0] += posterior[:, 1:4].sum(1)
            posterior[:, 1:4] = 0
            source = digest(("survey-v1/" + row["audio_id"]).encode())[:28]
            group = site + "/" + row["speaker_bin"]
            cuts = []
            for left, right in spans:
                pcm = (
                    np.clip(np.rint(samples[left:right] * 32767), -32767, 32767)
                    .astype("<i2")
                    .tobytes()
                )
                cuts.append((pcm, digest(pcm)))
            if len({h for _, h in cuts}) != len(cuts) or any(
                h in seen for _, h in cuts
            ):
                skipped["identical_output_waveform"] += 1
                continue
            for i, (pcm, h) in enumerate(cuts, 1):
                relative = f"clips/{source}-{i}.wav"
                write_wav(out / relative, pcm)
                f.write(
                    json.dumps(
                        dict(
                            group=group,
                            site=site,
                            kind=kind,
                            text=text,
                            ipa=ipa,
                            path=relative,
                            source_key=source,
                            start_sample=int(spans[i - 1][0]),
                            end_sample=int(spans[i - 1][1]),
                            selection=reason,
                            phone_review=archive_phone_review(
                                posterior, *spans[i - 1], len(samples), parts, symbols
                            ),
                        ),
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                seen.add(h)
                category["segments"] += 1
                category["samples"] += len(pcm) // 2
            selected.add(source)
            total += len(cuts)
            category[reason] += len(cuts)
    verified = validate_output(out, temp)
    temp.rename(out / "segments.jsonl")
    summary = {
        "version": 4,
        "validation": verified,
        "training_performed": False,
        "label_status": "audio_only_selection_archive_ipa_not_listener_verified",
        "source_manifest_sha256": SURVEY_MANIFEST,
        "tool_sha256": filehash(Path(__file__)),
        "output_manifest_sha256": filehash(out / "segments.jsonl"),
        "source_recordings": len(selected),
        "segments": total,
        "exclusions": dict(skipped),
        "counts": [{"site": s, "kind": k, **v} for (s, k), v in sorted(count.items())],
    }
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    print(f"{total} segments from {len(selected)} source recordings", flush=True)


if __name__ == "__main__":
    main()
