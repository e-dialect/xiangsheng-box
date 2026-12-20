"""Compare the published JMCH and old-site editions and register historical credit."""

from collections import Counter, defaultdict
from itertools import combinations
import json

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import Entry, EvidenceLink, EvidenceRecord, LegacyImportRecord
from lexicon.management.commands.link_hinghwa_transcriptions import digest, signature
from lexicon.models import DictionaryEdition, LegacyBookCredit, SourceRecord
from lexicon.sources import JMCH, LEGACY

FIELDS = {
    JMCH: ("zi", "zou", "py", "ipa"),
    LEGACY: ("word", "definition", "standard_pinyin", "standard_ipa"),
}
FIELD_LABELS = ("headword", "definition", "pinyin", "ipa")
THREE_FIELDS = tuple(combinations(range(len(FIELD_LABELS)), 3))
MATCH = LegacyBookCredit.Match


def get_editions(edition, *, apply):
    query = DictionaryEdition.objects.filter(
        source__in=FIELDS, edition=edition, public=True
    )
    if apply:
        query = query.select_for_update()
    editions = {row.source: row for row in query}
    if (
        set(editions) != set(FIELDS)
        or len({row.scope_id for row in editions.values()}) != 1
    ):
        raise CommandError("须有同一地区、同一版次的公开简明词汇与旧站词条")
    return editions


def source_rows(edition, *, apply):
    query = edition.records.filter(kind=SourceRecord.Kind.ENTRY).select_related(
        "evidence", "entry"
    )
    if apply:
        query = query.select_for_update(of=("self",))
    return {row.source_key: row for row in query}


def snapshot(record, edition):
    raw, evidence = record.raw, record.evidence
    if not isinstance(raw, dict) or str(raw.get("id")) != record.source_key:
        return None
    values = tuple(raw.get(field) for field in FIELDS[edition.source])
    if not all(isinstance(value, str) for value in values):
        return None
    writing, gloss, pinyin, ipa = values
    if (
        not writing.strip()
        or record.headword != writing.strip()
        or evidence.original_writing != writing
        or evidence.original_gloss != gloss
        or evidence.original_text != gloss
        or evidence.original_pronunciation
        != " / ".join(filter(None, (ipa, pinyin)))[:240]
        or evidence.source_type
        != (
            EvidenceRecord.SourceType.BOOK
            if edition.source == JMCH
            else EvidenceRecord.SourceType.LEGACY
        )
        or evidence.source_metadata
        != {
            "dictionary_source": edition.source,
            "edition": edition.edition,
            "record_key": record.source_key,
        }
    ):
        return None
    return values


def institutional_account():
    accounts = list(
        LegacyImportRecord.objects.filter(
            source_system=SOURCE_SYSTEM,
            source_table="auth_user",
            target_model=User._meta.label,
            metadata__book_source=True,
            metadata__locked=True,
        )
    )
    if (
        len(accounts) != 1
        or not accounts[0].source_id.isascii()
        or not accounts[0].source_id.isdecimal()
    ):
        raise CommandError("旧站原书机构账号须有唯一可追溯的锁定账本记录")
    ledger = accounts[0]
    account = User.objects.filter(
        pk=ledger.target_id, username="兴化语记", is_active=False
    ).first()
    if account is None or account.has_usable_password():
        raise CommandError("旧站原书机构账号未通过锁定身份核验")
    return int(ledger.source_id), account.pk


