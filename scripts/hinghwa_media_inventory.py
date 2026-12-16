#!/usr/bin/env python3
"""Stream an offline inventory of the current directory's media and material."""

import hashlib
import json
import os
import stat
import sys
from contextlib import ExitStack

KINDS = ("media", "material")
MAX_ENTRIES = 50_000
MAX_FILE_BYTES = 128 * 1024**2
MAX_TOTAL_BYTES = 4 * 1024**3
MAX_PATH_BYTES = 4096
MAX_DEPTH = 32
READ_BYTES = 256 * 1024


def signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def digest_file(parent, name, expected, max_bytes):
    descriptor = os.open(
        name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
    )
    with os.fdopen(descriptor, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or signature(before) != signature(expected):
            raise ValueError("file replaced during inventory")
        checksum = hashlib.sha256()
        size = 0
        while chunk := stream.read(READ_BYTES):
            size += len(chunk)
            if size > max_bytes or size > before.st_size:
                raise ValueError("file grew during inventory")
            checksum.update(chunk)
        if size != before.st_size or signature(os.fstat(stream.fileno())) != signature(
            before
        ):
            raise ValueError("file changed during inventory")
    return size, checksum.hexdigest()


class InventoryWriter:
    def __init__(self, stream, kinds):
        self.stream = stream
        self.checksum = hashlib.sha256()
        self.entries = 0
        self.bytes = 0
        self.skipped = 0
        self.counts = dict.fromkeys(kinds, 0)
        self.emit({"type": "header", "version": 1, "roots": list(kinds)})

    def emit(self, record):
        line = (json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8")
        self.stream.write(line)
        self.checksum.update(line)

    def walk(self, directory, kind, parents=()):
        before = os.fstat(directory)
        with os.scandir(directory) as entries:
            for entry in entries:
                self.entries += 1
                if self.entries > MAX_ENTRIES:
                    raise ValueError("entry limit exceeded")
                name = entry.name
                info = entry.stat(follow_symlinks=False)
                if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                    self.skipped += 1
                    continue
                parts = (*parents, name)
                relative = "/".join(parts)
                if (
                    len(parts) > MAX_DEPTH
                    or len(relative.encode("utf-8")) > MAX_PATH_BYTES
                    or "\\" in relative
                    or any(ord(char) < 32 or ord(char) == 127 for char in relative)
                ):
                    raise ValueError("unsupported relative path")
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(
                        name,
                        os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                        dir_fd=directory,
                    )
                    try:
                        if signature(os.fstat(child)) != signature(info):
                            raise ValueError("directory replaced during inventory")
                        self.walk(child, kind, parts)
                    finally:
                        os.close(child)
                    continue
                available = min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - self.bytes)
                if info.st_size > available:
                    raise ValueError("byte limit exceeded")
                size, digest = digest_file(directory, name, info, available)
                self.bytes += size
                self.counts[kind] += 1
                self.emit(
                    {
                        "type": "file",
                        "kind": kind,
                        "path": relative,
                        "size": size,
                        "sha256": digest,
                    }
                )
        if signature(os.fstat(directory)) != signature(before):
            raise ValueError("directory changed during inventory")

    def finish(self):
        self.emit(
            {
                "type": "footer",
                "counts": self.counts,
                "bytes": self.bytes,
                "skipped": self.skipped,
                "sha256": self.checksum.hexdigest(),
            }
        )
        self.stream.flush()


def main():
    if len(sys.argv) != 1:
        print(
            "用法：在旧版项目目录执行 python3 hinghwa_media_inventory.py",
            file=sys.stderr,
        )
        return 2
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
        with ExitStack() as opened:
            cwd = os.open(".", flags)
            opened.callback(os.close, cwd)
            roots = {}
            for kind in KINDS:
                try:
                    descriptor = os.open(kind, flags, dir_fd=cwd)
                except FileNotFoundError:
                    continue
                opened.callback(os.close, descriptor)
                roots[kind] = descriptor
            if not roots:
                raise ValueError("no inventory roots")
            writer = InventoryWriter(sys.stdout.buffer, roots)
            for kind, descriptor in roots.items():
                writer.walk(descriptor, kind)
            writer.finish()
    except (OSError, ValueError, AttributeError, NotImplementedError):
        print("旧站目录盘点失败，请检查目录可读性、文件变化或限额。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
