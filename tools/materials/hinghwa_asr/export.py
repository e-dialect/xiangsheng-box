"""Join a trained head to a frozen encoder. Emit an ordinary CPU ONNX model.

No training data or per-recording features are serialized. log_probs_len and
the original token order are retained for the conditionally enabled decoder.
"""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import time

import numpy as np
import onnx
import onnxruntime as ort
import torch

from .prepare import encoder_graph, FEATURE, FILES
from .train import restore


class Head(torch.nn.Module):
    def __init__(self, model, standalone):
        super().__init__()
        self.model = model
        self.standalone = standalone

    def forward(self, frames, x_lens):
        if self.standalone:
            frames = frames[:, 3:-5:2]
        scores = self.model(frames, torch.ones_like(frames[:, :, :1]))
        return (scores, (x_lens - 7) // 2) if self.standalone else scores


def graph_for(checkpoint, source):
    model, report = restore(checkpoint)
    standalone = report["config"]["feature"] == "mel"
    head = Head(model, standalone).eval()
    sample = torch.zeros((1, 64, 80 if standalone else 512))
    memory = io.BytesIO()
    names = ["x", "x_lens"] if standalone else [FEATURE, "unused"]
    outputs = ["pxm_probs", "log_probs_len"] if standalone else ["pxm_probs"]
    torch.onnx.export(
        head,
        (sample, torch.tensor([64])),
        memory,
        opset_version=13,
        input_names=names,
        output_names=outputs,
        dynamic_axes={names[0]: {1: "frames"}, "pxm_probs": {1: "frames_out"}},
        do_constant_folding=True,
    )
    graph = onnx.load_model_from_string(memory.getvalue())
    original = encoder_graph(source)
    if not standalone:
        # Original lengths stay available. Discard the old CTC classifier
        # (including its weights) and the training-only feature output.
        prob_output = graph.graph.output[0]
        prefix = "pxm_ctc/"
        for item in graph.graph.initializer:
            item.name = prefix + item.name
        for node in graph.graph.node:
            node.name = prefix + node.name
            for i, v in enumerate(node.input):
                if v and v != FEATURE:
                    node.input[i] = prefix + v
            for i, v in enumerate(node.output):
                if v and v != prob_output.name:
                    node.output[i] = prefix + v
        # Keep the encoder intact. ONNX If branches may capture root-scope
        # constants without listing them as inputs to the If node.
        cut = (
            next(i for i, n in enumerate(original.graph.node) if FEATURE in n.output)
            + 1
        )
        removed = original.graph.node[cut:]
        if not removed or any(
            not (n.name.startswith("/ctc_output/") or n.name.startswith(FEATURE))
            for n in removed
        ):
            raise ValueError("Unexpected encoder layout")
        removed_inputs = {v for n in removed for v in n.input}
        retained_inputs = {v for n in original.graph.node[:cut] for v in n.input}
        params = [
            item
            for item in original.graph.initializer
            if item.name not in removed_inputs - retained_inputs
        ]
        sizes = original.graph.output[1]
        del original.graph.node[cut:]
        del original.graph.initializer[:]
        del original.graph.output[:]
        original.graph.node.extend(graph.graph.node)
        original.graph.initializer.extend(params)
        original.graph.initializer.extend(graph.graph.initializer)
        original.graph.output.extend([prob_output, sizes])
        graph = original
    graph.doc_string = (
        "Hinghwa short-speech CTC. Single clip only, 16 kHz, tone-free phoneme search."
    )
    graph.producer_name = "xiangsheng-box"
    onnx.helper.set_model_props(
        graph,
        {
            "base": (
                "AnySpeech ZIPA Small CR-CTC 300k (CC BY 4.0), modified CTC projection for Puxian"
                if not standalone
                else "Hinghwa mel CTC, ZIPA phone vocabulary"
            ),
            "source": "https://huggingface.co/anyspeech/zipa-small-crctc-300k",
            "base_sha256": FILES["model.int8.onnx"],
            "head_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
        },
    )
    onnx.checker.check_model(graph)
    return graph, model, report


def run(args):
    graph, model, report = graph_for(args.checkpoint, args.model)
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1

    def session(message):
        return ort.InferenceSession(
            message.SerializeToString(), options, providers=["CPUExecutionProvider"]
        )

    joined = session(graph)
    standalone = report["config"]["feature"] == "mel"
    upstream = None if standalone else session(encoder_graph(args.model))
    max_diff = 0.0
    rng = np.random.default_rng(37)
    with torch.inference_mode():
        for length in (27, 64, 99, 100, 237, 500):
            x = rng.uniform(-13, 1, (1, length, 80)).astype(np.float32)
            inputs = {"x": x, "x_lens": np.array([length], np.int64)}
            features = (
                x[:, 3:-5:2] if standalone else upstream.run([FEATURE], inputs)[0]
            )
            predicted, sizes = joined.run(None, inputs)
            expected = model(
                torch.from_numpy(features), torch.ones((1, features.shape[1], 1))
            ).numpy()
            if predicted.shape != expected.shape or int(sizes[0]) != features.shape[1]:
                raise ValueError("Wrong CTC output dimensions")
            max_diff = max(max_diff, float(np.abs(expected - predicted).max()))
    if max_diff > 0.001:
        raise ValueError(f"ONNX check failed with error {max_diff}")
    starts = []
    for i in range(32):
        start = time.perf_counter()
        joined.run(None, {"x": x[:, :100], "x_lens": np.array([100], np.int64)})
        if i >= 2:
            starts.append((time.perf_counter() - start) * 1000)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = args.out / "puxian-ctc.onnx"
    onnx.save_model(graph, target)
    shutil.copyfile(args.model / "tokens.txt", args.out / "tokens.txt")
    report.update(
        max_error=max_diff,
        cpu_ms_p50_p95=np.percentile(starts, [50, 95]).tolist(),
        bytes=target.stat().st_size,
        sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
    )
    (args.out / "export.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--checkpoint", type=Path, required=True)
    run(p.parse_args())
