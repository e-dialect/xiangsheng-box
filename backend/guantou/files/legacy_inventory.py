"""Correlate exported media evidence without contacting the source systems."""

import base64
import binascii
import csv
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from html import unescape
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

MEDIA_EXTENSIONS = (
    "aac aiff amr avi bmp csv flac gif heic jpeg jpg json m4a m4v mov mp3 mp4 "
    "mpeg ogg opus pdf png svg tif tiff wav webm webp zip 7z".split()
)
KNOWN_COS_HOSTS = {
    "cos.example.invalid",
    "cos.test.example.invalid",
    "archive-cos.example.invalid",
}
KNOWN_LEGACY_HOSTS = {"api.pxm.example.invalid", "pxm.example.invalid"}
LINK = re.compile(
    r"(?:https?://|(?<![\w/])//)[^\s<>\"'`\])}]+|"
    r"(?<![\w/])(?:\.?/)?(?:files|media|material|static|audio|record|quizzes|pinyin)/[^\s<>\"'`\])}]+",
    re.IGNORECASE,
)
EXTENSION = re.compile(r"\.(?:" + "|".join(MEDIA_EXTENSIONS) + r")$", re.IGNORECASE)
LOCAL_UPLOAD = re.compile(r"^([^/]+)/([^/]+)/(\d{4})_(\d{2})_(\d{2})_([^/]+)$")
SHA256 = re.compile(r"^[a-f0-9]{64}$")
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
LOCAL_KINDS = {"media", "material"}
LOCAL_INVENTORY_MAX_LINE = 16_384
LOCAL_INVENTORY_MAX_ENTRIES = 50_000
LOCAL_INVENTORY_MAX_FILE_BYTES = 128 * 1024**2
LOCAL_INVENTORY_MAX_BYTES = 4 * 1024**3
COMMON_LOG = re.compile(
    r'\[(?P<date>[^\]]+)\].*?"(?:GET|HEAD) (?P<path>\S+) HTTP/[\d.]+" '
    r"(?P<status>\d{3}) (?P<bytes>\d+|-)"
)
DIRECT_SOURCE_COLUMNS = {
    "avatar",
    "cover",
    "picture",
    "image",
    "audio",
    "voice_source",
    "source",
    "source_url",
    "audio_url",
    "image_url",
    "file",
    "filename",
    "file_url",
}
STATIONS = (
    "article_",
    "music_",
    "word_",
    "website_",
    "quiz_",
    "guantou_",
    "themes_",
    "siteconfig_",
    "announcements_",
    "rewards_",
)
USER_AVATAR_TABLES = {"user_userinfo", "users_userinfo"}


@dataclass(frozen=True)
class Copy:
    source: str
    key: str
    size: int | None
    digest: str | None

    @property
    def size_state(self):
        if self.size is None:
            return "unknown_size"
        return "empty" if self.size == 0 else "nonempty"


