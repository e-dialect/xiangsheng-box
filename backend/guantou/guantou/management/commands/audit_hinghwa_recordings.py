"""Check the frozen import graph. Never reassign a word by its display text."""

from collections import Counter, defaultdict
import hashlib
import json

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from guantou.dialect_codes import resolve_dialect
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.legacy_recordings import CLIP_TABLE, WORD_TABLE, ledger, original_labels
from guantou.models import (
    CurationAction,
    Entry,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)
from guantou.reading_scheme import citation_plan, spellings
from lexicon.models import SourceRecord
from lexicon.sources import LEGACY


def preview_credits():
    """A restored public byline need not own the frozen anonymous evidence."""
    from user.preview_wechat import all_imported_bindings, enabled

    if not enabled():
        return None, set()
    frozen = (
        ledger("auth_user", User)
        .filter(source_id="1", metadata__book_source=False, metadata__locked=True)
        .values_list("target_id", flat=True)
        .first()
    )
    if (
        not frozen
        or not User.objects.filter(
            pk=frozen, is_active=False, is_staff=False, is_superuser=False
        ).exists()
    ):
        return None, set()
    owners = Counter(all_imported_bindings().values_list("target_id", flat=True))
    return frozen, {pk for pk, count in owners.items() if count == 1 and pk != frozen}


def standard_claims(words, formal, variants, counts):
    """Verify the imported word's own standard form, never a spelling match."""
    city = resolve_dialect("闽.莆仙.莆田.城里")
    if not city or city.qualified_code != "闽.莆仙.莆田.城里":
        return {}
    ids = Counter(
        w.metadata.get("standard_pronunciation_variant_id") for w in words.values()
    )
    entries = Counter(w.target_id for w in words.values())
    candidates = EvidenceLink.objects.filter(
        relation_type="submitted",
        evidence__source_type=EvidenceRecord.SourceType.LEGACY,
        evidence__source_metadata__has_key="standard_pinyin",
        pronunciation_variant__plan_version="",
        pronunciation_variant__dialect=city,
    ).select_related("evidence", "pronunciation_variant__entry")
    entry_links = {
        (pk, proof, entry)
        for pk, proof, entry in EvidenceLink.objects.filter(
            relation_type="submitted",
            entry_id__in=entries,
        ).values_list("id", "evidence_id", "entry_id")
    }
    standards = {}
    frozen, owners = preview_credits()
    for link in candidates:
        row = link.pronunciation_variant
        entry = row.entry
        proof = link.evidence
        data = proof.source_metadata
        key = (entry.metadata or {}).get("legacy") or {}
        source = key.get("id") if isinstance(key, dict) else None
        word = words.get(str(source))
        if not word or type(source) is not int or source <= 0:
            continue
        meta = word.metadata
        claim_ids = meta.get("evidence_link_ids")
        pinyin = data.get("standard_pinyin")
        ipa = data.get("standard_ipa")
        # The known publisher's book-derived records have a separate review
        # process. Never use its city spelling rules on a community submission.
        if (
            type(data.get("contributor_id")) is not int
            or data["contributor_id"] == 2
            or not isinstance(pinyin, str)
            or not pinyin.strip()
            or not isinstance(ipa, str)
        ):
            continue
        restored_byline = (
            frozen is not None
            and data["contributor_id"] == 1
            and proof.contributor_id == row.created_by_id == frozen
            and entry.created_by_id in owners
        )
        if (
            word.action != "created"
            or word.target_id != entry.pk
            or entries[entry.pk] != 1
            or key.get("system") != SOURCE_SYSTEM
            or key.get("table") != WORD_TABLE
            or meta.get("standard_pronunciation_variant_id") != row.pk
            or ids[row.pk] != 1
            or meta.get("evidence_record_id") != proof.pk
            or proof.citation != f"{SOURCE_SYSTEM}:{WORD_TABLE}:{source}"
            or proof.original_pronunciation != pinyin
            or (proof.contributor_id != entry.created_by_id and not restored_byline)
            or entry.status != "draft"
            or not isinstance(claim_ids, list)
            or link.pk not in claim_ids
            or not any((pk, proof.pk, entry.pk) in entry_links for pk in claim_ids)
            or (formal[word.source_id] and formal[word.source_id] != {entry.pk})
        ):
            counts["word_claim_mismatch"] += 1
            continue
        if restored_byline:
            counts["restored_byline"] += 1
        variants[row.pk][proof.pk] = (entry.pk, city.pk, pinyin.strip(), ipa.strip())
        standards[row.pk] = (
            word.imported_at,
            proof.contributor_id,
            data.get("annotation"),
        )
    return standards


