import csv
import hashlib
import re
import sqlite3
from contextlib import closing
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from guantou.hinghwa_usage import is_xianyou_usage

DICTIONARY = "puxian-dictionary"
LITERARY = "puxian-literary"
JMCH = "jmch"
LEGACY = "hinghwa-legacy"
UNKNOWN = "unknown"
SOURCES = {
    UNKNOWN: "来源不详",
    DICTIONARY: "莆仙方言大词典",
    LITERARY: "莆仙方言文读字汇",
    JMCH: "莆仙方言简明词汇",
    LEGACY: "兴化语记旧词条",
}

# Presentation aliases only. The edition, checksum, native locator and private
# source snapshot retain their original identity and pagination.
PUBLIC_TITLES = {
    "莆仙方言大词典（校对版）": SOURCES[DICTIONARY],
    "莆仙方言文读字汇（双源校对版）": SOURCES[LITERARY],
    "jmch 原始词表": SOURCES[JMCH],
}


def xianyou_annotation(source, raw):
    """Only dedicated annotations on a source row can scope its main reading."""
    fields = {
        LEGACY: ("annotation",),
        JMCH: ("annotation", "备注", "地域"),
        LITERARY: ("校对备注", "备注", "地域"),
    }
    return any(is_xianyou_usage(raw.get(key)) for key in fields.get(source, ()))


def public_title(source, title, *, scope_id=None):
    from .credits import ANONYMOUS, is_hidden

    if is_hidden(source, scope_id):
        return ANONYMOUS
    return PUBLIC_TITLES.get(title, title)


def public_locator(locator):
    # Keep the source's number verbatim: this does not assert a printed-page
    # offset or manufacture a printed page from the PDF page index.
    page = re.match(
        r"^(?:PDF\s*)?第\s*([^\s页·]+)\s*页(?:\s*·.*)?$", locator, re.IGNORECASE
    )
    if page:
        return f"第{page.group(1)}页"
    if re.fullmatch(r"(?:word_word|gmsh)\s*#\d+", locator):
        return ""
    return locator


def public_citation(citation):
    from .credits import ANONYMOUS, hidden_sources, public_note

    if re.fullmatch(r"hinghwa-dict-backend:word_word:\d+", citation):
        return SOURCES[LEGACY]
    if re.fullmatch(r"hinghwa-dict-backend:word_pronunciation:\d+", citation):
        return "兴化语记旧录音"
    for original, title in PUBLIC_TITLES.items():
        citation = citation.replace(original, title)
    for key, title in SOURCES.items():
        if citation == title or citation.startswith(title + " · "):
            if key in hidden_sources():
                return ANONYMOUS
            page = re.search(
                r"(?:PDF\s*)?第\s*([^\s页·]+)\s*页", citation, re.IGNORECASE
            )
            return f"{title} · 第{page.group(1)}页" if page else title
    return public_note(
        re.sub(r"\bPDF\s*(?=第\s*\S+\s*页)", "", citation, flags=re.IGNORECASE)
    )


def public_concept_note(note):
    """Keep editorial prose, never present import keys as a gloss or reading."""
    prefix, separator, _ = note.partition(" · ")
    if separator and prefix in {
        "简明词汇原词转录",
        "书证简名索引",
        "跨书同释义索引",
        "亲属称谓词义核对",
        "编辑核对",
        "来源核对",
        "辞书明确转指",
        "辞书明示义同",
    }:
        return ""
    return public_citation(note)


def public_evidence_citation(evidence):
    # Older audio evidence may contain a private source URL in the citation.
    # Keep the same privacy rule in the evidence and character-reading APIs.
    if (evidence.source_metadata or {}).get("table") == "word_pronunciation":
        return "兴化语记旧录音"
    from .credits import ANONYMOUS, evidence_source, hidden_sources

    source = evidence_source(evidence)
    if source in hidden_sources():
        return ANONYMOUS
    if source in (JMCH, UNKNOWN):
        return SOURCES[source]
    return public_citation(evidence.citation)


@dataclass
class InputRecord:
    key: str
    locator: str
    headword: str
    definition: str
    raw: dict
    readings: tuple = ()
    traditional: str = ""
    reading_type: str = ""
    note: str = ""
    comparison_status: str = ""


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def source_key(*parts):
    # Addresses use source-native identity fields and don't depend on glossary
    # wording or row order across corrected editions.
    content = "\x1f".join(str(part) for part in parts)
    return hashlib.sha256(content.encode()).hexdigest()


def csv_rows(path: Path, headers) -> Iterator[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(headers).issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name} 缺少必需列")
        for index, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path.name} 第 {index} 行列数不一致")
            yield row


def read_dictionary(path):
    headers = ["PDF页码", "词条", "拼音", "莆田IPA", "仙游IPA", "释义"]
    for row in csv_rows(path, headers):
        page, word, pinyin, putian, xianyou, definition = (row[key] for key in headers)
        yield InputRecord(
            source_key(page, word, pinyin),
            f"PDF 第 {page} 页 · {word} · {pinyin}",
            word,
            definition,
            row,
            tuple(
                (region, ipa, pinyin, "大词典拼音")
                for region, ipa in (("莆", putian), ("仙", xianyou))
                if ipa.strip()
            ),
        )