def diagnose_copies(copies):
    counts = {"empty": 0, "nonempty": 0, "unknown_size": 0}
    empty_sources = set()
    nonempty_sources = set()
    nonempty_sizes = set()
    digests = set()
    inconsistent_checksum = False
    for copy in copies:
        counts[copy.size_state] += 1
        if copy.size == 0:
            empty_sources.add(copy.source)
        elif copy.size is not None:
            nonempty_sources.add(copy.source)
            nonempty_sizes.add(copy.size)
        if copy.digest:
            digests.add(copy.digest)
            if copy.size is not None and (copy.size == 0) != (
                copy.digest == EMPTY_SHA256
            ):
                inconsistent_checksum = True

    conflicts = []
    if empty_sources and nonempty_sources:
        conflicts.append("empty_vs_nonempty")
        if "cos" in nonempty_sources and empty_sources - {"cos"}:
            conflicts.append("cos_nonempty_local_empty")
        if "cos" in empty_sources and nonempty_sources - {"cos"}:
            conflicts.append("cos_empty_local_nonempty")
    if len(nonempty_sizes) > 1:
        conflicts.append("different_nonempty_sizes")
    if len(digests) > 1:
        conflicts.append("sha256_mismatch")
    if inconsistent_checksum:
        conflicts.append("size_sha256_mismatch")

    sources = {copy.source for copy in copies}
    crosses_cos_local = "cos" in sources and len(sources) > 1
    verified = bool(
        crosses_cos_local
        and not conflicts
        and counts["nonempty"] == len(copies)
        and all(copy.digest for copy in copies)
    )
    if conflicts:
        comparison = "conflicting"
    elif verified:
        comparison = "verified_same"
    elif crosses_cos_local:
        comparison = "unverified"
    else:
        comparison = "single_location"

    if counts["nonempty"]:
        availability = "nonempty_present"
    elif counts["unknown_size"]:
        availability = "size_unknown"
    elif counts["empty"]:
        availability = "empty_only"
    else:
        availability = "no_copy"
    return comparison, {
        "availability": availability,
        "counts": counts,
        "conflicts": conflicts,
        "verified_nonempty_cos_local_match": verified,
    }


def canonical_key(value):
    key = unquote(value.strip()).lstrip("/")
    if key.startswith("./"):
        key = key[2:]
    if not key or "\\" in key or any(ord(char) < 32 for char in key):
        return None
    if any(segment in {".", "..", ""} for segment in key.split("/")):
        return None
    return key


def local_key(root_kind, relative):
    if root_kind == "media":
        match = LOCAL_UPLOAD.fullmatch(relative)
        if match:
            return "files/" + "/".join(match.groups())
    return f"{root_kind}/{relative}"


def read_local_inventory_line(stream):
    line = stream.readline(LOCAL_INVENTORY_MAX_LINE + 1)
    if len(line) > LOCAL_INVENTORY_MAX_LINE or not line.endswith(b"\n"):
        raise ValueError("本机目录清单缺行或行长超限")
    try:
        record = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("本机目录清单行不是有效的 JSON") from None
    if not isinstance(record, dict):
        raise ValueError("本机目录清单行必须是对象")
    return line, record


def valid_local_inventory_path(relative):
    if not isinstance(relative, str):
        return False
    parts = relative.split("/")
    return (
        len(parts) <= 32
        and len(relative.encode("utf-8")) <= 4096
        and not any(part in {"", ".", ".."} for part in parts)
        and "\\" not in relative
        and not any(ord(char) < 32 or ord(char) == 127 for char in relative)
    )


def target_key(value, *, cos_hosts, legacy_hosts, direct=False):
    try:
        value = unescape(value).rstrip(".,;，。；")
        parsed = urlsplit(value)
        if parsed.scheme not in {"", "http", "https"} or parsed.username is not None:
            return None, False
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None, False
    key = canonical_key(parsed.path)
    if not key:
        return None, False
    dynamic = key.split("/", 1)[0] in {
        "files",
        "media",
        "material",
        "record",
        "pinyin",
        "quizzes",
    }
    if not (direct or dynamic or EXTENSION.search(key)):
        return None, False
    if host and host not in cos_hosts | legacy_hosts:
        return None, True
    if key.startswith("media/"):
        key = local_key("media", key.removeprefix("media/"))
    return key, False


def inventory_digest(value):
    value = str(value or "").strip()
    if SHA256.fullmatch(value.lower()):
        return value.lower()
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        return None
    return raw.hex() if len(raw) == 32 else None


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def open_text(path):
    if path.suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding="utf-8-sig", newline="")
    return path.open("r", encoding="utf-8-sig", newline="")


def row_fields(row):
    return {
        re.sub(r"[^a-z0-9]", "", key.lower()): value
        for key, value in row.items()
        if key
    }


def number(value):
    try:
        result = int(value)
        return result if result >= 0 else None
    except (TypeError, ValueError):
        return None