def institutional_proofs(rows, snapshots):
    """Reconcile edition, old entry ledger, evidence link and attribution ledger."""
    source_user, account_id = institutional_account()
    ledgers = {
        row.source_id: row
        for row in LegacyImportRecord.objects.filter(
            source_system=SOURCE_SYSTEM,
            source_table="word_word",
            target_model=Entry._meta.label,
        )
        if row.source_id in rows and isinstance(row.metadata, dict)
    }
    proof_ids = {
        ledger.metadata.get("evidence_record_id")
        for ledger in ledgers.values()
        if type(ledger.metadata.get("evidence_record_id")) is int
    }
    proofs = EvidenceRecord.objects.filter(
        pk__in=proof_ids, source_type=EvidenceRecord.SourceType.LEGACY
    ).in_bulk()
    links = {
        (key, entry, evidence)
        for key, entry, evidence in EvidenceLink.objects.filter(
            evidence_id__in=proof_ids,
            entry_id__isnull=False,
            relation_type=EvidenceLink.RelationType.SUBMITTED,
        ).values_list("pk", "entry_id", "evidence_id")
    }
    result, rejected = {}, {}
    for key, record in rows.items():
        value = snapshots.get(key)
        ledger = ledgers.get(key)
        proof = (
            proofs.get(ledger.metadata.get("evidence_record_id")) if ledger else None
        )
        if proof is None or not isinstance(proof.source_metadata, dict):
            rejected[key] = "missing_legacy_proof"
            continue
        signer = proof.source_metadata.get("contributor_id")
        if type(signer) is not int or signer != source_user:
            rejected[key] = "other_attribution"
            continue
        linked = ledger.metadata.get("evidence_link_ids")
        legacy_entry = record.entry.metadata.get("legacy", {})
        if (
            value is None
            or record.owns_entry
            or not record.entry.visibility
            or record.entry.status == Entry.Status.REDIRECTED
            or ledger.target_id != record.entry_id
            or not key.isascii()
            or not key.isdecimal()
            or legacy_entry
            != {"system": SOURCE_SYSTEM, "table": "word_word", "id": int(key)}
            or proof.contributor_id != account_id
            or proof.citation != f"{SOURCE_SYSTEM}:word_word:{key}"
            or proof.source_metadata.get("visibility") is not True
            or not isinstance(linked, list)
            or not any(
                type(pk) is int and (pk, record.entry_id, proof.pk) in links
                for pk in linked
            )
        ):
            rejected[key] = "conflicting_legacy_proof"
            continue
        writing, definition, pinyin, ipa = value
        if (
            proof.original_writing != writing
            or proof.original_gloss != definition
            or proof.original_text != definition
            or proof.original_pronunciation != (pinyin or ipa)
            or proof.source_metadata.get("standard_pinyin") != pinyin
            or proof.source_metadata.get("standard_ipa") != ipa
            or proof.source_metadata.get("annotation") != record.raw.get("annotation")
        ):
            rejected[key] = "conflicting_legacy_proof"
            continue
        result[key] = proof.pk
    return result, rejected


def match_snapshots(legacy, books):
    """Pair a complete match first, then a unique pair with one changed field.

    Both directions must be unique within the published editions. Other old
    contributors can block an ambiguous pair without receiving the book credit.
    """
    left = {key: signature(values) for key, values in legacy.items()}
    right = {key: signature(values) for key, values in books.items()}
    left_count, right_count = Counter(left.values()), Counter(right.values())
    right_exact = {value: key for key, value in right.items()}
    pairs = {
        key: (right_exact[value], MATCH.EXACT, ())
        for key, value in left.items()
        if value[0]
        and value[1]
        and (value[2] or value[3])
        and left_count[value] == right_count[value] == 1
    }
    paired_books = {pair[0] for pair in pairs.values()}
    book_index = defaultdict(list)
    for key, value in right.items():
        if key in paired_books:
            continue
        for columns in THREE_FIELDS:
            proof = tuple(value[index] for index in columns)
            if all(proof):
                book_index[columns, proof].append(key)
    candidates, reverse = defaultdict(set), defaultdict(set)
    for key, value in left.items():
        if key in pairs:
            continue
        for columns in THREE_FIELDS:
            proof = tuple(value[index] for index in columns)
            for book in book_index.get((columns, proof), ()):
                candidates[key].add(book)
                reverse[book].add(key)
    for key, possible in candidates.items():
        if len(possible) != 1:
            continue
        book = next(iter(possible))
        if len(reverse[book]) != 1:
            continue
        changed = tuple(
            field
            for field, first, second in zip(
                FIELD_LABELS, left[key], right[book], strict=True
            )
            if first != second
        )
        if len(changed) == 1:
            pairs[key] = (book, MATCH.REVISED, changed)
    return pairs, candidates


