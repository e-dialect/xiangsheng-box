"""One optional private, host-local slot for derived public BM25 postings.

The file is sensitive like the database. Never use a shared or untrusted
directory. Reproject the live documents on every load: the slot contains no
entry IDs, source strings, graph, credentials, requests or executable objects.
"""

from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from struct import Struct
import sys
from time import monotonic, sleep

from django.db import connection

from .bm25_index import BM25Index, POST, TERM
from .revision import revision

_LIMIT = 8_000_000
_HEADER = Struct("<32s32s32sII4Q")


def _open(directory):
    folder = Path(directory)
    info = folder.lstat()
    if not folder.is_absolute() or not S_ISDIR(info.st_mode) or not _private(info):
        return None
    fd = os.open(folder / "postings.v1", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not S_ISREG(info.st_mode) or not _private(info) or info.st_nlink != 1:
            return None
        stream = os.fdopen(fd, "r+b", buffering=0)
        fd = None
        return stream
    finally:
        if fd is not None:
            os.close(fd)


def _lock(slot, wait=False):
    import fcntl

    deadline = monotonic() + 1.5
    while True:
        try:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if not wait or monotonic() >= deadline:
                return False
            sleep(0.02)


def _private(info):
    return info.st_uid == os.geteuid() and not info.st_mode & 0o077


def _read(stream, key):
    size = os.fstat(stream.fileno()).st_size
    if not _HEADER.size < size <= _LIMIT:
        return None
    raw = stream.read(_HEADER.size)
    if len(raw) != _HEADER.size:
        return None
    version, signature, digest, terms, rows, *lengths = _HEADER.unpack(raw)
    if version != key or not terms or not rows or terms % TERM.size or rows % POST.size:
        return None
    # Hash lengths and data together, including the document signature.
    if size != _HEADER.size + 65536 * 4 + terms + rows:
        return None
    data = stream.read(size - _HEADER.size)
    check = sha256(raw[:64] + raw[96:])
    check.update(data)
    if len(data) != size - _HEADER.size or check.digest() != digest:
        return None
    return signature, lengths, terms, memoryview(data)


def _write(stream, key, signature, index):
    p = index.postings
    parts = (memoryview(p.bins).cast("B"), p.terms, p.rows)
    if _HEADER.size + sum(map(len, parts)) > _LIMIT:
        return False
    sizes = (len(p.terms), len(p.rows), *index.lengths)
    raw = _HEADER.pack(key, signature, b"", *sizes)
    check = sha256(raw[:64] + raw[96:])
    for part in parts:
        check.update(part)
    stream.seek(0)
    stream.truncate()
    for part in (_HEADER.pack(key, signature, check.digest(), *sizes), *parts):
        if stream.write(part) != len(part):
            return False  # A short or interrupted write is a miss on the next open.
    return True


def _key(scope, version):
    # Bump the format when tokenization or packed layout changes.
    identity = (
        "bm25-v1",
        sys.byteorder,
        str(connection.settings_dict["NAME"]),
        sorted(scope),
    )
    return sha256(version + repr(identity).encode()).digest()


def prepare_station(station):
    """Build outside the file lock. A service request never waits for tokenization."""
    from lexicon.credits import public_credits
    from siteconfig.stations import root_for, station_query_scope

    directory = os.environ.get("BOX_SEARCH_POSTINGS_DIR")
    if not directory or os.name != "posix":
        raise ValueError("需要显式设置本机私有 BOX_SEARCH_POSTINGS_DIR")
    if connection.in_atomic_block or not connection.get_autocommit():
        raise ValueError("请在资料事务提交后运行")
    version = revision()
    if version is None:
        raise ValueError("缺少有效的 SQLite 公开资料版本")
    root = root_for(station)
    if root is None:
        raise ValueError("仅支持有明确方言根的站点")
    scope = frozenset(root.descendant_ids())
    slot = _open(directory)
    if slot is None:
        raise ValueError("倒排目录或文件不满足私有权限要求")
    with slot:
        key = _key(scope, version)
        fingerprint = sha256()
        with station_query_scope(scope), public_credits(scope):
            index = BM25Index.build(scope, fingerprint=fingerprint)
        if not _lock(slot):
            raise ValueError("倒排文件正被使用，请稍后重试")
        if revision() != version:
            raise ValueError("构建时公开资料已变化，请重新准备")
        signature = fingerprint.digest()
        if not _write(slot, key, signature, index):
            slot.truncate(0)
            raise ValueError("倒排超过容量或写入不完整")
        del index
        slot.seek(0)
        saved = _read(slot, key)
        if not saved or saved[0] != signature or revision() != version:
            slot.truncate(0)
            raise ValueError("回读校验失败或资料版本已变化，请重新准备")
        return os.fstat(slot.fileno()).st_size


def shared_build(scope, version, graph):
    directory = os.environ.get("BOX_SEARCH_POSTINGS_DIR")
    if (
        not directory
        or not scope
        or version is None
        or os.name != "posix"
        or connection.in_atomic_block
        or not connection.get_autocommit()
    ):
        return BM25Index.build(scope, graph=graph)
    try:
        slot = _open(directory)
    except OSError:
        slot = None
    if slot is None:
        return BM25Index.build(scope, graph=graph)
    with slot:
        if revision() != version:
            return None  # Catalog retries without the stale graph or slot.
        key = _key(scope, version)
        try:
            leader = _lock(slot)
            cached = _read(slot, key) if leader else None
            if leader and cached is None:
                # Drop stale data even if the replacement exceeds our budget.
                slot.truncate(0)
        except OSError:
            return BM25Index.build(scope, graph=graph)
        if cached is not None:
            slot.close()
        # While the writer tokenizes, other workers can independently project
        # the current public rows. Only the final transfer needs to wait.
        fingerprint = sha256()
        index = BM25Index.build(
            scope,
            graph=graph,
            fingerprint=fingerprint,
            replay=not leader or cached is not None,
        )
        if not leader:
            try:
                if _lock(slot, wait=True):
                    cached = _read(slot, key)
            except OSError:
                pass
            slot.close()
        if revision() != version:
            return None
        if leader and cached is None:
            try:
                _write(slot, key, fingerprint.digest(), index)
            except OSError:
                pass
            return index
        if not cached or cached[0] != fingerprint.digest():
            # Never bind ordinal postings to a different public document stream.
            del index, cached
            return BM25Index.build(scope)
        _, index.lengths, terms, data = cached
        p = index.postings
        boundary = len(p.bins) * p.bins.itemsize
        p.bins = data[:boundary].cast("I")
        p.terms = data[boundary : boundary + terms]
        p.rows = data[boundary + terms :]
        return index
