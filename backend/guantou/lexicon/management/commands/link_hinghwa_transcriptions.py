"""Carry an exact, public JMCH concept back to the site's original transcription.

No concept is created. Only the approved institutional import ledger is eligible.
Entries, recording links, comments, IDs and editorial status stay independent.
"""

from collections import Counter, defaultdict
import hashlib
import json
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from guantou.models import Entry, EntrySenseConcept
from lexicon.attested_labels import (
    anchor_rows,
    book_anchor,
    historical_signature,
    original_senses,
    verified_legacy_rows,
)
from lexicon.models import DictionaryEdition, ExpressionSource, SourceRecord
from lexicon.sources import JMCH, LEGACY
from siteconfig.stations import root_for

EXACT = EntrySenseConcept.RelationType.EXACT
NOTE = "简明词汇原词转录 · "
BOUNDARY = re.compile(r"(?<=[0-9])[ \t]+(?=[^\s\d])")


def signature(values):
    # Never collapse spacing in the definition or inside an unmarked syllable.
    writing, definition, pinyin, ipa = values
    return writing, definition, BOUNDARY.sub("", pinyin), BOUNDARY.sub("", ipa)


def digest(values):
    return hashlib.sha256(
        json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def unique_sources(editions):
    count = Counter()
    rows = SourceRecord.objects.filter(
        edition__in=editions,
        kind=SourceRecord.Kind.ENTRY,
    ).select_related("edition", "evidence")
    for row in rows.iterator(chunk_size=500):
        book = row.edition.source == JMCH
        key = historical_signature(row, row.raw, book=book)
        if key:
            count[book, signature(key)] += 1
    return count


def by_sense(editions):
    links, proofs = defaultdict(list), defaultdict(list)
    rows = (
        EntrySenseConcept.objects.filter(
            sense__source_anchors__record__edition__in=editions
        )
        .select_related("concept__lexicon_profile")
        .distinct()
    )
    for row in rows.select_for_update():
        links[row.sense_id].append(row)
    for link_id, record_id, proof_id in ExpressionSource.objects.filter(
        link__in=rows
    ).values_list("link_id", "record_id", "pk"):
        proofs[link_id].append((record_id, proof_id))
    return links, proofs


def originals(root, editions, scope, unique, links, proofs):
    records = {}
    rows = anchor_rows(scope, editions.filter(source=JMCH), require_cue=False)
    for row in rows.defer(None).iterator(chunk_size=500):
        claims = links[row.sense_id]
        if len(claims) != 1:
            continue
        claim = claims[0]
        profile = getattr(claim.concept, "lexicon_profile", None)
        if (
            not profile
            or not profile.public
            or profile.scope_id != root.pk
            or claim.relation_type != EXACT
            or len(proofs[claim.id]) != 1
            or proofs[claim.id][0][0] != row.record_id
            or not book_anchor(row)
            or not row.record.owns_entry
            or row.record.entry.summary != row.gloss
            or len(original_senses(row.record.evidence.original_gloss)) != 1
        ):
            continue
        values = historical_signature(row.record, row.record.raw, book=True)
        if values and unique[True, signature(values)] == 1:
            # Historical transfers keep their exact proof on replay. A source
            # that now has multiple attested senses cannot authorise a new
            # whole-transcription link to its first meaning.
            single = len(original_senses(row.record.evidence.original_gloss, JMCH)) == 1
            records[signature(values)] = row.code, claim.concept, single
    return records


def plan(root, edition):
    editions = DictionaryEdition.objects.filter(
        scope=root, source__in=[JMCH, LEGACY], edition=edition, public=True
    )
    if set(editions.values_list("source", flat=True)) != {JMCH, LEGACY}:
        raise CommandError("须有同版的公开简明词汇与旧站词条")
    scope = root.descendant_ids()
    unique = unique_sources(editions)
    links, proofs = by_sense(editions)
    books = originals(root, editions, scope, unique, links, proofs)
    rows = list(
        anchor_rows(scope, editions.filter(source=LEGACY), require_cue=False).defer(
            None
        )
    )
    new, owned, report = [], [], Counter()
    # A previous link with a changed sense, book, profile or proof must be
    # investigated. Do not silently move, erase or re-label it on replay.
    managed = {
        link.pk
        for group in links.values()
        for link in group
        if link.note.startswith(NOTE) and link.created_by_id is None
    }
    for row, source in verified_legacy_rows(rows):
        report["verified_legacy"] += 1
        key = signature(source)
        if (
            key not in books
            or unique[False, key] != 1
            or row.record.entry.status != Entry.Status.DRAFT
        ):
            continue
        source_code, concept, single = books[key]
        note = NOTE + digest([edition, row.code, source_code, concept.code, key])
        existing = links[row.sense_id]
        if not existing and not row.reviewed_proof_id:
            if not single:
                report["multiple_original_senses"] += 1
                continue
            new.append((row.sense_id, row.record_id, concept.pk, note))
        elif len(existing) == 1:
            prior = existing[0]
            if (
                prior.pk in managed
                and prior.note == note
                and prior.concept_id == concept.pk
                and prior.relation_type == EXACT
                and not row.reviewed_proof_id
                and len(proofs[prior.pk]) == 1
                and proofs[prior.pk][0][0] == row.record_id
            ):
                owned.append((prior.pk, note))
                managed.remove(prior.pk)
            else:
                report["protected"] += 1
        else:
            report["protected"] += 1
    if managed:
        raise CommandError(f"{len(managed)} 项旧转录依据有变，请先复核")
    return new, owned, report


class Command(BaseCommand):
    help = "仅为与原书同词、同释义、同拼音和同 IPA 的旧站署名转录补概念。默认只读。"

    def add_arguments(self, parser):
        parser.add_argument("--edition", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--withdraw", action="store_true")
        parser.add_argument("--expect", help="可指定预演的 SHA256 防止核对后发生漂移")

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                root = root_for("pxm")
                if root is None:
                    raise CommandError("须先配置莆仙站")
                new, owned, report = plan(root, options["edition"])
                withdraw = options["withdraw"]
                selected = (
                    [note for _, note in owned]
                    if withdraw
                    else [row[-1] for row in new]
                )
                fingerprint = digest(sorted(selected))
                if options["expect"] and fingerprint != options["expect"]:
                    raise CommandError("来源匹配结果与预演不一致")
                if options["apply"]:
                    if withdraw:
                        EntrySenseConcept.objects.filter(
                            pk__in=[pk for pk, _ in owned]
                        ).delete()
                    else:
                        created = EntrySenseConcept.objects.bulk_create(
                            [
                                EntrySenseConcept(
                                    sense_id=sense,
                                    concept_id=concept,
                                    relation_type=EXACT,
                                    note=note,
                                )
                                for sense, _, concept, note in new
                            ],
                            batch_size=500,
                        )
                        ExpressionSource.objects.bulk_create(
                            [
                                ExpressionSource(link=link, record_id=record)
                                for link, (_, record, _, _) in zip(
                                    created, new, strict=True
                                )
                            ],
                            batch_size=500,
                        )
        except (IntegrityError, LookupError) as exc:
            raise CommandError("地区或数据已变化，请重新核对") from exc
        self.stdout.write(
            json.dumps(
                {
                    **report,
                    "existing": len(owned),
                    "changes": len(selected),
                    "action": "withdraw" if withdraw else "link",
                    "applied": options["apply"],
                    "sha256": fingerprint,
                },
                sort_keys=True,
            )
        )
