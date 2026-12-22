"""Reindex only ledger-owned fields that still equal their immutable source."""

import json
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models.functions import Length

from guantou.hinghwa_usage import xianyou_usage_area
from guantou.legacy_import import SOURCE_SYSTEM
from user.archive_settings import archive_source_ids
from guantou.models import Entry, EvidenceLink, LegacyImportRecord, PronunciationVariant
from guantou.reading_scheme import PLAN_FIELDS, VERSION, jmch_fields
from lexicon.citation_evidence import CitationGuide
from lexicon.models import SourceRecord
from lexicon.jmch_review import REPAIR_VERSION
from lexicon.parsing import parse_definition
from lexicon.reading_plans import BOOK_NOTE, JMCH_NOTE, LITERARY_NOTE, source_reading
from lexicon.sources import DICTIONARY, JMCH, LITERARY, LEGACY, xianyou_annotation
from .import_hinghwa_lexicon import dialects

UPDATE_FIELDS = (
    *PLAN_FIELDS,
    "ipa_context",
    "dialect",
    "base_romanization",
    "surface_romanization",
)


def matches(v, ipa, spelling, citation):
    if v.ipa != ipa.strip():
        return False
    current = (v.base_romanization, v.surface_romanization)
    return current == ("", spelling.strip()) or (
        citation and current == (spelling.strip(), "")
    )


def book_forms(row, v, regions, guide):
    source = row.edition.source
    raw = row.raw
    annotated = xianyou_annotation(source, raw)
    if source == DICTIONARY and v.usage_note == BOOK_NOTE:
        columns = (("莆", "城里", "莆田IPA"), ("仙", "城关", "仙游IPA"))
        for region, child, key in columns:
            if v.dialect_id in {regions[child].id, regions[region].id}:
                ipa = raw.get(key, "").strip()
                spelling = raw.get("拼音", "").strip()
                if ipa and matches(v, ipa, spelling, False):
                    return source_reading(
                        source,
                        regions,
                        region,
                        ipa,
                        spelling,
                        v.usage_note,
                        row.headword,
                        guide,
                    )
    elif source == DICTIONARY and not v.ipa and not v.base_romanization:
        for item in parse_definition(raw.get("释义", "")).readings:
            region = item.region or "莆仙"
            if (
                region in regions
                and v.dialect_id == regions[region].id
                and item.text == v.usage_note
                and item.romanization.strip() == v.surface_romanization
            ):
                return source_reading(
                    source,
                    regions,
                    region,
                    "",
                    v.surface_romanization,
                    v.usage_note,
                    row.headword,
                    guide,
                )
    elif source == JMCH and v.usage_note == JMCH_NOTE:
        ipa, spelling = raw.get("ipa", "").strip(), raw.get("py", "").strip()
        area = xianyou_usage_area() if annotated else regions["城里"]
        if v.dialect_id == area.id and matches(v, ipa, spelling, True):
            return {**jmch_fields(ipa, spelling), "dialect": area}
    elif source == LITERARY and v.usage_note == LITERARY_NOTE:
        spelling = raw.get("方言拼音", "").strip()
        area = xianyou_usage_area() if annotated else regions["莆仙"]
        if v.dialect_id == area.id and spelling and matches(v, "", spelling, False):
            fields = source_reading(
                source, regions, "莆仙", "", spelling, v.usage_note, row.headword, guide
            )
            return {**fields, "dialect": area}
    return None


def owned_books(records, regions, guide):
    proofs = (
        EvidenceLink.objects.filter(
            evidence__sourcerecord__in=records.filter(owns_entry=True),
            pronunciation_variant__isnull=False,
        )
        .select_related("evidence__sourcerecord__edition", "pronunciation_variant")
        .order_by("id")
    )
    for link in proofs.iterator(chunk_size=600):
        row, v = link.evidence.sourcerecord, link.pronunciation_variant
        if v.entry_id != row.entry_id or v.status == "rejected":
            continue
        if row.edition.source == DICTIONARY or v.usage_note in {
            JMCH_NOTE,
            LITERARY_NOTE,
        }:
            yield row, v, book_forms(row, v, regions, guide)


def owned_legacy(records, regions, guide):
    try:
        book_source, _ = archive_source_ids()
    except ValueError:
        return
    publisher = (
        LegacyImportRecord.objects.filter(
            source_system=SOURCE_SYSTEM,
            source_table="auth_user",
            source_id=str(book_source),
            target_model="auth.User",
        )
        .values_list("target_id", flat=True)
        .first()
    )
    if publisher is None:
        return
    from django.contrib.auth import get_user_model

    if not get_user_model().objects.filter(pk=publisher, username="兴化语记").exists():
        return
    entries = {
        r.entry_id: r
        for r in records.filter(
            owns_entry=False, edition__source=LEGACY
        ).select_related("edition")
    }
    ledger = {
        record.metadata.get("standard_pronunciation_variant_id"): record
        for record in LegacyImportRecord.objects.filter(
            source_system=SOURCE_SYSTEM,
            source_table="word_word",
            target_model=Entry._meta.label,
            target_id__in=records.filter(edition__source=LEGACY).values("entry_id"),
        ).iterator()
        if record.metadata.get("standard_pronunciation_variant_id")
    }
    links = (
        EvidenceLink.objects.filter(
            pronunciation_variant_id__in=ledger.keys(),
            pronunciation_variant__dialect=regions["城里"],
            evidence__contributor_id=publisher,
        )
        .select_related("evidence", "pronunciation_variant")
        .order_by("pk")
    )
    for link in links.iterator(chunk_size=500):
        v = link.pronunciation_variant
        row = entries.get(v.entry_id)
        record = ledger[v.id]
        data = link.evidence.source_metadata
        if (
            not row
            or record.target_id != v.entry_id
            or row.source_key != record.source_id
            or link.evidence_id != record.metadata.get("evidence_record_id")
            or data.get("contributor_id") != book_source
            or v.status == "rejected"
        ):
            continue
        ipa, spelling = (row.raw.get("standard_ipa") or "").strip(), (
            row.raw.get("standard_pinyin") or ""
        ).strip()
        intact = (
            link.evidence.original_writing.strip() == row.headword
            and ipa == (data.get("standard_ipa") or "").strip()
            and spelling == (data.get("standard_pinyin") or "").strip()
            and matches(v, ipa, spelling, True)
        )
        yield row, v, jmch_fields(ipa, spelling) if intact else None


