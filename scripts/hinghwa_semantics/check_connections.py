"""Review retrieval pairs and shelves with two constrained, reordered prompts."""

import argparse
import csv
import json
import random
import time
from pathlib import Path

RELATIONS = {
    "similar": "含义相同或十分接近",
    "contrast": "相反、成对或有明确对照关系",
    "family": "具体的同类事物，可一起学",
    "category": "一个是另一个的类别或组成部分",
    "context": "动作、对象或生活情境有直接明确的关联",
    "no": "意义疏远、仅有字面相似、缺少关联或难以判断",
}
REVIEW = {
    "yes": "意思明确属于这个栏目，读者会在此查找",
    "no": "牵强、仅部分沾边、词义含糊或不能确定",
}


def cases(manifest):
    words = manifest["catalog"]
    topics = {x["slug"]: x for x in manifest["topics"]}
    items = []
    for slug, row in topics.items():
        if not slug.startswith("official-"):
            continue
        path = row["title"]
        if row["parent"]:
            path = topics[row["parent"]]["title"] + "／" + path
        for code in row["members"]:
            items.append(["topic", words[code], path])
    for row in manifest["neighbors"]:
        a, b = sorted((words[row["source"]], words[row["target"]]))
        items.append(["pair", a, b])
    return [list(t) for t in sorted(set(map(tuple, items)))]


def prompt(stage, a, b, cycle):
    if stage == "topic":
        rules = (
            "根据词义检查汉语辞书的分类，不能只看字面。",
            "请审核词典目录的正确性，从词语整体的意义判断其归属。",
        )
        return rules[cycle], "词义：" + a + "\n栏目：" + b
    rules = (
        "只按汉语词义判断两个词或概念的语义关系。"
        "选最直接的一项。不靠字形、读音或泛泛联想，关联弱就选不相关。",
        "正在编写中文词典的相关词推荐。读完一个词，另一个词是否有具体而直接的语义联系？"
        "如果只是字面重合，或要绕几步才能联系，判为不相关。",
    )
    if cycle:
        a, b = b, a
    return rules[cycle], "甲：" + a + "\n乙：" + b


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--make-cases", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch", type=int, default=56)
    args = parser.parse_args()
    rows = json.loads(args.input.read_text(encoding="utf-8"))
    if args.make_cases:
        public = cases(rows)
        args.output.write_text(json.dumps(public, ensure_ascii=False), encoding="utf-8")
        print("review items", len(public))
        return
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if not all(
        s in {"topic", "pair"} and 0 < len(a) <= 40 and 0 < len(b) <= 80
        for s, a, b in rows
    ):
        raise ValueError("Unexpected public data")
    tokenizer = AutoTokenizer.from_pretrained(
        args.model, local_files_only=True, padding_side="left", trust_remote_code=False
    )
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        local_files_only=True,
        trust_remote_code=False,
        device_map={"": "cuda:0"},
        torch_dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    model.eval()
    clock = time.monotonic()
    with torch.inference_mode(), args.output.open(
        "x", encoding="utf-8", newline=""
    ) as output:
        writer = csv.writer(output, delimiter="\t")
        for key, menu in [("pair", RELATIONS), ("topic", REVIEW)]:
            seq = [i for i, r in enumerate(rows) if r[0] == key]
            seq.sort(key=lambda i: len(rows[i][1]) + len(rows[i][2]))
            for cycle in (0, 1):
                choices = list(menu)
                if cycle:
                    choices.reverse()
                letters = list("ABCDEFG"[: len(choices)])
                symbols = [
                    tokenizer.encode(x, add_special_tokens=False) for x in letters
                ]
                if any(len(x) != 1 for x in symbols):
                    raise ValueError("Model must have one token per letter")
                selected = [x[0] for x in symbols]
                options = "\n".join(
                    letter + " " + menu[choice]
                    for letter, choice in zip(letters, choices)
                )
                for offset in range(0, len(seq), args.batch):
                    idx = seq[offset : offset + args.batch]
                    prompts = []
                    for i in idx:
                        rules, question = prompt(*rows[i], cycle)
                        turns = [
                            {
                                "role": "system",
                                "content": rules + "回答一个大写字母。\n" + options,
                            },
                            {"role": "user", "content": question},
                        ]
                        prompts.append(
                            tokenizer.apply_chat_template(
                                turns, tokenize=False, add_generation_prompt=True
                            )
                        )
                    batch = tokenizer(
                        prompts,
                        padding=True,
                        return_tensors="pt",
                        add_special_tokens=False,
                    ).to("cuda")
                    scores = (
                        model(**batch, use_cache=False, logits_to_keep=1)
                        .logits[:, -1, selected]
                        .float()
                    )
                    values, indices = scores.softmax(-1).max(dim=-1)
                    for i, x, amount in zip(idx, indices.tolist(), values.tolist()):
                        writer.writerow((i, cycle, choices[x], round(amount, 5)))
                    if offset % (args.batch * 18) == 0:
                        print(
                            key,
                            cycle,
                            offset + len(idx),
                            len(seq),
                            round(time.monotonic() - clock, 1),
                            flush=True,
                        )
                output.flush()
    print("complete", len(rows), round(time.monotonic() - clock, 1))


if __name__ == "__main__":
    main()