def verified_variants(counts):
    clips = list(ledger(CLIP_TABLE, Recording))
    counts["recordings"] = len(clips)
    ids = Counter(row.target_id for row in clips)
    counts["missing_ledger"] = (
        Recording.objects.filter(
            metadata__legacy__system=SOURCE_SYSTEM, metadata__legacy__table=CLIP_TABLE
        )
        .exclude(pk__in=ids)
        .count()
    )
    links = {
        link.recording_id: link
        for link in RecordingEntryLink.objects.filter(
            recording_id__in=ids, role="primary", status="accepted", is_current=True
        ).select_related("recording", "entry")
    }
    words = {row.source_id: row for row in ledger(WORD_TABLE, Entry)}
    formal = defaultdict(set)
    for key, entry in SourceRecord.objects.filter(edition__source=LEGACY).values_list(
        "source_key", "entry_id"
    ):
        formal[key].add(entry)
    proofs = defaultdict(list)
    for row in (
        EvidenceLink.objects.filter(
            recording_id__in=ids,
            relation_type="submitted",
            evidence__source_type=EvidenceRecord.SourceType.LEGACY,
            evidence__source_metadata__table=CLIP_TABLE,
        )
        .select_related("evidence")
        .order_by("pk")
    ):
        if row.evidence.source_metadata.get("system") == SOURCE_SYSTEM:
            proofs[row.recording_id].append(row.evidence)
    joins = set(
        EvidenceLink.objects.filter(
            recording_entry_link__recording_id__in=ids, relation_type="submitted"
        ).values_list("recording_entry_link_id", "evidence_id")
    )
    standard_ids = {
        word.metadata.get("standard_pronunciation_variant_id")
        for word in words.values()
    }
    variants = defaultdict(dict)
    standards = standard_claims(words, formal, variants, counts)
    counts["word_standards"] = len(standards)
    counts["word_changes"] = 0
    for row in clips:
        link = links.get(row.target_id)
        matches = proofs[row.target_id]
        proof = matches[0] if len(matches) == 1 else None
        meta = row.metadata
        if (
            ids[row.target_id] != 1
            or not link
            or not proof
            or row.source_id != str(proof.source_metadata.get("id"))
            or proof.pk != meta.get("evidence_record_id")
            or link.pk != meta.get("recording_entry_link_id")
            or link.entry_id != meta.get("entry_id")
            or (link.pk, proof.pk) not in joins
        ):
            counts["missing_or_changed_claim"] += 1
            continue
        clip = link.recording
        labels = original_labels(clip, link, proof)
        key = str(proof.source_metadata.get("word_id"))
        word = words.get(key)
        if not labels or not word or word.target_id != link.entry_id:
            counts["word_or_source_mismatch"] += 1
            continue
        if formal[key] and formal[key] != {link.entry_id}:
            counts["conflicting_dictionary_entry"] += 1
            continue
        counts["linked_primary"] += 1
        counts["matched_dictionary_entry"] += bool(formal[key])
        counts["both_labels"] += all(labels)
        public = bool(
            clip.visibility
            and clip.status == "published"
            and link.entry.visibility
            and proof.source_metadata.get("visibility") is True
            and link.entry.status != "redirected"
        )
        counts["public_with_labels"] += public and all(labels)
        pk = meta.get("pronunciation_variant_id")
        if not pk:
            counts["no_variant"] += 1
        elif pk in standard_ids:
            counts["shared_with_word"] += 1
            if pk in standards:
                # A reused standard can change only if *every* attached clip
                # confirms this entry, dialect, pinyin and actual IPA below.
                variants[pk][proof.pk] = (link.entry_id, clip.usage_dialect_id, *labels)
        elif public and any(labels):
            variants[pk][proof.pk] = (link.entry_id, clip.usage_dialect_id, *labels)
    return variants, standards