def read_literary(path):
    headers = [
        "汉语拼音",
        "简体字",
        "繁体字",
        "义项",
        "文白读",
        "方言拼音",
        "反切",
        "直音",
        "释义",
        "PDF页码",
        "校对状态",
        "校对备注",
    ]
    for row in csv_rows(path, headers):
        (
            mandarin,
            word,
            traditional,
            sense,
            reading_type,
            romanization,
            fanqie,
            direct,
            gloss,
            page,
            status,
            note,
        ) = (row[key] for key in headers)
        yield InputRecord(
            source_key(
                page,
                word,
                traditional,
                mandarin,
                sense,
                reading_type,
                romanization,
                fanqie,
                direct,
            ),
            f"PDF 第 {page} 页 · {word} · {reading_type} · {romanization}",
            word or traditional,
            gloss,
            row,
            (
                (("莆仙", "", romanization, "文读字汇方言拼音"),)
                if romanization.strip()
                else ()
            ),
            traditional,
            reading_type,
            "；".join(
                part
                for part in (
                    f"原义项 {sense}" if sense else "",
                    f"反切 {fanqie}" if fanqie else "",
                    f"直音 {direct}" if direct else "",
                )
                if part
            ),
            "；".join(filter(None, (status, note))),
        )


NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def xlsx_rows(path):
    # jmch's archival sheet uses the Open XML shared-string table. Decode
    # adjacent rich-text runs as a single cell and respect sparse columns.
    with ZipFile(path) as book:
        strings = (
            [
                (
                    "".join(item.itertext())
                    if len(item) == 0
                    else "".join(node.text or "" for node in item.iter(NS + "t"))
                )
                for item in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
            ]
            if "xl/sharedStrings.xml" in book.namelist()
            else []
        )
        with book.open("xl/worksheets/sheet1.xml") as sheet:
            for _, row in ElementTree.iterparse(sheet, events=("end",)):
                if row.tag != NS + "row":
                    continue
                cells = {}
                for cell in row:
                    column = cell.attrib.get("r", "").rstrip("0123456789")
                    value = cell.findtext(NS + "v", "")
                    if cell.attrib.get("t") == "s":
                        value = strings[int(value)]
                    if cell.attrib.get("t") == "inlineStr":
                        value = "".join(node.text or "" for node in cell.iter(NS + "t"))
                    cells[column] = value
                yield cells
                row.clear()


def read_jmch(path):
    rows = xlsx_rows(path)
    expected = dict(zip("ABCDE", ("id", "zi", "py", "ipa", "zou")))
    header = next(rows, None)
    if header == {**expected, "F": "annotation"}:
        expected["F"] = "annotation"
    if header != expected:
        raise ValueError("jmch.xlsx 的第一张词表与预期的字段不符")
    for cells in rows:
        row = {field: cells.get(column, "") for column, field in expected.items()}
        identifier, word, romanization, ipa, definition = (
            row[key] for key in ("id", "zi", "py", "ipa", "zou")
        )
        if not any(row.values()):
            continue
        if not identifier.isdecimal():
            raise ValueError("jmch.xlsx 有缺少稳定数字 ID 的词条")
        yield InputRecord(
            identifier,
            f"gmsh #{identifier}",
            word,
            definition,
            row,
            (
                (("城里", ipa, romanization, "jmch 原表 IPA 与拼音"),)
                if ipa.strip() or romanization.strip()
                else ()
            ),
            note=row.get("annotation", ""),
        )


def read_unknown(path):
    """Explicitly unattributed material only. Never discard an author column."""
    keys = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["id", "词条", "释义"]:
            raise ValueError("来源不详资料仅接受 id,词条,释义 三列")
        for row in reader:
            if None in row or not all((v or "").strip() for v in row.values()):
                raise ValueError("来源不详资料含缺失或多余字段")
            key = row["id"].strip()
            if key in keys or len(key) > 120:
                raise ValueError("来源不详资料编号重复或过长")
            keys.add(key)
            yield InputRecord(key, "", row["词条"], row["释义"], row)
    if not keys:
        raise ValueError("来源不详资料为空")


def read_legacy(path):
    # Read the lexical view only. No users, media URLs, comments, or private
    # submissions are selected or included in the edition snapshot.
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as connection:
        connection.row_factory = sqlite3.Row
        for result in connection.execute("""
            SELECT id, word, definition, annotation, mandarin, standard_ipa, standard_pinyin
            FROM word_word WHERE visibility = 1 ORDER BY id
        """):
            row = dict(result)
            identifier = str(row["id"])
            ipa = row["standard_ipa"]
            romanization = row["standard_pinyin"]
            yield InputRecord(
                identifier,
                f"word_word #{identifier}",
                row["word"],
                row["definition"],
                row,
                (
                    (("城里", ipa, romanization, "旧库标准词音"),)
                    if ipa.strip() or romanization.strip()
                    else ()
                ),
                note=row["annotation"],
            )


READERS = {
    UNKNOWN: read_unknown,
    DICTIONARY: read_dictionary,
    LITERARY: read_literary,
    JMCH: read_jmch,
    LEGACY: read_legacy,
}
