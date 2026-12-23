from collections import Counter, defaultdict
from dataclasses import dataclass
import re
import unicodedata


from django.conf import settings
from guantou.models import (
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    LegacyImportRecord,
    PronunciationVariant,
    WritingForm,
)
from guantou.hinghwa_usage import xianyou_usage_area
from guantou.legacy_import import SOURCE_SYSTEM

from .reading_plans import source_reading
from .models import (
    BookDisplay,
    DictionaryEdition,
    SenseRelation,
    SourceIssue,
    SourceRecord,
)
from .parsing import ParsedDefinition, parse_source_definition
from .sources import (
    DICTIONARY,
    LEGACY,
    LITERARY,
    UNKNOWN,
    READERS,
    SOURCES,
    checksum,
    source_key,
    xianyou_annotation,
)


@dataclass
class Imported:
    record: SourceRecord
    senses: dict
    parsed: ParsedDefinition


def normalized(text):
    return unicodedata.normalize("NFC", text.strip())


def normalized_gloss(text):
    return "".join(re.findall(r"[\w\u3400-\u9fff]", normalized(text))).casefold()


def same_reference(reference, item):
    writing = normalized(item.record.headword)
    return normalized(reference.target_writing) == writing


class EditionImporter:
    def __init__(self, source, edition, path, regions, *, publish):
        self.source = source
        self.edition_label = edition
        self.path = path
        self.regions = regions
        self.publish = publish
        self.words = defaultdict(list)
        self.readings = defaultdict(list)
        self.writings = {}
        self.issues = []
        self.counts = Counter()

    def run(self):
        digest = checksum(self.path)
        self.edition, created = DictionaryEdition.objects.get_or_create(
            source=self.source,
            edition=self.edition_label,
            defaults={
                "title": SOURCES[self.source],
                "checksum": digest,
                "scope": self.regions["莆仙"],
                "public": self.publish,
            },
        )
        if self.edition.checksum != digest:
            raise ValueError(f"{self.edition} 的校验和已变化，请为新快照另选版次")
        if self.source not in (LEGACY, UNKNOWN):
            BookDisplay.objects.get_or_create(
                scope=self.edition.scope,
                source=self.source,
                defaults={"anonymous": self.source == DICTIONARY},
            )
        if not created:
            self.counts["existing_records"] = self.edition.records.count()
            if self.publish and not self.edition.public:
                self.publish_existing()
            return self.edition, dict(self.counts)

        rows = list(READERS[self.source](self.path))
        identity_counts = Counter(row.key for row in rows)
        seen = set()
        for row in rows:
            if identity_counts[row.key] > 1:
                # A reading glossary can use one printed address for multiple
                # homophonic records. Keep all distinct lines under a stable
                # content suffix and preserve the ambiguity as an issue.
                row.key = source_key(row.key, row.definition, row.comparison_status)
                if row.key in seen:
                    self.counts["identical_duplicates"] += 1
                    continue
                duplicated_address = True
            else:
                duplicated_address = False
            seen.add(row.key)
            item = self.import_record(row)
            if duplicated_address:
                self.issue(item, "shared-source-address", row.locator)
            self.words[normalized(row.headword)].append(item)
            if self.source == DICTIONARY and row.raw["拼音"].strip():
                self.readings[normalized(row.raw["拼音"])].append(item)
        if self.source not in (LITERARY, UNKNOWN):
            for items in self.words.values():
                for item in items:
                    self.import_references(item)
        SourceIssue.objects.bulk_create(self.issues, batch_size=500)
        self.counts["issues"] = len(self.issues)
        return self.edition, dict(self.counts)

    def publish_existing(self):
        entries = self.edition.records.filter(owns_entry=True).order_by()
        Entry.objects.filter(pk__in=entries.values("entry_id")).update(visibility=True)
        self.edition.public = True
        self.edition.save(update_fields=["public"])
        relations = SenseRelation.objects.filter(
            status=SenseRelation.Status.PENDING,
            origin=SenseRelation.Origin.DICTIONARY,
            batch__isnull=True,
            locked=False,
            evidence__edition=self.edition,
        )
        self.counts["published_relations"] = SenseRelation.objects.filter(
            pk__in=relations.values("pk")
        ).update(status=SenseRelation.Status.PUBLISHED)
        self.counts["published_records"] = self.edition.records.count()

    def import_record(self, row):
        headword = normalized(row.headword)
        if not headword or len(headword) > 160:
            raise ValueError(f"{self.edition} · {row.locator} 的写法无效")
        pron_status = (
            PronunciationVariant.Status.DISPUTED
            if "待复核" in row.comparison_status
            else PronunciationVariant.Status.REVIEWED
        )
        parsed = parse_source_definition(self.source, row.definition, row.note)
        scope_codes = {reading[0] for reading in row.readings}
        scope = (
            self.regions[next(iter(scope_codes))]
            if len(scope_codes) == 1
            else self.regions["莆仙"]
        )
        # Narrow the source's main reading only, never a separate marginal
        # reading or an existing user's recording. Reused rows have a ledger.
        annotated = xianyou_annotation(self.source, row.raw)
        if annotated:
            scope = xianyou_usage_area()
        entry = self.existing_legacy_entry(row)
        reused = entry is not None
        if not reused:
            entry = Entry.objects.create(
                summary=parsed.senses[0].gloss,
                identity_note=row.note[:240] if self.source != LITERARY else "",
                usage_dialect=scope,
                visibility=self.publish,
                status=Entry.Status.REVIEWED,
                metadata={
                    "lexicon_source": self.source,
                    "lexicon_kind": (
                        SourceRecord.Kind.READING
                        if self.source == LITERARY
                        else SourceRecord.Kind.ENTRY
                    ),
                },
            )
            self.attach_writing(entry, headword, EntryWriting.RelationType.PRIMARY)
            traditional = normalized(row.traditional)
            if (
                traditional
                and traditional != headword
                and "一简多繁" not in row.comparison_status
            ):
                self.attach_writing(
                    entry, traditional, EntryWriting.RelationType.ALTERNATE
                )
        evidence = EvidenceRecord.objects.create(
            source_type=(
                {
                    LEGACY: EvidenceRecord.SourceType.LEGACY,
                    UNKNOWN: EvidenceRecord.SourceType.ARCHIVE,
                }.get(self.source, EvidenceRecord.SourceType.BOOK)
            ),
            original_text=row.definition,
            original_writing=row.headword,
            original_gloss=row.definition,
            original_pronunciation="；".join(
                " / ".join(filter(None, reading[1:3])) for reading in row.readings
            )[:240],
            citation=(
                SOURCES[UNKNOWN]
                if self.source == UNKNOWN
                else f"{self.edition} · {row.locator}"
            ),
            source_metadata={
                "dictionary_source": self.source,
                "edition": self.edition.edition,
                "record_key": row.key,
            },
        )
        record = SourceRecord.objects.create(
            edition=self.edition,
            source_key=row.key,
            locator=row.locator[:160],
            kind=(
                SourceRecord.Kind.READING
                if self.source == LITERARY
                else SourceRecord.Kind.ENTRY
            ),
            headword=headword,
            raw=row.raw,
            notes="\n".join(
                filter(None, (parsed.notes, row.note, row.comparison_status))
            ),
            entry=entry,
            evidence=evidence,
            owns_entry=not reused,
        )
        if reused:
            existing_senses = {
                sense.sense_number: sense for sense in entry.senses.all()
            }
            # The original importer kept one unsplit legacy gloss. Do not
            # attach a parsed sub-sense to a different editor-curated sense.
            senses = {}
            for item in parsed.senses:
                match = existing_senses.get(item.number)
                if match and (
                    normalized_gloss(match.gloss) == normalized_gloss(item.gloss)
                    or (
                        len(parsed.senses) == 1
                        and match.gloss.strip() == row.definition.strip()
                    )
                ):
                    senses[item.number] = match
        else:
            senses = {
                sense.sense_number: sense
                for sense in EntrySense.objects.bulk_create(
                    [
                        EntrySense(
                            entry=entry,
                            sense_number=item.number,
                            gloss=item.gloss,
                            examples=item.examples,
                            usage_note=item.usage_note,
                            status=EntrySense.Status.REVIEWED,
                        )
                        for item in parsed.senses
                    ]
                )
            }
            variant_inputs = [
                (region, ipa, romanization, note)
                for region, ipa, romanization, note in row.readings
            ]
            variant_inputs += [
                (reading.region or "莆仙", "", reading.romanization, reading.text)
                for reading in parsed.readings
            ]

            def reading_fields(index, region, ipa, romanization, note):
                fields = source_reading(
                    self.source,
                    self.regions,
                    region,
                    ipa.strip(),
                    romanization.strip(),
                    note,
                    headword,
                )
                if annotated and index < len(row.readings):
                    fields["dialect"] = scope
                return fields

            variants = PronunciationVariant.objects.bulk_create(
                [
                    PronunciationVariant(
                        entry=entry,
                        ipa=ipa.strip(),
                        **reading_fields(index, region, ipa, romanization, note),
                        usage_note=note,
                        status=pron_status,
                        reading_type={
                            "文": PronunciationVariant.ReadingType.LITERARY,
                            "白": PronunciationVariant.ReadingType.COLLOQUIAL,
                        }.get(
                            row.reading_type,
                            (
                                PronunciationVariant.ReadingType.OTHER
                                if row.reading_type
                                else PronunciationVariant.ReadingType.GENERAL
                            ),
                        ),
                    )
                    for index, (region, ipa, romanization, note) in enumerate(
                        variant_inputs
                    )
                ]
            )
            EvidenceLink.objects.bulk_create(
                [
                    EvidenceLink(evidence=evidence, entry=entry),
                    *[
                        EvidenceLink(evidence=evidence, sense=sense)
                        for sense in senses.values()
                    ],
                    *[
                        EvidenceLink(evidence=evidence, pronunciation_variant=variant)
                        for variant in variants
                    ],
                ]
            )
            self.counts["readings"] += len(variants)
            self.counts["senses"] += len(senses)
        item = Imported(record, senses, parsed)
        for kind, excerpt, sense in parsed.issues:
            self.issue(item, kind, excerpt, sense)
        if self.source == LITERARY:
            if row.comparison_status and row.comparison_status != "双源一致":
                self.issue(item, "reading-source-note", row.comparison_status)
            if not row.readings:
                self.issue(item, "missing-reading", row.definition)
        if reused:
            self.counts["reused_entries"] += 1
        self.counts["records"] += 1
        return item

    def existing_legacy_entry(self, row):
        if self.source != LEGACY:
            return None
        target_id = (
            LegacyImportRecord.objects.filter(
                source_system=SOURCE_SYSTEM,
                source_table="word_word",
                source_id=row.key,
                target_model=Entry._meta.label,
            )
            .values_list("target_id", flat=True)
            .first()
        )
        if target_id is None:
            if settings.ENVIRONMENT == "production":
                raise ValueError(
                    f"缺少旧词条 #{row.key} 的切换台账，请先导入同一份冻结快照"
                )
            return None
        try:
            return Entry.objects.get(pk=target_id)
        except Entry.DoesNotExist:
            raise ValueError(f"旧词条 #{row.key} 的已映射词条不存在") from None

    def attach_writing(self, entry, text, relation):
        writing = self.writings.get(text)
        if writing is None:
            writing = WritingForm.objects.create(
                text=text,
                normalized_text=text,
                form_type=WritingForm.FormType.UNCERTAIN,
                language_tag="zh",
            )
            self.writings[text] = writing
        EntryWriting.objects.create(
            entry=entry,
            writing=writing,
            relation_type=relation,
            status=EntryWriting.Status.REVIEWED,
        )

    def issue(self, item, kind, excerpt, number=None):
        self.issues.append(
            SourceIssue(
                record=item.record, code=kind, excerpt=excerpt, sense_number=number
            )
        )

    def import_references(self, item):
        for reference in item.parsed.references:
            source_sense = item.senses.get(reference.source_number)
            if source_sense is None:
                self.issue(
                    item,
                    "ambiguous-source-sense",
                    reference.text,
                    reference.source_number,
                )
                continue
            candidates = self.reference_targets(item, reference, source_sense)
            if len(candidates) != 1:
                code = "missing-target" if not candidates else "ambiguous-target-sense"
                self.issue(item, code, reference.text, reference.source_number)
                continue
            other, target_sense = candidates[0]
            region = self.regions.get(reference.region)
            relation, created = SenseRelation.objects.get_or_create(
                source=source_sense,
                target=target_sense,
                kind=reference.kind,
                region=region,
                defaults={
                    "origin": SenseRelation.Origin.DICTIONARY,
                    "status": (
                        SenseRelation.Status.PUBLISHED
                        if self.publish
                        else SenseRelation.Status.PENDING
                    ),
                    "excerpt": reference.text,
                },
            )
            if created:
                relation.evidence.add(item.record, other.record)
                self.counts["sense_relations"] += 1

    def reference_targets(self, item, reference, source_sense):
        if reference.target_reading:
            named = self.readings.get(normalized(reference.target_reading), ())
            named = [
                other
                for other in named
                if normalized(other.record.headword) == normalized(item.record.headword)
            ]
        else:
            named = self.words.get(normalized(reference.target_writing), ())
        candidates = [
            (other, sense)
            for other in named
            for sense in other.senses.values()
            if sense.pk != source_sense.pk
            and (
                reference.target_number is None
                or sense.sense_number == reference.target_number
            )
            and (
                reference.region is None
                or other.record.entry.usage_dialect_id
                in {
                    self.regions[reference.region].id,
                    self.regions["莆仙"].id,
                }
            )
        ]
        if len(candidates) <= 1:
            return candidates
        # An explicit inverse pointer to the original numbered sense is
        # stronger than headword identity; equality of the cleaned gloss is
        # only used when exact and unique.
        exact = [
            (other, sense)
            for other, sense in candidates
            if any(
                reverse.source_number == sense.sense_number
                and same_reference(reverse, item)
                and reverse.target_number in (None, source_sense.sense_number)
                for reverse in other.parsed.references
            )
        ]
        if len(exact) == 1:
            return exact
        source_gloss = normalized_gloss(source_sense.gloss)
        exact = [
            (other, sense)
            for other, sense in candidates
            if source_gloss and normalized_gloss(sense.gloss) == source_gloss
        ]
        return exact if len(exact) == 1 else candidates
