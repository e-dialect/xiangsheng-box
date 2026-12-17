"""Prepare the authorised external Hinghwa legacy cohort locally.

Explicit fetch operation (HTTPS public audio only):
  python prepare_hinghwa_legacy_audio.py fetch --catalogue catalogue.sqlite3 --output ./legacy
Offline preparation (no requests or training service calls):
  python prepare_hinghwa_legacy_audio.py prepare --catalogue catalogue.sqlite3 \
    --upload-snapshot old-site.sqlite3 --ffmpeg /path/to/ffmpeg --output ./legacy

The catalogue must already be an approved public snapshot with the original
recording evidence and configured dictionary edition. Keep the optional old
upload snapshot and local asset key in the owner's workspace. Preparation
reads only visibility-qualified anonymous grouping inputs from that snapshot.
The training and evaluation outputs contain no original URLs or account ids.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import csv
import hashlib
import hmac
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import tempfile
import subprocess
import threading
import time
from urllib.parse import unquote, urlsplit
import wave

CATALOGUE: Path
DEST: Path
OLD_SITE: Path
FFMPEG: Path
WAV: Path

TOTAL: int
MAX_BYTES = 10 * 1024 * 1024
HEADERS = {"Accept-Encoding": "identity"}
SYSTEM = "hinghwa-dict-backend"
LOCK = threading.Lock()
NEXT = 0.0
LOCAL = threading.local()


def readonly(path):
    resolved = path.resolve(strict=True)
    return sqlite3.connect(resolved.as_uri() + "?mode=ro&immutable=1", uri=True)


def checked_url(value):
    parsed = urlsplit(value)
    path = unquote(parsed.path)
    if (
        parsed.scheme != "https"
        or parsed.netloc != os.environ["BOX_AUDIO_HOST"]
        or parsed.query
        or parsed.fragment
        or not path.startswith("/")
        or len(path) <= 1
        or any(ord(c) < 32 for c in path)
        or "\\" in path
        or "//" in path
        or any(component in (".", "..") for component in path.split("/"))
    ):
        raise ValueError("Unexpected URL outside the verified public audio origin")
    return value


def rows():
    with closing(readonly(CATALOGUE)) as database:
        data = database.execute(
            """
            SELECT r.id, r.audio_url
            FROM guantou_recording r
            JOIN guantou_legacyimportrecord l ON l.target_id=r.id AND l.target_model='guantou.Recording'
                 AND l.source_system=? AND l.source_table='word_pronunciation'
            WHERE r.visibility=1 AND r.status='published'
                  AND CAST(json_extract(r.metadata,'$.legacy.id') AS TEXT)=l.source_id
                  AND json_extract(r.metadata,'$.legacy.system')=l.source_system
                  AND json_extract(r.metadata,'$.legacy.table')=l.source_table
                  AND EXISTS (SELECT 1 FROM guantou_evidencelink link
                      JOIN guantou_evidencerecord e ON e.id=link.evidence_id
                      WHERE link.recording_id=r.id AND e.source_type='legacy'
                        AND json_extract(e.source_metadata,'$.system')=l.source_system
                        AND json_extract(e.source_metadata,'$.table')=l.source_table
                        AND CAST(json_extract(e.source_metadata,'$.id') AS TEXT)=l.source_id
                        AND json_extract(e.source_metadata,'$.visibility')=1)
            ORDER BY r.id
            """,
            (SYSTEM,),
        ).fetchall()
    if (
        len(data) != TOTAL
        or len({x[1] for x in data}) != TOTAL
        or len({x[0] for x in data}) != TOTAL
    ):
        raise ValueError("Unexpected count of verified public legacy clips")
    return [(key, checked_url(url)) for key, url in data]


def ensure_dest():
    DEST.mkdir(mode=0o700, exist_ok=True)
    info = DEST.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or stat.S_IMODE(info.st_mode) != 0o700
        or info.st_uid != os.geteuid()
    ):
        raise ValueError("Expected a private real legacy directory")


def private_info(path):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_IMODE(info.st_mode) != 0o600
        or info.st_uid != os.geteuid()
        or info.st_nlink != 1
    ):
        raise ValueError("Expected a private regular data asset")
    return info


def asset_key():
    path = DEST / ".asset-key"
    try:
        with path.open("xb") as stream:
            stream.write(secrets.token_bytes(32))
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        pass
    private_info(path)
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError("Invalid local asset key")
    return key


def clip_path(key, record_id):
    name = hmac.new(
        key, f"public-asset:{record_id}".encode(), hashlib.sha256
    ).hexdigest()[:24]
    return DEST / f"{name}.audio"


def audio_magic(b):
    return (
        b.startswith((b"ID3", b"RIFF", b"fLaC", b"OggS", b"\x1aE\xdf\xa3"))
        or (len(b) > 2 and b[0] == 0xFF and b[1] & 0xE0 == 0xE0)
        or b[4:8] == b"ftyp"
    )


def pace():
    global NEXT
    with LOCK:
        time.sleep(max(0, NEXT - time.monotonic()))
        NEXT = time.monotonic() + 0.28


def fetch_one(key, record_id, url):
    import requests

    checked_url(url)
    path = clip_path(key, record_id)
    try:
        size = private_info(path).st_size
        with path.open("rb") as stream:
            if size <= MAX_BYTES and size >= 100 and audio_magic(stream.read(32)):
                return "existing"
        return "invalid_existing"
    except FileNotFoundError:
        pass
    if not getattr(LOCAL, "session", None):
        LOCAL.session = requests.Session()
        LOCAL.session.trust_env = False  # no netrc, proxy, or user CA settings
    session = LOCAL.session
    for attempt in range(3):
        pace()
        session.cookies.clear()
        stage = None
        try:
            with session.get(
                url,
                headers=HEADERS,
                stream=True,
                allow_redirects=False,
                timeout=(7, 16),
            ) as response:
                if response.status_code in (429, 502, 503, 504):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if response.status_code != 200:
                    return f"http_{response.status_code}"
                content = (
                    response.headers.get("Content-Type", "")
                    .partition(";")[0]
                    .strip()
                    .lower()
                )
                if not (
                    content.startswith("audio/")
                    or content in {"application/octet-stream", "video/mp4"}
                ):
                    return "non_audio_response"
                if (
                    response.headers.get("Content-Encoding", "identity").lower()
                    != "identity"
                ):
                    return "unexpected_encoding"
                declared = response.headers.get("Content-Length")
                if declared is not None and (
                    not declared.isdecimal() or not 100 <= int(declared) <= MAX_BYTES
                ):
                    return "unexpected_size"
                fd, filename = tempfile.mkstemp(prefix=".partial-", dir=DEST)
                stage = Path(filename)
                with os.fdopen(fd, "wb") as output:
                    size = 0
                    first = b""
                    for chunk in response.iter_content(64 * 1024):
                        size += len(chunk)
                        if size > MAX_BYTES:
                            return "oversized"
                        if len(first) < 32:
                            first = (first + chunk)[:32]
                        output.write(chunk)
                    if (
                        size < 100
                        or not audio_magic(first)
                        or (declared is not None and int(declared) != size)
                    ):
                        return "invalid_audio_signature"
                    output.flush()
                    os.fsync(output.fileno())
                os.link(stage, path, follow_symlinks=False)
                return "downloaded"
        except (requests.Timeout, requests.ConnectionError) as error:
            if isinstance(error, requests.exceptions.SSLError):
                return "tls_rejected"
            time.sleep(1.5 * (attempt + 1))
        except requests.RequestException:
            return "request_failed"
        finally:
            if stage is not None:
                stage.unlink(missing_ok=True)
            session.cookies.clear()
    return "retry_exhausted"


def fetch_dataset():
    os.umask(0o077)
    ensure_dest()
    selected = rows()
    key = asset_key()
    counts = Counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [
            pool.submit(fetch_one, key, record_id, url) for record_id, url in selected
        ]
        for idx, task in enumerate(as_completed(tasks), start=1):
            counts[task.result()] += 1
            if idx % 50 == 0 or idx == len(tasks):
                print(idx, dict(counts), flush=True)
    return counts["downloaded"] + counts["existing"] != TOTAL


CITY = os.getenv("BOX_CITY", "site-a")
EVALUATOR_POINTS = {CITY, os.getenv("BOX_CHENGGUAN", "site-b"), os.getenv("BOX_YOUYANG", "site-c")}
FIELDS = ("site", "kind", "text", "path", "split", "uploader_group", "clip_id")
RATE = 16000


def old_uploaders(expected_keys):
    # Read exactly the two authorised columns, limited to the previously
    # verified published recording keys. The grouping values never leave RAM.
    matches = {}
    with closing(readonly(OLD_SITE)) as db:
        ordered = sorted(expected_keys)
        for start in range(0, len(ordered), 400):
            batch = ordered[start : start + 400]
            marks = ",".join("?" for _ in batch)
            matches.update(
                db.execute(
                    f"SELECT id, contributor_id FROM word_pronunciation WHERE visibility=1 AND id IN ({marks})",
                    batch,
                )
            )
    if matches.keys() != expected_keys:
        raise ValueError("Published legacy source keys do not agree with the catalogue")
    return matches


def heard_words(expected):
    with closing(readonly(CATALOGUE)) as db:
        db.create_function("material_edition", 0, lambda: os.environ["BOX_AUDIO_EDITION"])
        points = {
            key: (code, parent)
            for key, code, parent in db.execute(
                "SELECT id,code,parent_id FROM guantou_dialect"
            )
        }
        approved = db.execute(
            """
            SELECT r.id, r.usage_dialect_id, json_extract(e.source_metadata,'$.id'),
                   e.original_writing, json_extract(e.source_metadata,'$.pinyin'),
                   json_extract(e.source_metadata,'$.ipa'), json_extract(e.source_metadata,'$.location_mapping'),
                   json_extract(word.raw,'$.standard_pinyin'), json_extract(word.raw,'$.standard_ipa')
            FROM guantou_recording r
            JOIN guantou_evidencelink link ON link.recording_id=r.id AND link.relation_type='submitted'
            JOIN guantou_evidencerecord e ON e.id=link.evidence_id AND e.source_type='legacy'
            JOIN lexicon_dictionaryedition edition ON edition.source='hinghwa-legacy' AND edition.edition=material_edition() AND edition.public=1
            JOIN lexicon_sourcerecord word ON word.edition_id=edition.id
                 AND word.source_key=CAST(json_extract(e.source_metadata,'$.word_id') AS TEXT)
            WHERE r.visibility=1 AND r.status='published'
                AND json_extract(e.source_metadata,'$.system')=?
                AND json_extract(e.source_metadata,'$.table')='word_pronunciation'
                AND json_extract(e.source_metadata,'$.visibility')=1
                AND json_extract(e.source_metadata,'$.id')=json_extract(r.metadata,'$.legacy.id')
                AND json_extract(e.source_metadata,'$.word_id')=json_extract(r.metadata,'$.legacy.word_id')
                AND trim(e.original_writing)=word.headword
            ORDER BY r.id
        """,
            (SYSTEM,),
        ).fetchall()
    if len(approved) != len(expected) or {row[0] for row in approved} != expected:
        raise ValueError(
            "Audio evidence or public word references disagree with the verified recording census"
        )
    groups = old_uploaders({row[2] for row in approved})
    for (
        rec_id,
        dialect,
        old_id,
        text,
        pinyin,
        ipa,
        precision,
        dict_pinyin,
        dict_ipa,
    ) in approved:
        path = []
        while dialect is not None:
            code, dialect = points[dialect]
            path.append(code)
            if len(path) > 10:
                raise ValueError("Invalid dialect ancestry")
        site = ".".join(reversed(path))
        text = text.strip()
        yield rec_id, groups[old_id], {
            "site": site,
            "site_precision": (
                "legacy_point" if precision == "mapped" else "region_only"
            ),
            "kind": "character" if len(text) == 1 else "word",
            "text": text,
            "pinyin": pinyin.strip(),
            "ipa": ipa.strip(),
            "label_source": "legacy_recording_transcription",
            "reference": {
                "site": CITY,
                "relationship": (
                    "same_site_dictionary_reference"
                    if site == CITY
                    else "different_site_reference"
                ),
                "pinyin": (dict_pinyin or "").strip(),
                "ipa": (dict_ipa or "").strip(),
                "label_source": "legacy_standard_word_dictionary",
            },
        }


def media(path):
    private_info(path)
    content = path.read_bytes()
    digest = hashlib.sha256(content).digest()
    try:
        result = subprocess.run(
            [
                str(FFMPEG),
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-max_alloc",
                "16777216",
                "-threads",
                "1",
                "-protocol_whitelist",
                "pipe",
                "-format_whitelist",
                "wav,ogg,mp3,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,aac,flac",
                "-i",
                "pipe:0",
                "-map",
                "0:a:0",
                "-vn",
                "-sn",
                "-dn",
                "-t",
                "15.2",
                "-ac",
                "1",
                "-ar",
                str(RATE),
                "-f",
                "s16le",
                "pipe:1",
            ],
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"LANG": "C"},
            timeout=6,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return digest, None, "decoder_timeout"
    if result.returncode or len(result.stdout) < RATE // 5 or len(result.stdout) % 2:
        return digest, None, "decode_rejected"
    if len(result.stdout) > 30 * RATE:
        return digest, None, "over_15_seconds"
    if not any(result.stdout):
        return digest, None, "empty_signal"
    return digest, result.stdout, None


def split_groups(groups):
    total = sum(groups.values())
    goals = {"train": total * 0.8, "validation": total * 0.1, "test": total * 0.1}
    used = Counter()
    assigned = {}
    for group, count in groups.most_common():
        split = min(goals, key=lambda key: (used[key] + count) / goals[key])
        used[split] += count
        assigned[group] = split
    return assigned


def publish(path, payload):
    fd, temp = tempfile.mkstemp(prefix=".manifest-", dir=path.parent)
    stage = Path(temp)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(stage, path, follow_symlinks=False)
    finally:
        stage.unlink(missing_ok=True)


def write_wav(path, pcm):
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(RATE)
        audio.writeframes(pcm)
    if path.exists():
        private_info(path)
        if path.read_bytes() != output.getvalue():
            raise ValueError("Existing local waveform differs")
        return
    publish(path, output.getvalue())


def write_csv(name, items):
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(items)
    publish(DEST / name, output.getvalue().encode("utf-8"))


def write_jsonl(name, items):
    output = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in items)
    publish(DEST / name, output.encode("utf-8"))


def prepare_dataset():
    os.umask(0o077)
    ensure_dest()
    names = (
        "manifest.jsonl",
        "clips.csv",
        "test_clips.csv",
        "train.jsonl",
        "validation.jsonl",
        "test.jsonl",
        "summary.json",
    )
    if any((DEST / name).exists() for name in names):
        raise ValueError("An earlier manifest already exists; will not overwrite it")
    WAV.mkdir(mode=0o700, exist_ok=True)
    info = WAV.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or stat.S_IMODE(info.st_mode) != 0o700
        or info.st_uid != os.geteuid()
    ):
        raise ValueError("Expected a private waveform directory")
    key = asset_key()
    catalog = list(heard_words({rid for rid, _ in rows()}))
    paths = [clip_path(key, rid) for rid, _, _ in catalog]
    for path in paths:
        private_info(path)
    parents = {account: account for _, account, _ in catalog}

    def group(account):
        while parents[account] != account:
            account = parents[account]
        return account

    digests = Counter()
    clusters = defaultdict(list)
    reasons = Counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, ((_, account, label), source, result) in enumerate(
            zip(catalog, paths, pool.map(media, paths), strict=True)
        ):
            digest, pcm, decision = result
            digests[digest] += 1
            cid = source.stem
            label.update(
                clip_id=cid, path=None, duration_seconds=None, split="excluded"
            )
            if decision:
                label["exclusion"] = decision
                reasons[decision] += 1
                continue
            codec = hashlib.sha256(pcm).digest()
            label["duration_seconds"] = round(len(pcm) / (2 * RATE), 4)
            if not clusters[codec]:
                write_wav(WAV / f"{cid}.wav", pcm)
            clusters[codec].append((account, label))
            if (i + 1) % 100 == 0:
                print(
                    f"Checked {i + 1} of {len(catalog)} for waveform validity",
                    flush=True,
                )

    eligible = []
    duplicates = 0
    conflict_rows = 0
    for cluster in clusters.values():
        head_account, first = cluster[0]
        for account, _ in cluster[1:]:
            parents[group(account)] = group(head_account)
        labels = {
            (row["site"], row["text"], row["ipa"], row["pinyin"]) for _, row in cluster
        }
        if len(labels) != 1:
            for _, row in cluster:
                row["exclusion"] = "conflicting_identical_waveform"
            conflict_rows += len(cluster)
            continue
        first["path"] = f"wav/{first['clip_id']}.wav"
        if (
            not first["text"]
            or not first["ipa"]
            or first["site_precision"] != "legacy_point"
        ):
            first["exclusion"] = "missing_exact_point_or_transcription"
            reasons[first["exclusion"]] += 1
        else:
            eligible.append((head_account, first))
        for _, row in cluster[1:]:
            row["exclusion"] = "duplicate_waveform"
            duplicates += 1

    pseudonyms = {
        group(account): "u_" + secrets.token_hex(10)
        for account in parents
        if account == group(account)
    }
    weights = Counter(group(account) for account, _ in eligible)
    assigned = split_groups(weights)
    for account, row in eligible:
        row["split"] = assigned[group(account)]
    for _, account, row in catalog:
        row["uploader_group"] = pseudonyms[group(account)]

    corpus = [row for _, row in eligible]
    test = [
        row
        for row in corpus
        if row["split"] == "test"
        and row["site"] in EVALUATOR_POINTS
        and row["duration_seconds"] <= 5
    ]
    summary = {
        "source_clips": len(catalog),
        "source_upload_groups": len(parents),
        "effective_upload_groups": len(pseudonyms),
        "maximum_source_group_clips": max(
            Counter(account for _, account, _ in catalog).values()
        ),
        "byte_duplicate_rows": sum(n - 1 for n in digests.values()),
        "waveform_duplicate_rows": duplicates,
        "waveform_conflict_rows": conflict_rows,
        "exclusions": dict(reasons),
        "exact_point_clips": len(corpus),
        "evaluator_test_clips": len(test),
        "all_sites": dict(Counter(row["site"] for _, _, row in catalog)),
        "splits": {
            split: {
                "clips": sum(row["split"] == split for row in corpus),
                "groups": sum(label == split for label in assigned.values()),
                "sites": dict(
                    Counter(row["site"] for row in corpus if row["split"] == split)
                ),
            }
            for split in ("train", "validation", "test")
        },
        "group_basis": "legacy upload account, conservatively merged across identical waveforms; not verified speakers",
        "review_labels": "Raw legacy audio transcriptions, not independent verification; dictionary references are separate.",
    }
    write_jsonl("manifest.jsonl", (row for _, _, row in catalog))
    write_csv("clips.csv", corpus)
    write_csv("test_clips.csv", test)
    for split in ("train", "validation", "test"):
        write_jsonl(split + ".jsonl", (row for row in corpus if row["split"] == split))
    publish(
        DEST / "summary.json",
        (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    print(json.dumps(summary, ensure_ascii=False), flush=True)


def main():
    global CATALOGUE, DEST, OLD_SITE, FFMPEG, WAV
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="operation", required=True)
    fetch = commands.add_parser("fetch", help="Fetch the exact public corpus")
    prep = commands.add_parser(
        "prepare", help="Prepare private manifests from already downloaded clips"
    )
    for subcommand in (fetch, prep):
        subcommand.add_argument(
            "--catalogue",
            type=Path,
            required=True,
            help="Approved local public SQLite catalogue",
        )
        subcommand.add_argument(
            "--output",
            type=Path,
            required=True,
            help="Private directory for audio and outputs",
        )
    prep.add_argument(
        "--upload-snapshot",
        type=Path,
        required=True,
        help="Authorised read-only old upload ledger",
    )
    prep.add_argument(
        "--ffmpeg", type=Path, required=True, help="Existing local FFmpeg executable"
    )
    args = parser.parse_args()
    global TOTAL
    TOTAL = int(os.environ["BOX_AUDIO_COUNT"])
    if TOTAL < 1:
        parser.error("BOX_AUDIO_COUNT must identify a nonempty external cohort")
    if os.getenv("BOX_AUDIO_REFERER"):
        HEADERS["Referer"] = os.environ["BOX_AUDIO_REFERER"]
    CATALOGUE = args.catalogue.expanduser().resolve(strict=True)
    output = args.output.expanduser()
    DEST = output.parent.resolve(strict=True) / output.name
    WAV = DEST / "wav"
    if args.operation == "fetch":
        return fetch_dataset()
    OLD_SITE = args.upload_snapshot.expanduser().resolve(strict=True)
    FFMPEG = args.ffmpeg.expanduser().resolve(strict=True)
    return prepare_dataset()


if __name__ == "__main__":
    raise SystemExit(main())