def changes(counts, apply):
    expected, standards = verified_variants(counts)
    claims = defaultdict(set)
    for pk, proof, relation in EvidenceLink.objects.filter(
        pronunciation_variant_id__in=expected
    ).values_list("pronunciation_variant_id", "evidence_id", "relation_type"):
        claims[pk].add(proof if relation == "submitted" else None)
    touched = set(
        CurationAction.objects.filter(
            target_type="pronunciation", target_id__in=expected
        ).values_list("target_id", flat=True)
    )
    rows = PronunciationVariant.objects.filter(pk__in=expected).order_by("pk")
    if apply:
        rows = rows.select_for_update()
    pending = []
    for row in rows:
        sources = expected.pop(row.pk)
        labels = set(sources.values())
        if claims[row.pk] != set(sources) or len(labels) != 1:
            counts["shared_or_changed_variant"] += 1
            continue
        entry, dialect, pinyin, ipa = labels.pop()
        context = "connected" if ipa else "original"
        if (row.entry_id, row.dialect_id, row.ipa) != (entry, dialect, ipa):
            counts["changed_variant"] += 1
            continue
        if (row.base_romanization, row.surface_romanization, row.ipa_context) == (
            pinyin,
            "",
            context,
        ):
            counts[
                "word_already_correct" if row.pk in standards else "already_correct"
            ] += 1
            continue
        annotation = ""
        if row.pk in standards:
            imported, author, annotation = standards[row.pk]
            if (
                row.status != "draft"
                or row.created_by_id != author
                or row.updated_at > imported
            ):
                counts["edited_word_variant"] += 1
                continue
        if (
            row.pk in touched
            or row.status not in ("draft", "reviewed")
            or row.reading_type != "general"
            or row.usage_note != annotation
            or row.base_romanization
            or row.surface_romanization != pinyin
            or row.ipa_context != "original"
            or row.plan_version
            or row.plan_romanization
            or row.plan_note
            or row.plan_search
            or row.plan_alternates
        ):
            counts["edited_variant"] += 1
            continue
        row.base_romanization = pinyin
        row.surface_romanization = ""
        row.ipa_context = context
        row.plan_search, row.plan_alternates = spellings(citation_plan(pinyin))
        pending.append(row)
        counts["word_changes"] += row.pk in standards
    counts["missing_variant"] = len(expected)
    return pending


class Command(BaseCommand):
    help = "核对兴化语记录音与词条、原始证据的对应。默认预览，仅修正有原始证据的录音读音和未编辑的非书署名旧词标准读音。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expect-changes", type=int)
        parser.add_argument("--expect-sha256")

    @transaction.atomic
    def handle(self, *args, **options):
        counts = Counter()
        apply = options["apply"]
        expected = options["expect_changes"]
        if apply and expected is None:
            raise CommandError("请先预览，再用 --expect-changes 指定待修正数量")
        pending = changes(counts, apply)
        if expected is not None and len(pending) != expected:
            raise CommandError(f"待修正 {len(pending)} 条，与预演数量不符，未写入")
        digest = hashlib.sha256(
            json.dumps([row.pk for row in pending]).encode()
        ).hexdigest()
        if options["expect_sha256"] and options["expect_sha256"] != digest:
            raise CommandError("目标读音编号与预演不符，未写入")
        if apply and pending:
            PronunciationVariant.objects.bulk_update(
                pending,
                [
                    "base_romanization",
                    "surface_romanization",
                    "ipa_context",
                    "plan_search",
                    "plan_alternates",
                ],
                batch_size=100,
            )
        return json.dumps(
            {
                **counts,
                "changes": len(pending),
                "applied": apply,
                "target_sha256": digest,
            },
            sort_keys=True,
        )
