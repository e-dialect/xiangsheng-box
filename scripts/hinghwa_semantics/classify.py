"""Offline classification over published lexical labels, without data from accounts.

Run in a separate inference environment. A vote is a retrieval hint, not an
authorization to merge concepts or label a synonym.
"""

from pathlib import Path
import argparse, json, string, time, csv, random
from collections import defaultdict

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer


def inventory(filename):
    top = {}
    sub = defaultdict(dict)
    for line in filename.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, title, *tokens = line.split()
        if key.startswith("@"):
            root = key[1:]
            top[root] = title + "（" + "".join(tokens) + "）"
        else:
            sub[root][key] = title
    return top, sub


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--categories", type=Path, required=True)
    parser.add_argument("--words", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch", type=int, default=48)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    top, subs = inventory(args.categories)
    words = json.loads(args.words.read_text())[: args.limit]
    if not words or not all(isinstance(t, str) and t and len(t) <= 60 for t in words):
        raise ValueError("Invalid labels")
    if not torch.cuda.is_available():
        raise SystemExit("A free CUDA device is required")
    tok = AutoTokenizer.from_pretrained(
        args.model, local_files_only=True, padding_side="left", trust_remote_code=False
    )
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        local_files_only=True,
        device_map={"": "cuda:0"},
        torch_dtype=torch.bfloat16,
        attn_implementation="sdpa",
        trust_remote_code=False,
    )
    model.eval()
    started = time.time()
    with args.output.open(
        "x", encoding="utf-8", newline=""
    ) as f, torch.inference_mode():
        writer = csv.writer(f, delimiter="\t")

        def classify(keys, options, stage, sample, root):
            choices = list(options.items())
            if sample == 1:
                random.Random(27).shuffle(choices)
            choices.append(("other", "以上都不贴切或词义不清"))
            letters = string.ascii_uppercase[: len(choices)]
            encoded = [tok.encode(x, add_special_tokens=False) for x in letters]
            assert len(letters) == len(choices) and all(len(x) == 1 for x in encoded)
            ids = [x[0] for x in encoded]
            menu = "\n".join(i + " " + v for i, (_, v) in zip(letters, choices))
            prompt = (
                (
                    "你给汉语辞典的概念编主题索引。读者会从哪一栏目找到这个意思？选最直接的一类。勿按相同的字机械分类。"
                    if sample == 0
                    else "你在给中文词汇按语义分类。根据整个词语的实际含义而非字面联想，判断应放入哪个栏目。"
                )
                + "只回答对应的大写英文字母。"
                + ("当前大类为" + top[root] + "。" if root else "")
                + "\n"
                + menu
            )
            seq = sorted(keys, key=lambda ix: len(words[ix]))
            result = {}
            for n in range(0, len(seq), args.batch):
                chunk = seq[n : n + args.batch]
                texts = [
                    tok.apply_chat_template(
                        [
                            {"role": "system", "content": prompt},
                            {
                                "role": "user",
                                "content": "词语：" + words[ix] + "\n类别？",
                            },
                        ],
                        tokenize=False,
                        add_generation_prompt=True,
                    )
                    for ix in chunk
                ]
                inputs = tok(
                    texts, padding=True, add_special_tokens=False, return_tensors="pt"
                ).to("cuda")
                logits = (
                    model(**inputs, use_cache=False, logits_to_keep=1)
                    .logits[:, -1, :]
                    .float()
                )
                probs = logits[:, ids].softmax(-1)
                ranks = probs.topk(min(3, len(choices)), dim=-1)
                for ix, indices, values in zip(
                    chunk, ranks.indices.tolist(), ranks.values.tolist()
                ):
                    votes = [
                        (choices[i][0], round(val, 5))
                        for i, val in zip(indices, values)
                    ]
                    result[ix] = votes
                    writer.writerow(
                        [ix, stage, sample, root] + [v for pair in votes for v in pair]
                    )
                if n % 960 == 0:
                    print(
                        stage,
                        sample,
                        root,
                        n + len(chunk),
                        len(seq),
                        round(time.time() - started, 1),
                        flush=True,
                    )
                f.flush()
            return result

        broad = []
        for cycle in range(2):
            broad.append(classify(range(len(words)), top, "domain", cycle, ""))
        selected = defaultdict(list)
        for i in range(len(words)):
            primary = {p[i][0][0] for p in broad}
            for root in primary:
                if root != "other":
                    selected[root].append(i)
        for root in sorted(selected):
            for cycle in range(2):
                classify(selected[root], subs[root], "shelf", cycle, root)
    print("completed", len(words), round(time.time() - started, 1), flush=True)


if __name__ == "__main__":
    main()
