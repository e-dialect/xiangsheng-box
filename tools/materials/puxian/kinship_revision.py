"""Puxian defaults for the common MaterialRevision preparation tool."""

import argparse
import json
from pathlib import Path

from tools.materials.common.kinship_revision import YOUNGER, prepare

# Only publicly documented historic scope decisions. No site IDs or readings.
SOURCE = "https://github.com/e-dialect/hinghwa-dict-web/pull/190"
POLICIES = {
    "闽.莆仙": {
        "evidence": SOURCE,
        "grandparents": True,
        "sisters": [
            {"text": "阿姨囝", "roles": [YOUNGER], "evidence": SOURCE + " wife-sister.note"}
        ],
        "required": {
            "father-older-brother-wife": ["阿姆"],
            "father-older-paternal-cousin-wife": ["阿姆"],
        },
        "placeholders_only": [
            "husband-older-brother-wife", "husband-younger-brother-wife"
        ],
        "unbound": {"wife-younger-brother-wife": ["阿妗囝"]},
        "conditions": {
            "son": {
                text: f"仅用于{rank}，排行未定时请先核对。"
                for text, rank in (("大囝", "长子"), ("长子", "长子"), ("细囝", "幼子"), ("尾囝", "幼子"))
            }
        },
    }
}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--policies", type=Path, help="Complete scoped policy JSON, replaces defaults")
    for option in ("base", "version", "sha256"):
        cli.add_argument("--" + option, required=True)
    args = cli.parse_args()
    if args.policies:
        args.policies = json.loads(args.policies.read_text(encoding="utf-8"))
    else:
        args.policies = POLICIES
    print(prepare(**vars(args)))