class Command(BaseCommand):
    help = "核对旧站机构署名与同版《莆仙方言简明词汇》，只新增来源对照。默认预演。"

    def add_arguments(self, parser):
        parser.add_argument("--edition", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expect", help="指定预演计划 SHA-256")
        parser.add_argument(
            "--details",
            action="store_true",
            help="报告两份词表每条记录的对勘结果与原生键",
        )

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                result = self.reconcile(options)
        except IntegrityError as error:
            raise CommandError("已有对照结果变化，请重新预演；本次未写入") from error
        self.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True))

    def reconcile(self, options):
        apply = options["apply"]
        editions = get_editions(options["edition"], apply=apply)
        books = source_rows(editions[JMCH], apply=apply)
        legacy = source_rows(editions[LEGACY], apply=apply)
        snapshots = {
            key: value
            for key, record in legacy.items()
            if (value := snapshot(record, editions[LEGACY])) is not None
        }
        book_snapshots = {
            key: value
            for key, record in books.items()
            if (value := snapshot(record, editions[JMCH])) is not None
        }
        proofs, rejected = institutional_proofs(legacy, snapshots)
        match, candidates = match_snapshots(snapshots, book_snapshots)
        current = LegacyBookCredit.objects.filter(record__edition=editions[LEGACY])
        if apply:
            current = current.select_for_update()
        existing = {row.record_id: row for row in current}
        existing_originals = defaultdict(set)
        for row in existing.values():
            if row.original_id is not None:
                existing_originals[row.original_id].add(row.record_id)

        details, inserted, count = [], [], Counter()
        book_matches = {}
        for key, record in legacy.items():
            prior = existing.pop(record.pk, None)
            if key in rejected:
                count[rejected[key]] += 1
                if prior:
                    count["existing_conflict"] += 1
                details.append(
                    {"legacy": key, "status": rejected[key], "existing": bool(prior)}
                )
                continue
            book, state, changes = match.get(key, (None, MATCH.UNPAIRED, ()))
            book_id = books[book].pk if book is not None else None
            target = (proofs[key], book_id, state)
            count[state] += 1
            if book:
                book_matches[book] = key
            if prior:
                same = (prior.proof_id, prior.original_id, prior.match) == target
                action = "existing" if same else "existing_conflict"
            elif existing_originals[book_id] - {record.pk}:
                action = "existing_conflict"
            else:
                action = "insert"
                inserted.append(
                    LegacyBookCredit(
                        record_id=record.pk,
                        proof_id=proofs[key],
                        original_id=book_id,
                        match=state,
                    )
                )
            count[action] += 1
            details.append(
                {
                    "legacy": key,
                    "book": book,
                    "status": state,
                    "changes": changes,
                    "action": action,
                    "candidates": sorted(candidates.get(key, ())) if not book else [],
                }
            )
        count["existing_conflict"] += len(existing)
        fingerprint = digest(
            [options["edition"], [editions[key].checksum for key in FIELDS], details]
        )
        if options["expect"] and options["expect"] != fingerprint:
            raise CommandError("对勘与预演计划不一致")
        if apply and inserted:
            LegacyBookCredit.objects.bulk_create(inserted, batch_size=500)
        result = {
            **{
                key: count[key]
                for key in (
                    MATCH.EXACT,
                    MATCH.REVISED,
                    MATCH.UNPAIRED,
                    "existing",
                    "existing_conflict",
                    "insert",
                    "other_attribution",
                    "missing_legacy_proof",
                    "conflicting_legacy_proof",
                )
            },
            "edition": options["edition"],
            "legacy_rows": len(legacy),
            "book_rows": len(books),
            "verified_attributions": len(proofs),
            "unpaired_book_rows": len(books) - len(book_matches),
            "invalid_book_snapshots": len(books) - len(book_snapshots),
            "sha256": fingerprint,
            "applied": apply,
        }
        if options["details"]:
            result["legacy_details"] = details
            result["book_details"] = [
                {
                    "book": key,
                    "legacy": book_matches.get(key),
                    "snapshot_verified": key in book_snapshots,
                }
                for key in books
            ]
        return result