class Command(BaseCommand):
    help = "按原始书证转换两本书的注音，修正简明词汇及旧库标准读音的本调与连读标识。默认预览。"

    def add_arguments(self, parser):
        parser.add_argument("--edition", required=True)
        parser.add_argument(
            "--exceptions",
            type=Path,
            help="将未能转换的书证编号和原因另存为私有 JSON，不含用户信息",
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--notes-only",
            action="store_true",
            help="只更新相同转写版本的异注说明，不重写拼音或调号",
        )
        parser.add_argument(
            "--expect-changes", type=int, help="数量与预演不一致时整批回滚"
        )

    @transaction.atomic
    def handle(self, *args, **options):
        regions = dialects()
        records = SourceRecord.objects.filter(
            edition__edition=options["edition"],
            edition__scope=regions["莆仙"],
            entry__usage_dialect_id__in=regions["莆仙"].descendant_ids(),
            edition__source__in=[JMCH, DICTIONARY, LITERARY, LEGACY],
        )
        if not records.exists():
            raise CommandError("未找到莆仙话指定版次")
        counts = Counter()
        held = []
        touched = set()
        updated = []
        if options["notes_only"]:
            # single_conflict only compares isolated characters. Narrow both
            # the guide and the ledger scan before locking an active database.
            records = (
                records.exclude(edition__source=LITERARY)
                .alias(word_length=Length("headword"))
                .filter(word_length=1)
            )
        guide = CitationGuide.build(records)

        def flush():
            if updated and options["apply"]:
                PronunciationVariant.objects.bulk_update(
                    updated,
                    ["plan_note"] if options["notes_only"] else UPDATE_FIELDS,
                    batch_size=120,
                )
            updated.clear()

        for generator in (owned_books, owned_legacy):
            for row, v, fields in generator(records, regions, guide):
                source = row.edition.source
                if source == DICTIONARY and v.usage_note != BOOK_NOTE:
                    source += ".notes"
                if v.plan_version == REPAIR_VERSION or v.plan_version.startswith(
                    "manual-"
                ):
                    counts["manual_preserved"] += 1
                    continue
                if v.id in touched:
                    raise CommandError("存在重复的读音书证，已中止")
                touched.add(v.id)
                counts[source + ".examined"] += 1
                if (
                    fields
                    and source in (DICTIONARY, JMCH, LEGACY)
                    and fields.get("dialect", regions["城里"]).pk == regions["城里"].pk
                    and (
                        warning := guide.single_conflict(
                            row.headword,
                            v.ipa,
                            fields["plan_romanization"],
                            book=source == DICTIONARY,
                        )
                    )
                ):
                    fields["plan_note"] = warning
                    counts[source + ".conflict"] += 1
                    held.append(
                        dict(
                            source=source,
                            source_key=row.source_key,
                            variant=v.id,
                            reason="conflict",
                        )
                    )
                if options["notes_only"] and (
                    not fields
                    or fields["plan_version"] != v.plan_version
                    or fields["plan_romanization"] != v.plan_romanization
                    or not fields["plan_note"].startswith("跨书异注")
                    or (v.plan_note and not v.plan_note.startswith("跨书异注"))
                ):
                    continue
                if fields is None or not fields["plan_romanization"]:
                    reason = "source_changed" if fields is None else "notation"
                    held.append(
                        dict(
                            source=source,
                            source_key=row.source_key,
                            variant=v.id,
                            reason=reason,
                        )
                    )
                    counts[source + "." + reason] += 1
                    if fields is None:
                        continue
                    # Missing or incomplete external conversion tables are not
                    # evidence that a previously indexed spelling is invalid.
                    # Report this row for review instead of erasing the plan.
                    if v.plan_romanization:
                        counts["unresolved_preserved"] += 1
                        continue
                elif "待核" in fields["plan_note"]:
                    counts[source + ".partial"] += 1
                    held.append(
                        dict(
                            source=source,
                            source_key=row.source_key,
                            variant=v.id,
                            reason="partial",
                        )
                    )
                else:
                    counts[source + ".converted"] += 1
                    if fields["plan_note"].startswith("据《莆仙方言简明词汇》同词"):
                        counts[source + ".paired"] += 1
                changed = False
                for name, value in fields.items():
                    if options["notes_only"] and name != "plan_note":
                        continue
                    if name == "dialect":
                        name, value = "dialect_id", value.pk
                    if getattr(v, name) != value:
                        setattr(v, name, value)
                        changed = True
                if changed:
                    updated.append(v)
                    counts["changed"] += 1
                if len(updated) >= 400:
                    flush()
        flush()
        if (
            options["expect_changes"] is not None
            and counts["changed"] != options["expect_changes"]
        ):
            raise CommandError("变更数量与预演不符，本批次已取消")
        if options["exceptions"]:
            options["exceptions"].write_text(
                json.dumps(held, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        self.stdout.write(
            json.dumps(
                dict(rule=VERSION, apply=options["apply"], counts=counts),
                ensure_ascii=False,
            )
        )
