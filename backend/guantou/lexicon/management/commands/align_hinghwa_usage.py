"""Repair frozen word_word standard readings, independently of recorded speech."""

import hashlib
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from guantou.dialect_codes import resolve_dialect
from guantou.hinghwa_accents import ROOT
from guantou.hinghwa_usage import is_xianyou_usage, xianyou_usage_area
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import Entry, EvidenceLink, LegacyImportRecord, PronunciationVariant
from lexicon.models import DictionaryEdition, SourceRecord
from lexicon.sources import LEGACY


def original_reading(record, entry):
    """Follow the word ledger and both evidence links, never spelling or row order."""
    raw = record.raw
    ledger = (
        LegacyImportRecord.objects.select_for_update()
        .filter(
            source_system=SOURCE_SYSTEM,
            source_table="word_word",
            source_id=record.source_key,
            target_model=Entry._meta.label,
            target_id=entry.pk,
            action="created",
        )
        .first()
    )
    if not ledger or str(raw.get("id")) != record.source_key:
        return None
    meta = ledger.metadata
    variant_id = meta.get("standard_pronunciation_variant_id")
    links = EvidenceLink.objects.select_for_update().filter(
        evidence_id=meta.get("evidence_record_id"),
        pk__in=meta.get("evidence_link_ids") or [],
        relation_type="submitted",
        evidence__source_type="legacy",
        evidence__citation=f"{SOURCE_SYSTEM}:word_word:{record.source_key}",
    )
    if not variant_id or not links.filter(entry=entry).exists():
        return None
    link = (
        links.select_related("evidence")
        .filter(pronunciation_variant_id=variant_id)
        .first()
    )
    if not link or link.evidence.original_writing.strip() != record.headword:
        return None
    note = raw["annotation"].strip()
    proof = link.evidence.source_metadata
    for name in ("annotation", "standard_pinyin", "standard_ipa"):
        if (proof.get(name) or "").strip() != (raw.get(name) or "").strip():
            return None
    v = (
        PronunciationVariant.objects.select_for_update()
        .filter(
            pk=variant_id,
            entry=entry,
            status="draft",
            usage_note=note,
            ipa=(raw.get("standard_ipa") or "").strip(),
        )
        .first()
    )
    spelling = (raw.get("standard_pinyin") or "").strip()
    if not v or (v.base_romanization, v.surface_romanization) not in {
        (spelling, ""),
        ("", spelling),
    }:
        return None
    # A recorded claim may have the same IPA and pinyin as the book. An
    # independently corroborated or disputed variant needs a human decision.
    if (
        EvidenceLink.objects.filter(pronunciation_variant=v)
        .exclude(pk=link.pk)
        .exists()
    ):
        return None
    return v


class Command(BaseCommand):
    help = "仅校正台账可核的旧词整词仙游标注。默认预览，实写须提供同一版摘要。"

    def add_arguments(self, parser):
        parser.add_argument("--edition-id", required=True, type=int)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expect")

    @transaction.atomic
    def handle(self, *args, **options):
        edition = DictionaryEdition.objects.filter(
            pk=options["edition_id"], source=LEGACY
        ).first()
        root = resolve_dialect(ROOT)
        city = resolve_dialect(f"{ROOT}.莆田.城里")
        if not edition or not root or edition.scope_id != root.pk or not city:
            raise CommandError("请指定莆仙话旧站版次并核实原城里点位")
        try:
            target = xianyou_usage_area()
        except ValueError as error:
            raise CommandError(str(error)) from error
        changes, review, current = [], [], []
        records = (
            SourceRecord.objects.select_for_update()
            .filter(edition=edition, owns_entry=False, notes__contains="仙")
            .order_by("id")
        )
        for record in records:
            if not is_xianyou_usage(record.raw.get("annotation")):
                continue
            entry = Entry.objects.select_for_update().get(pk=record.entry_id)
            variant = original_reading(record, entry)
            if (
                not variant
                or entry.status != "draft"
                or entry.canonical_entry_id
                or entry.identity_note.strip() != record.raw["annotation"].strip()
                or entry.dictionary_records.exclude(pk=record.pk).exists()
                or entry.usage_dialect_id not in {root.pk, city.pk, target.pk}
                or variant.dialect_id not in {city.pk, target.pk}
            ):
                review.append(record.pk)
                continue
            if entry.usage_dialect_id == variant.dialect_id == target.pk:
                current.append(record.pk)
                continue
            changes.append(
                {
                    "record": record.pk,
                    "entry": entry.pk,
                    "variant": variant.pk,
                    "entry_from": entry.usage_dialect_id,
                    "reading_from": variant.dialect_id,
                }
            )
        report = dict(
            edition=edition.pk,
            checksum=edition.checksum,
            target=target.pk,
            changes=changes,
            review=review,
            current=current,
        )
        digest = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
        if options["apply"]:
            if options.get("expect") != digest:
                raise CommandError("预览摘要不一致，未改动任何记录")
            for item in changes:
                entries = Entry.objects.filter(
                    pk=item["entry"], usage_dialect_id=item["entry_from"]
                ).update(usage_dialect=target)
                readings = PronunciationVariant.objects.filter(
                    pk=item["variant"],
                    entry_id=item["entry"],
                    dialect_id=item["reading_from"],
                ).update(dialect=target)
                if entries != 1 or readings != 1:
                    raise CommandError("词条或读音已变化，请重新预览")
        return json.dumps(
            {**report, "digest": digest, "applied": options["apply"]}, sort_keys=True
        )
