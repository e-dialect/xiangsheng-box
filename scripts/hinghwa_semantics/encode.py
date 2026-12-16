"""Generate a local numeric cache from public dictionary labels only."""

import argparse
import hashlib
import json
import re
from pathlib import Path
import numpy as np

def model_config(directory):
    path = directory / "models.json"
    if not path.is_file():
        raise ValueError("Supply models.json and local model files in --model-dir")
    models = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(models, dict) or len(models) != 2:
        raise ValueError("A two-encoder manifest is required")
    for key, item in models.items():
        if not re.fullmatch("[A-Za-z0-9_-]+", key):
            raise ValueError("Invalid local model directory")
        files = item.get("files", {})
        if "tokenizer.json" not in files or sum(name.endswith(".onnx") for name in files) != 1:
            raise ValueError("Pin the tokenizer and exactly one model graph per encoder")
        for name, checksum in files.items():
            if Path(name).name != name or not re.fullmatch("[a-f0-9]{64}", checksum):
                raise ValueError("Model files need a local basename and SHA-256")
    return models


def norm(rows):
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-8)


def encode_batch(texts, kind, directory, config):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    files = config["files"]
    for name, digest in files.items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Unverified local model " + name)
    tok = Tokenizer.from_file(str(directory / "tokenizer.json"))
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    tok.enable_truncation(max_length=48)
    opt = ort.SessionOptions()
    opt.inter_op_num_threads = 1
    opt.intra_op_num_threads = 3
    session = ort.InferenceSession(
        str(directory / next(k for k in files if k.endswith(".onnx"))),
        opt,
        providers=["CPUExecutionProvider"],
    )
    for i in range(0, len(texts), 48):
        chunk = texts[i : i + 48]
        ts = tok.encode_batch(chunk)
        mask = np.asarray([v.attention_mask for v in ts], dtype=np.int64)
        args = dict(
            input_ids=np.asarray([v.ids for v in ts], dtype=np.int64),
            attention_mask=mask,
            token_type_ids=np.zeros_like(mask),
        )
        hidden = session.run(["last_hidden_state"], args)[0]
        if config.get("pooling", "cls" if kind == "bge" else "mean") == "cls":
            pool = hidden[:, 0, :]
        else:
            m = mask.astype(np.float32)[:, :, None]
            pool = (hidden * m).sum(axis=1) / m.sum(axis=1)
        vec = norm(pool)
        if not np.isfinite(vec).all():
            raise ValueError("Non-finite vector")
        yield vec
        if i % 960 == 0:
            print(kind, i + len(chunk), len(texts), flush=True)


def embedding(rows, model_dir, kind, cache):
    arr = None
    index = {}
    cache.mkdir(parents=True, exist_ok=True)
    config = model_config(model_dir)[kind]
    key = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    path = cache / (kind + "-" + key + ".npz")
    if path.exists():
        with np.load(path, allow_pickle=False) as src:
            arr = src["vectors"]
            index = {t: i for i, t in enumerate(src["labels"].tolist())}
    missing = sorted(set(rows) - set(index), key=lambda t: (len(t), t))
    if missing:
        new = np.concatenate(list(encode_batch(missing, kind, model_dir / kind, config)))
        arr = np.concatenate((arr, new)) if arr is not None else new
        labels = list(index) + missing
        index = {t: i for i, t in enumerate(labels)}
        tmp = path.with_suffix(".tmp.npz")
        np.savez(tmp, vectors=arr, labels=np.array(labels))
        tmp.replace(path)
    return arr[[index[t] for t in rows]]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", type=Path, required=True)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    args = ap.parse_args()
    labels = json.loads(args.labels.read_text())
    for name in model_config(args.model_dir):
        print(
            name, embedding(labels, args.model_dir, name, args.cache).shape, flush=True
        )
