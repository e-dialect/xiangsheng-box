"""Rename operator-supplied MP3 files using the external transcription rules."""

import argparse
from pathlib import Path

from tools.materials.puxian.romanization import ipa_to_pinyin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    changes = []
    for source in sorted(args.folder.glob("*.mp3")):
        name = ipa_to_pinyin(source.stem)
        if not name or name != Path(name).name:
            parser.error("Invalid output basename")
        target = source.with_name(name + ".mp3")
        if source == target:
            continue
        changes.append((source, target))
    targets = [target for _, target in changes]
    if any(target.exists() for target in targets) or len(set(targets)) != len(targets):
        parser.error("Conflicting output paths")
    if args.apply:
        for source, target in changes:
            source.rename(target)
    print(f"{len(changes)} rename(s)")


if __name__ == "__main__":
    main()
