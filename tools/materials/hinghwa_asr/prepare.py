"""Build anonymous, grouped CTC examples. Keep all intermediates private.

Use on the data owner's computer. There is no speaker or word identifier in the
feature files. The features themselves remain restricted speech data.
"""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import wave

import numpy as np

TOOLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS), str(TOOLS.parents[1] / "backend/guantou")]
from evaluate_hinghwa_phones import city_clips
from heritage.phone_engine import (
    FILES,
    NoSignal,
    PhoneEngine,
    log_mel,
    phones,
    source_segments,
    speech_window,
)

FEATURE = "/Transpose_1_output_0"
SPLITS = ("train", "validation", "test")


def encoder_graph(folder):
    import onnx

    root = Path(folder)
    for name, value in FILES.items():
        with (root / name).open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != value:
                raise ValueError("Checkpoint mismatch")
    graph = onnx.load(root / "model.int8.onnx")
    graph.graph.output.append(
        onnx.helper.make_tensor_value_info(
            FEATURE, onnx.TensorProto.FLOAT, ["N", "T", 512]
        )
    )
    return graph


def key_split(key):
    # The same segmental target with different original tones stays together.
    bucket = (
        int.from_bytes(hashlib.sha256(("pxm-v1/" + key).encode()).digest()[:2], "big")
        % 10
    )
    return 2 if bucket == 0 else 1 if bucket == 1 else 0


def read_wave(root, row):
    path = (root / row["path"]).resolve(strict=True)
    if not path.is_relative_to(root.resolve(strict=True)):
        raise ValueError("Path outside audio directory")
    with wave.open(str(path), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (
            1,
            2,
            16000,
        ):
            raise ValueError("Expect mono PCM16 at 16 kHz")
        return stream.readframes(stream.getnframes())


def clips(args, engine, counts):
    if args.corpus == "city":
        for _, kind, transcription, pcm in city_clips(args.data, engine, phones):
            if kind != "syllable":
                continue
            target = tuple(engine.symbols[t] for t in transcription)
            yield key_split(transcription), pcm, target
        return
    groups = {}
    for part, split in enumerate(SPLITS):
        if args.corpus == "survey" and part:
            break
        path = args.data / (
            "segments.jsonl" if args.corpus == "survey" else split + ".jsonl"
        )
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if args.corpus == "survey":
                # Cross-recording generalization. Never tune on the Chengguan
                # field archive. Keep every repetition in one partition.
                if row["site"] not in os.environ["BOX_SURVEY_TRAIN_POINTS"].split(","):
                    raise ValueError("Review split for new survey site")
                fold = 2 if row["site"] == os.environ["BOX_SURVEY_HOLDOUT"] else key_split(row["text"])
                group = row["source_key"]
            else:
                if (
                    row["split"] != split
                    or row["label_source"] != "legacy_recording_transcription"
                ):
                    raise ValueError("Use the individual recording annotation only")
                fold, group = part, row["uploader_group"]
            if not group or groups.setdefault(group, fold) != fold:
                raise ValueError("Recording group spans partitions")
            target = phones(row["ipa"], engine.symbols)
            if not target or not source_segments(row["ipa"]):
                counts["invalid_label"] += 1
                continue
            yield fold, read_wave(args.data, row), target


def extract(args):
    import onnxruntime as ort

    counts = Counter()
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = opt.inter_op_num_threads = 1
    base = PhoneEngine(args.model)
    encoder = ort.InferenceSession(
        encoder_graph(args.model).SerializeToString(),
        opt,
        providers=["CPUExecutionProvider"],
    )
    features, targets, sizes, ids, mel, partitions = [], [], [], [], [], []
    seen = {}
    for split, pcm, target in clips(args, base, counts):
        if args.holdout_only and split != 2:
            continue
        code = hashlib.sha256(pcm).digest()
        if code in seen:
            if seen[code] != (split, target):
                raise ValueError("Duplicate PCM with different split or label")
            counts["duplicate"] += 1
            continue
        seen[code] = split, target
        try:
            wav = speech_window(np.frombuffer(pcm, "<i2").astype(np.float32) / 32768)
            x = log_mel(wav)
        except NoSignal:
            counts["audio_rejected"] += 1
            continue
        matrix, lengths = encoder.run(
            [FEATURE, "log_probs_len"],
            {"x": x[None], "x_lens": np.array([len(x)], np.int64)},
        )
        f = matrix[0, : int(lengths[0])]
        if len(f) < len(target) + sum(a == b for a, b in zip(target, target[1:])):
            counts["too_short"] += 1
            continue
        if not np.isfinite(f).all() or np.max(np.abs(f)) > 60000:
            raise ValueError("Check features")
        features.append(f.astype(np.float16))
        # Same size, stride and centering as in the optional mel-only decoder.
        mel.append(x[3 : 3 + 2 * len(f) : 2].astype(np.float16))
        sizes.append([len(f), len(target)])
        targets.extend(target)
        partitions.append(split)
        ids.append(np.frombuffer(code, dtype=np.uint8))
        counts[SPLITS[split]] += 1
        if len(sizes) % 400 == 0:
            print(len(sizes), flush=True)
    if not sizes:
        raise ValueError("No usable speech")
    args.out.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    np.savez(
        args.out,
        embeddings=np.vstack(features),
        mel=np.vstack(mel),
        targets=np.array(targets, np.uint8),
        lengths=np.array(sizes, np.int32),
        group=np.array(partitions, np.uint8),
        fingerprints=np.stack(ids),
    )
    print(
        json.dumps(
            {
                "corpus": args.corpus,
                "rows": counts,
                "frames": sum(r[0] for r in sizes),
                "sha256": hashlib.sha256(args.out.read_bytes()).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--corpus", choices=["city", "legacy", "survey"], required=True)
    p.add_argument("--holdout-only", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    extract(p.parse_args())
