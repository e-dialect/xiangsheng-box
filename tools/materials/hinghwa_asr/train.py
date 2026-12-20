"""Train a short-utterance Puxian CTC head. Only development scores select weights.

Requires numpy and torch. Input is one or more owner-private .npz files from
prepare.py. No input text, site code, phonetic rewrites or speaker conditioning.
"""

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import time

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn


class Block(nn.Module):
    def __init__(self, width, dilation, dropout):
        super().__init__()
        self.norm = nn.LayerNorm(width)
        self.conv = nn.Conv1d(width, width, 3, dilation=dilation, padding=dilation)
        self.out = nn.Linear(width, width)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x, mask):
        h = (self.norm(x) * mask).transpose(1, 2)
        h = self.conv(h).transpose(1, 2)
        return x + self.dropout(self.out(F.gelu(h)))


class AcousticHead(nn.Module):
    def __init__(self, feature="embeddings", width=160, depth=4, dropout=0.25):
        super().__init__()
        dim = 512 if feature == "embeddings" else 80
        self.start = nn.Sequential(
            nn.LayerNorm(dim), nn.Dropout(dropout), nn.Linear(dim, width)
        )
        self.blocks = nn.ModuleList(
            Block(width, 2 ** (i % 3), dropout) for i in range(depth)
        )
        self.end = nn.Sequential(
            nn.LayerNorm(width), nn.Dropout(dropout), nn.Linear(width, 127)
        )
        with torch.no_grad():
            self.end[-1].bias[0] = 3.8

    def forward(self, x, mask):
        x = self.start(x)
        for block in self.blocks:
            x = block(x, mask)
        return self.end(x).log_softmax(-1)


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        old, row = row, [i]
        for j, y in enumerate(b):
            row.append(min(old[j] + (x != y), old[j + 1] + 1, row[-1] + 1))
    return row[-1]


def collapse(tokens):
    return [x for i, x in enumerate(tokens) if x > 3 and (i == 0 or x != tokens[i - 1])]


def dataset(files, feature):
    groups = defaultdict(list)
    used = {}
    for path in files:
        with np.load(path, allow_pickle=False) as data:
            xs, ys = data[feature], data["targets"]
            sizes, folds, ids = data["lengths"], data["group"], data["fingerprints"]
        if (
            sizes.sum(axis=0).tolist() != [len(xs), len(ys)]
            or len(folds) != len(sizes)
            or len(ids) != len(sizes)
        ):
            raise ValueError("Feature lengths do not match")
        if not np.isfinite(xs).all() or ys.min() < 4 or ys.max() >= 127:
            raise ValueError("Invalid feature or vocabulary")
        p = q = 0
        for (n, m), split, key in zip(sizes.tolist(), folds.tolist(), ids):
            x, y = xs[p : p + n], ys[q : q + m]
            p += n
            q += m
            key = key.tobytes()
            if key in used:
                if used[key] != (split, y.tobytes()):
                    raise ValueError("PCM overlap across datasets")
                continue
            used[key] = split, y.tobytes()
            if split not in (0, 1, 2) or m <= 0 or n < m:
                raise ValueError("Unexpected split")
            groups[split].append((x, y, path.stem))
    return groups


def batches(rows, size, device, training=False):
    rows = sorted(
        rows, key=lambda r: len(r[0]) * (random.uniform(0.55, 1.45) if training else 1)
    )
    order = list(range(0, len(rows), size))
    if training:
        random.shuffle(order)
    for i in order:
        block = rows[i : i + size]
        lengths = [len(r[0]) for r in block]
        maxlen = max(lengths)
        raw = np.zeros((len(block), maxlen, block[0][0].shape[-1]), dtype=np.float32)
        for n, (feature, _, _) in enumerate(block):
            raw[n, : len(feature)] = feature
        x = torch.from_numpy(raw).to(device)
        mask = (
            (
                torch.arange(maxlen, device=device)[None, :]
                < torch.tensor(lengths, device=device)[:, None]
            )
            .unsqueeze(-1)
            .float()
        )
        if training:
            # Channel and short time masks. Preserve short syllables.
            x = x * (torch.rand((len(block), 1, x.shape[-1]), device=device) > 0.06)
            x = x * (torch.rand((len(block), maxlen, 1), device=device) > 0.045)
        yield block, x, mask, lengths