def date_value(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        try:
            return datetime.strptime(value.split()[0], "%d/%b/%Y:%H:%M:%S").date()
        except (AttributeError, IndexError, ValueError):
            return None


def sqlite_name(name):
    return '"' + name.replace('"', '""') + '"'


class LegacyInventory:
    def __init__(self, *, cos_hosts=(), legacy_hosts=(), report_key=None):
        self.cos_hosts = KNOWN_COS_HOSTS | set(cos_hosts)
        self.legacy_hosts = KNOWN_LEGACY_HOSTS | set(legacy_hosts)
        self.secret = report_key or secrets.token_bytes(32)
        self.copies = defaultdict(list)
        self.references = defaultdict(Counter)
        self.usage = defaultdict(lambda: defaultdict(Counter))
        self.access_days = set()
        self.input_counts = Counter()
        self.evidence_counts = Counter()

    def opaque(self, kind, value):
        return hmac.new(self.secret, f"{kind}\0{value}".encode(), "sha256").hexdigest()[
            :32
        ]

    def add_local(self, root, kind):
        if not root.is_dir():
            raise ValueError("本机输入必须是目录")
        self.input_counts[kind] += 1
        for parent, dirs, files in os.walk(root, followlinks=False):
            parent = Path(parent)
            dirs[:] = [name for name in dirs if not (parent / name).is_symlink()]
            dirs.sort()
            for name in sorted(files):
                path = parent / name
                if path.is_symlink() or not path.is_file():
                    self.evidence_counts["local_skipped"] += 1
                    continue
                relative = path.relative_to(root).as_posix()
                key = local_key(kind, relative)
                try:
                    item = Copy(kind, key, path.stat().st_size, file_digest(path))
                except OSError:
                    self.evidence_counts["local_unreadable"] += 1
                    continue
                self.copies[key].append(item)

    def add_local_inventory(self, stream):
        line, header = read_local_inventory_line(stream)
        kinds = header.get("roots")
        if (
            set(header) != {"type", "version", "roots"}
            or header.get("type") != "header"
            or type(header.get("version")) is not int
            or header["version"] != 1
            or not isinstance(kinds, list)
            or not 1 <= len(kinds) <= len(LOCAL_KINDS)
            or any(
                not isinstance(kind, str) or kind not in LOCAL_KINDS for kind in kinds
            )
            or len(set(kinds)) != len(kinds)
        ):
            raise ValueError("本机目录清单版本或根目录无效")
        checksum = hashlib.sha256(line)
        counts = dict.fromkeys(kinds, 0)
        copies = {}
        total = 0
        while True:
            line, record = read_local_inventory_line(stream)
            if record.get("type") == "footer":
                break
            kind, relative = record.get("kind"), record.get("path")
            size, digest = record.get("size"), record.get("sha256")
            if (
                set(record) != {"type", "kind", "path", "size", "sha256"}
                or record.get("type") != "file"
                or not isinstance(kind, str)
                or kind not in counts
                or not valid_local_inventory_path(relative)
                or type(size) is not int
                or not 0 <= size <= LOCAL_INVENTORY_MAX_FILE_BYTES
                or not isinstance(digest, str)
                or not SHA256.fullmatch(digest)
                or (kind, relative) in copies
            ):
                raise ValueError("本机目录清单文件行无效")
            total += size
            if (
                len(copies) >= LOCAL_INVENTORY_MAX_ENTRIES
                or total > LOCAL_INVENTORY_MAX_BYTES
            ):
                raise ValueError("本机目录清单超过限额")
            counts[kind] += 1
            key = local_key(kind, relative)
            copies[kind, relative] = Copy(kind, key, size, digest)
            checksum.update(line)
        skipped = record.get("skipped")
        footer_counts = record.get("counts")
        if (
            set(record) != {"type", "counts", "bytes", "skipped", "sha256"}
            or not isinstance(footer_counts, dict)
            or any(type(count) is not int for count in footer_counts.values())
            or footer_counts != counts
            or type(record.get("bytes")) is not int
            or record["bytes"] != total
            or type(skipped) is not int
            or not 0 <= skipped <= LOCAL_INVENTORY_MAX_ENTRIES - len(copies)
            or record.get("sha256") != checksum.hexdigest()
            or stream.read(1)
        ):
            raise ValueError("本机目录清单计数或校验不匹配")
        self.input_counts.update(kinds)
        if skipped:
            self.evidence_counts["local_skipped"] += skipped
        for item in copies.values():
            self.copies[item.key].append(item)

    def add_cos(self, path, columns=None):
        with open_text(path) as stream:
            rows = csv.DictReader(stream, fieldnames=columns)
            fields = row_fields(dict.fromkeys(rows.fieldnames or ()))
            if not fields.keys() & {"key", "objectkey", "coskey"}:
                raise ValueError("COS 清单需要 Key 表头或显式 --cos-columns")
            self.input_counts["cos"] += 1
            for row in rows:
                values = row_fields(row)
                key = canonical_key(
                    values.get("key")
                    or values.get("objectkey")
                    or values.get("coskey")
                    or ""
                )
                is_deleted = (values.get("isdeletemarker") or "").lower() == "true"
                is_historical = (values.get("islatest") or "").lower() == "false"
                if not key or is_deleted or is_historical:
                    self.evidence_counts["cos_rows_skipped"] += 1
                    continue
                sha256 = inventory_digest(
                    values.get("sha256") or values.get("checksumsha256")
                )
                if sha256 is None:
                    self.evidence_counts["cos_sha256_unverified"] += 1
                size = number(values.get("size") or values.get("sizebytes"))
                self.copies[key].append(Copy("cos", key, size, sha256))

    def add_database(self, path):
        if not path.is_file() or path.with_name(path.name + "-wal").exists():
            raise ValueError("请提供已独立备份且无 WAL 伴随文件的 SQLite 快照")
        uri = "file:" + quote(str(path.resolve()), safe="/") + "?mode=ro&immutable=1"
        connection = sqlite3.connect(uri, uri=True)
        try:
            self.input_counts["sqlite"] += 1
            connection.execute("PRAGMA query_only = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            tables = connection.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"
            )
            for (table,) in tables:
                if table not in USER_AVATAR_TABLES and not table.startswith(STATIONS):
                    continue
                columns = connection.execute(f"PRAGMA table_info({sqlite_name(table)})")
                scan = []
                for _, column, datatype, *_ in columns:
                    datatype = datatype.lower()
                    if column in DIRECT_SOURCE_COLUMNS or (
                        table not in USER_AVATAR_TABLES
                        and datatype.startswith(("text", "varchar", "json", "char"))
                    ):
                        scan.append(column)
                if not scan:
                    continue
                projection = ", ".join(sqlite_name(column) for column in scan)
                self.evidence_counts["sqlite_scanned_tables"] += 1
                for row in connection.execute(
                    f"SELECT {projection} FROM {sqlite_name(table)}"
                ):
                    for column, value in zip(scan, row):
                        if isinstance(value, str):
                            self.add_reference(table, column, value)
        finally:
            connection.close()

    def add_reference(self, table, column, value):
        value = unescape(value).replace(r"\/", "/")
        links = set(LINK.findall(value))
        direct = column in DIRECT_SOURCE_COLUMNS
        if (
            not links
            and direct
            and (EXTENSION.search(value.strip()) or value.startswith("/"))
        ):
            links.add(value.strip())
        kind = self.reference_kind(table, column)
        for link in links:
            key, external = target_key(
                link,
                cos_hosts=self.cos_hosts,
                legacy_hosts=self.legacy_hosts,
                direct=direct,
            )
            if key:
                self.references[key][kind] += 1
            elif external:
                self.evidence_counts["external_references"] += 1

    @staticmethod
    def reference_kind(table, column):
        if column == "avatar":
            return "avatar"
        if table.startswith("article_") and column not in DIRECT_SOURCE_COLUMNS:
            return "article_text"
        if column in {"cover", "picture", "image", "image_url"}:
            return "image"
        if column in {"audio", "audio_url", "voice_source"} or (
            column in {"source", "source_url"}
            and table.startswith(("word_pronunciation", "music_"))
        ):
            return "audio"
        return "business_content"

    def add_access_log(self, path, log_format):
        with open_text(path) as stream:
            self.input_counts["access_log"] += 1
            if log_format == "csv":
                for row in csv.DictReader(stream):
                    self.add_access(row_fields(row))
                return
            for line in stream:
                try:
                    if log_format == "jsonl":
                        row = json.loads(line)
                    else:
                        match = COMMON_LOG.search(line)
                        row = match.groupdict() if match else None
                except ValueError:
                    row = None
                if isinstance(row, dict):
                    self.add_access(row_fields(row))
                else:
                    self.evidence_counts["access_rows_skipped"] += 1

    def add_access(self, values):
        def first(*fields):
            return next(
                (
                    values[field]
                    for field in fields
                    if values.get(field) not in (None, "")
                ),
                None,
            )

        request_path = first("uri", "requesturi", "path", "key", "objectkey")
        log_day = date_value(
            first("timestamp", "timeiso8601", "date", "time", "requesttime")
        )
        status = number(first("status", "statuscode", "httpstatus"))
        transferred = number(first("bytes", "bytessent", "bodybytessent", "size")) or 0
        method = first("method", "requestmethod")
        if method and str(method).upper() not in {"GET", "HEAD"}:
            return
        if not isinstance(request_path, str) or not log_day or status is None:
            self.evidence_counts["access_rows_skipped"] += 1
            return
        self.access_days.add(log_day)
        key, _ = target_key(
            request_path,
            cos_hosts=self.cos_hosts,
            legacy_hosts=self.legacy_hosts,
            direct=False,
        )
        if key:
            counts = self.usage[key][log_day]
            counts["requests"] += 1
            counts["bytes"] += transferred
            counts["errors"] += status >= 400
            counts["successful"] += 200 <= status < 400

    def report(
        self,
        *,
        observed_since=None,
        observed_through=None,
        burst_requests=1000,
        burst_bytes=1024**3,
    ):
        statuses = Counter()
        evidence = self.evidence_counts.copy()
        location_counts = defaultdict(
            Counter,
            {
                source: Counter()
                for source in ("media", "material", "cos")
                if self.input_counts[source]
            },
        )
        availability_counts = Counter()
        referenced_availability_counts = Counter()
        comparisons = Counter()
        conflicts = Counter()
        start = observed_since.isoformat() if observed_since else None
        end = observed_through.isoformat() if observed_through else None
        dated_days = (
            sum(observed_since <= day <= observed_through for day in self.access_days)
            if observed_since and observed_through
            else 0
        )
        idle_window = bool(
            self.input_counts["access_log"]
            and observed_since
            and observed_through
            and (observed_through - observed_since).days >= 29
            and dated_days
            and not evidence["access_rows_skipped"]
        )
        keys = sorted(self.copies.keys() | self.references.keys() | self.usage.keys())
        objects = []
        digests = defaultdict(lambda: defaultdict(Counter))
        for item in keys:
            counts = self.references[item].copy()
            if item.startswith("material/audio/"):
                counts["raw_syllable_material"] += 1
            copies = self.copies[item]
            same_key_copies, diagnostics = diagnose_copies(copies)
            availability = diagnostics["availability"]
            availability_counts[availability] += 1
            if counts:
                referenced_availability_counts[availability] += 1
            if copies:
                comparisons[same_key_copies] += 1
            conflicts.update(diagnostics["conflicts"])
            idle_candidate = (
                idle_window
                and bool(copies)
                and diagnostics["counts"]["nonempty"] == len(copies)
                and not diagnostics["conflicts"]
            )
            usage_days = []
            for day, usage in sorted(self.usage[item].items()):
                anomaly = (
                    usage["requests"] >= burst_requests
                    or usage["bytes"] >= burst_bytes
                    or (
                        usage["requests"] >= 20
                        and usage["errors"] * 2 >= usage["requests"]
                    )
                )
                if anomaly:
                    evidence["anomalous_object_days"] += 1
                usage_days.append(
                    {"date": day.isoformat(), **usage, "anomaly": anomaly}
                )
            status = self.classify(
                item, copies, counts, usage_days, start, end, idle_candidate
            )
            statuses[status] += 1
            identifier = self.opaque("key", item)
            for copy in copies:
                location_counts[copy.source]["files"] += 1
                location_counts[copy.source][copy.size_state] += 1
                if copy.size and copy.digest and copy.digest != EMPTY_SHA256:
                    digests[copy.digest][copy.size][identifier] += 1
            objects.append(
                {
                    "id": identifier,
                    "status": status,
                    "references": dict(counts),
                    "copies": [
                        {
                            "source": copy.source,
                            "bytes": copy.size,
                            "fingerprint": (
                                self.opaque("content", copy.digest)
                                if copy.size != 0
                                and copy.digest
                                and copy.digest != EMPTY_SHA256
                                else None
                            ),
                        }
                        for copy in copies
                    ],
                    "same_key_copies": same_key_copies,
                    "copy_diagnostics": diagnostics,
                    "usage_daily": usage_days,
                }
            )
        consistent_digests = {
            digest: next(iter(sizes.values()))
            for digest, sizes in digests.items()
            if len(sizes) == 1
        }
        duplicate_content = [
            {
                "fingerprint": self.opaque("content", digest),
                "objects": sorted(group),
            }
            for digest, group in sorted(consistent_digests.items())
            if len(group) > 1
        ]
        duplicate_group_counts = [
            sum(group.values()) for group in consistent_digests.values()
        ]
        return {
            "schema_version": 1,
            "inputs": self.input_counts,
            "evidence": evidence,
            "coverage": {
                "observed_since": start,
                "observed_through": end,
                "inventory_scope": "supplied_inputs_only",
                "dated_access_days_in_window": dated_days,
                "idle_window_supported": idle_window,
            },
            "status_counts": statuses,
            "objects": sorted(objects, key=lambda item: item["id"]),
            "duplicate_content": duplicate_content,
            "copy_summary": {
                "by_location": {
                    source: {
                        field: counts[field]
                        for field in ("files", "empty", "nonempty", "unknown_size")
                    }
                    for source, counts in location_counts.items()
                },
                "availability_counts": availability_counts,
                "referenced_availability_counts": referenced_availability_counts,
                "same_key_counts": comparisons,
                "conflicts_by_reason": conflicts,
                "duplicate_nonempty": {
                    "cross_key_groups": len(duplicate_content),
                    "cross_key_extra_keys": sum(
                        len(group["objects"]) - 1 for group in duplicate_content
                    ),
                    "groups_with_multiple_copies": sum(
                        count > 1 for count in duplicate_group_counts
                    ),
                    "extra_copies": sum(count - 1 for count in duplicate_group_counts),
                },
            },
        }

    def classify(self, key, copies, references, usage_days, start, end, idle_candidate):
        if references:
            if copies:
                return "referenced"
            coverage = (
                self.input_counts["cos"]
                or (key.startswith("files/") and self.input_counts["media"])
                or (key.startswith("material/") and self.input_counts["material"])
            )
            if coverage and not any(day.get("successful") for day in usage_days):
                return "missing_in_supplied_inventory"
            return "unknown_inventory_coverage"
        if any(
            day.get("successful")
            and (not start or start <= day["date"])
            and (not end or day["date"] <= end)
            for day in usage_days
        ):
            return "active_unattributed"
        if idle_candidate:
            return "idle_candidate"
        return "unknown"