@torch.inference_mode()
def score(model, rows, device):
    model.eval()
    result = defaultdict(lambda: [0, 0, 0, 0])
    for block, x, mask, lengths in batches(rows, 64, device):
        pred = model(x, mask).argmax(-1).tolist()
        for (_, y, source), sequence, n in zip(block, pred, lengths):
            guess = collapse(sequence[:n])
            truth = y.tolist()
            d = distance(truth, guess)
            stats = result[source]
            stats[0] += 1
            stats[1] += int(guess == truth)
            stats[2] += len(truth)
            stats[3] += d
    return {
        k: {
            "n": n,
            "exact": hits,
            "phones": length,
            "errors": err,
            "per": round(err / length, 5),
        }
        for k, (n, hits, length, err) in result.items()
    }


def fit(args):
    torch.set_num_threads(2)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = args.device
    if device == "cuda":
        torch.cuda.set_per_process_memory_fraction(0.065)
        print(torch.cuda.get_device_name(0), torch.__version__, flush=True)
    groups = dataset(args.inputs, args.feature)
    if not groups[0] or not groups[1]:
        raise ValueError("Training and validation splits required")
    config = dict(
        feature=args.feature, width=args.width, depth=args.depth, dropout=args.dropout
    )
    model = AcousticHead(**config).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.03)
    steps = (len(groups[0]) + args.batch - 1) // args.batch
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        opt,
        max_lr=args.lr,
        epochs=args.epochs,
        steps_per_epoch=steps,
        pct_start=0.125,
        div_factor=5,
        final_div_factor=20,
    )
    report = {
        "config": config,
        "seed": args.seed,
        "epochs": args.epochs,
        "batch": args.batch,
        "lr": args.lr,
        "inputs": {
            p.stem: hashlib.sha256(p.read_bytes()).hexdigest() for p in args.inputs
        },
        "sizes": {k: len(v) for k, v in groups.items()},
        "parameters": sum(p.numel() for p in model.parameters()),
        "torch": str(torch.__version__),
    }
    print(json.dumps(report), flush=True)
    best = None
    started = time.time()
    for epoch in range(args.epochs):
        model.train()
        losses = []
        for block, x, mask, lengths in batches(groups[0], args.batch, device, True):
            target = torch.as_tensor(
                np.concatenate([y for _, y, _ in block]),
                device=device,
                dtype=torch.long,
            )
            pred = model(x, mask)
            loss = F.ctc_loss(
                pred.transpose(0, 1),
                target,
                lengths,
                [len(y) for _, y, _ in block],
                blank=0,
                reduction="mean",
                zero_infinity=True,
            )
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(
                model.parameters(), 5.0, error_if_nonfinite=True
            )
            opt.step()
            schedule.step()
            losses.append(loss.detach())
        val = score(model, groups[1], device)
        metric = sum(item["per"] for item in val.values()) / len(val)
        if best is None or metric < best:
            best = metric
            report.update(epoch=epoch + 1, validation=val, macro_per=metric)
            tmp = args.out.with_suffix(".part")
            # Named floating arrays only. Loading a checkpoint never executes pickle.
            with tmp.open("wb") as fp:
                np.savez(
                    fp,
                    **{
                        k: v.detach().cpu().numpy()
                        for k, v in model.state_dict().items()
                    },
                    _report=np.frombuffer(
                        json.dumps(report, sort_keys=True).encode(), np.uint8
                    )
                )
            tmp.replace(args.out)
        if epoch % 5 == 0 or epoch == args.epochs - 1:
            print(
                epoch + 1,
                round(torch.stack(losses).mean().item(), 3),
                val,
                "best",
                report["epoch"],
                round(best, 4),
                round(time.time() - started, 1),
                flush=True,
            )
    print(json.dumps(report, sort_keys=True), flush=True)


def restore(path):
    with np.load(path, allow_pickle=False) as z:
        report = json.loads(z["_report"].tobytes())
        model = AcousticHead(**report["config"])
        model.load_state_dict(
            {k: torch.from_numpy(z[k]) for k in z.files if k != "_report"}
        )
    return model.eval(), report


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--inputs", nargs="+", type=Path, required=True)
    p.add_argument("--feature", choices=["mel", "embeddings"], default="embeddings")
    p.add_argument("--device", default="cuda", choices=["cpu", "cuda"])
    p.add_argument("--epochs", type=int, default=42)
    p.add_argument("--seed", type=int, default=337)
    p.add_argument("--width", type=int, default=160)
    p.add_argument("--depth", type=int, default=4)
    p.add_argument("--dropout", type=float, default=0.25)
    p.add_argument("--batch", type=int, default=48)
    p.add_argument("--lr", type=float, default=0.0018)
    p.add_argument("--out", type=Path, required=True)
    fit(p.parse_args())
