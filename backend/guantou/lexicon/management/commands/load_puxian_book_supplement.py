"""Replay a small, source-addressed batch of reviewed Puxian book evidence."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from guantou.models import (
    Concept,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
)
from lexicon.anchors import address
from lexicon.attested_labels import historical_signature, independent_label
from lexicon.management.commands.link_hinghwa_transcriptions import (
    NOTE as TRANSCRIPTION_NOTE,
    digest,
    signature,
)
from lexicon.management.commands.load_puxian_exact_sources import (
    ANCHOR,
    EXACT,
    SLUG,
    apply_link,
    managed_note,
    plan_link,
    preflight,
    revoke_link,
)
from lexicon.models import ConceptAlias, ConceptProfile, ExpressionSource, SenseRelation
from lexicon.parsing import parse_definition
from lexicon.queries import public_expression_links
from lexicon.reading_plans import BOOK_NOTE, JMCH_NOTE
from lexicon.redirect_sources import (
    ALTERNATE_NOTE,
    ALTERNATE_POINTER,
    BOOKS,
    SUBSTANTIVE_EXCLUSIONS,
    RedirectEvidence,
    consistent_direction,
)
from lexicon.sources import DICTIONARY, JMCH, LEGACY

SCHEMA = "hinghwa-book-supplement-v1"
OWNERSHIP = "hinghwa_book_supplement"
UPPER_LOWER = re.compile(r"同(?P<locator>见[上下]方)【(?P<word>[^\W\d_]+)】[。.]?")
SHA256 = re.compile(r"[a-f0-9]{64}")
RULES = {"book-agreement", "same-gloss", "redirect", "upper-lower"}
FIELDS = {"source", "key", "anchor", "number", "writing", "sha256", "role"}


def raw_digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def plain_gloss(text):
    return text.strip().rstrip("。.")


def substantive(gloss):
    return bool(gloss) and not gloss.startswith(
        (*SUBSTANTIVE_EXCLUSIONS, "同【", "同“", "同见")
    )


def validate(manifest):
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"schema", "batch", "edition", "groups"}
        or manifest["schema"] != SCHEMA
    ):
        raise ValueError("书证补充清单版本或字段无效")
    batch, edition, groups = (manifest[k] for k in ("batch", "edition", "groups"))
    if (
        not isinstance(batch, str)
        or not SLUG.fullmatch(batch)
        or not isinstance(edition, str)
        or not edition.strip()
        or len(edition) > 80
        or not isinstance(groups, list)
        or not 1 <= len(groups) <= 100
    ):
        raise ValueError("书证补充批次、版次或数量无效")
    links = {}
    labels = set()
    for group in groups:
        if (
            not isinstance(group, dict)
            or set(group) != {"concept", "rule", "sources"}
            or not isinstance(group["rule"], str)
            or group["rule"] not in RULES
        ):
            raise ValueError("书证补充组或书证规则无效")
        node, rows = group["concept"], group["sources"]
        if (
            not isinstance(node, dict)
            or set(node) != {"code", "label", "new"}
            or not isinstance(node["code"], str)
            or not SLUG.fullmatch(node["code"])
            or not isinstance(node["label"], str)
            or not node["label"].strip()
            or len(node["label"]) > 80
            or type(node["new"]) is not bool
            or not isinstance(rows, list)
            or len(rows) != 2
        ):
            raise ValueError("概念代码、名称或双端书证无效")
        for row in rows:
            if (
                not isinstance(row, dict)
                or set(row) != FIELDS
                or any(
                    not isinstance(row[key], str) or not row[key].strip()
                    for key in FIELDS - {"number"}
                )
                or type(row["number"]) is not int
                or row["number"] != 1
                or row["source"] not in BOOKS
                or not ANCHOR.fullmatch(row["anchor"])
                or not SHA256.fullmatch(row["sha256"])
                or row["role"] not in ("link", "pin", "prior")
            ):
                raise ValueError("版内书证地址、义项号、摘要或角色无效")
            code = row["anchor"]
            if row["role"] == "prior" and links.get(code) != node["code"]:
                raise ValueError("前置书证必须先在本批声明到同一概念")
            if row["role"] == "link":
                if code in links:
                    raise ValueError("同一书证不可重复补入")
                links[code] = node["code"]
        roles = [row["role"] for row in rows]
        if rows[0]["anchor"] == rows[1]["anchor"] or "link" not in roles:
            raise ValueError("须有两条不同的书证，且至少一条需要补入")
        if node["new"]:
            if roles != ["link", "link"] or node["label"] in labels:
                raise ValueError("新概念须有两条新书证及独立标题")
            labels.add(node["label"])
        elif roles.count("link") != 1:
            raise ValueError("既有概念须有一条已核书证")
        if group["rule"] != "book-agreement" and roles[0] != "link":
            raise ValueError("同书方向须由新增义项指向复验义项")
    return groups


def exact_manifest(manifest, concept):
    return {
        "batch": manifest["batch"],
        "edition": manifest["edition"],
        "concept": concept,
    }


def exact_row(row):
    return {
        **{key: row[key] for key in ("source", "key", "anchor", "writing")},
        "mode": "reviewed",
    }


def checked_anchor(evidence, row, *, book_agreement=False):
    edition = evidence.editions.get(row["source"])
    if edition is None:
        raise ValueError("所需辞书版次未公开")
    anchor = (
        edition.records.filter(
            kind="entry", source_key=row["key"], sense_anchors__code=row["anchor"]
        )
        .select_related("evidence")
        .first()
    )
    if anchor is None:
        raise ValueError(f"{row['anchor']} · 原生键或义项地址不符")
    original = anchor.evidence.original_gloss
    if raw_digest(original) != row["sha256"]:
        raise ValueError(f"{row['anchor']} · 原文摘要不符")
    link_row = exact_row(row) | {"original_gloss": original}
    checked = preflight(
        link_row, edition, evidence.scope_ids, allow_source_annotations=True
    )
    parsed = parse_definition(original)
    invalid_issue = any(
        not (
            book_agreement
            and row["role"] == "pin"
            and code == "unparsed-marker"
            and excerpt in parsed.notes
        )
        for code, excerpt, _ in parsed.issues
    )
    if (
        checked.number != row["number"]
        or checked.record.evidence.original_writing != row["writing"]
        or evidence.headwords[edition.pk, row["writing"]] != 1
        or invalid_issue
    ):
        raise ValueError(f"{row['anchor']} · 原书词形或义项不能唯一定位")
    return link_row, checked


def normalized_readings(evidence, anchor):
    required_note = (
        BOOK_NOTE if anchor.record.edition.source == DICTIONARY else JMCH_NOTE
    )
    rows = PronunciationVariant.objects.filter(
        entry_id=anchor.record.entry_id,
        dialect_id__in=evidence.scope_ids,
        created_by__isnull=True,
        status=PronunciationVariant.Status.REVIEWED,
        usage_note=required_note,
    ).exclude(ipa="")
    result = defaultdict(set)
    for dialect, context, reading_type, ipa in rows.values_list(
        "dialect_id", "ipa_context", "reading_type", "ipa"
    ):
        result[dialect, context, reading_type].add(re.sub(r"\s+", "", ipa))
    return result


def source_outgoing(source):
    return SenseRelation.objects.exclude(status=SenseRelation.Status.WITHDRAWN).filter(
        source_id=source.sense_id
    )


def check_evidence(evidence, rule, left_row, left, right_row, right):
    if rule == "book-agreement":
        if (
            {left_row["source"], right_row["source"]} != set(BOOKS)
            or left_row["writing"] != right_row["writing"]
            or not substantive(left.gloss)
            or plain_gloss(left.gloss) != plain_gloss(right.gloss)
        ):
            raise ValueError("两部辞书的主写法或实义不一致")
        first, second = normalized_readings(evidence, left), normalized_readings(
            evidence, right
        )
        common = first.keys() & second.keys()
        if not common or any(not first[key] & second[key] for key in common):
            raise ValueError("同地区、同语境的原书记音无确证或有冲突")
        return
    if (
        left_row["source"] != right_row["source"]
        or left_row["writing"] == right_row["writing"]
    ):
        raise ValueError("须为同版辞书中的不同词形")
    if rule == "redirect":
        evidence.checked_anchors({"source": left_row, "target": right_row})
        return
    notes = parse_definition(right_row["original_gloss"]).notes.strip()
    if not substantive(right.gloss):
        raise ValueError("目标义项缺少独立实义")
    if rule == "upper-lower":
        hit = UPPER_LOWER.fullmatch(left_row["original_gloss"])
        if (
            left_row["source"] != JMCH
            or not hit
            or hit["word"] != right_row["writing"]
            or not consistent_direction(
                hit["locator"], left_row["key"], right_row["key"]
            )
            or not ALTERNATE_NOTE.fullmatch(notes)
            or not any(
                pointer["writing"][1:-1] == left_row["writing"]
                and consistent_direction(
                    pointer["locator"], right_row["key"], left_row["key"]
                )
                for pointer in ALTERNATE_POINTER.finditer(notes)
            )
            or source_outgoing(left)
            .exclude(kind=SenseRelation.Kind.SAME_MEANING, target_id=right.sense_id)
            .exists()
        ):
            raise ValueError("简明所指与反向附注不匹配，或原词已有冲突转指")
        return
    refs = parse_definition(left_row["original_gloss"]).references
    outgoing = list(source_outgoing(left))
    if (
        plain_gloss(left.gloss) != plain_gloss(right.gloss)
        or len(refs) != 1
        or len(outgoing) != 1
        or refs[0].target_writing != right_row["writing"]
        or refs[0].kind != SenseRelation.Kind.SAME_MEANING
        or refs[0].region
        or refs[0].target_number is not None
    ):
        raise ValueError("保留独立释义的原书上下文未确证唯一同义")
    edge = outgoing[0]
    if (
        edge.kind != SenseRelation.Kind.SAME_MEANING
        or edge.status != SenseRelation.Status.PUBLISHED
        or edge.origin != SenseRelation.Origin.DICTIONARY
        or edge.target_id != right.sense_id
        or edge.region_id is not None
        or edge.batch_id is not None
        or edge.excerpt != refs[0].text
        or set(edge.evidence.values_list("pk", flat=True))
        != {left.record_id, right.record_id}
    ):
        raise ValueError("同义关系缺少两端公开书证")


def scoped_concept(manifest, group, evidence):
    node = group["concept"]
    concept = Concept.objects.select_for_update().filter(code=node["code"]).first()
    marker = [manifest["batch"], manifest["edition"]]
    if concept is not None:
        profile = getattr(concept, "lexicon_profile", None)
        if (
            concept.label != node["label"]
            or not profile
            or not profile.public
            or profile.scope_id != evidence.scope.pk
            or (node["new"] and concept.external_refs.get(OWNERSHIP) != marker)
        ):
            raise ValueError(f"{node['code']} · 既有概念、归属或所有权不符")
    elif not node["new"]:
        raise ValueError(f"{node['code']} · 既有概念未找到")
    if node["new"]:
        label = node["label"]
        if (
            not independent_label(label)
            or Concept.objects.filter(
                label=label, lexicon_profile__scope=evidence.scope
            )
            .exclude(code=node["code"])
            .exists()
            or ConceptAlias.objects.filter(
                label=label, concept__lexicon_profile__scope=evidence.scope
            )
            .exclude(concept__code=node["code"])
            .exists()
        ):
            raise ValueError(
                f"{node['code']} · 新概念简名须复核，可能与已有标签或别名冲突"
            )
    return concept, marker


def check_group(manifest, group, evidence, prior):
    concept, marker = scoped_concept(manifest, group, evidence)
    checked = [
        checked_anchor(evidence, row, book_agreement=group["rule"] == "book-agreement")
        for row in group["sources"]
    ]
    (left_row, left), (right_row, right) = checked
    check_evidence(evidence, group["rule"], left_row, left, right_row, right)
    if group["concept"]["new"] and group["concept"]["label"] != plain_gloss(
        right.gloss
    ):
        raise ValueError("新概念标题须为所指书证的简明、完整释义")
    results = []
    for row, (link_row, anchor) in zip(group["sources"], checked, strict=True):
        links = EntrySenseConcept.objects.select_for_update().filter(
            sense_id=anchor.sense_id
        )
        if concept is None:
            if links.exists() or anchor.reviewed_proof_id:
                raise ValueError(f"{anchor.code} · 原义项已有需保留的概念或复核")
            results.append((link_row, anchor, True))
            continue
        if row["role"] == "prior" and anchor.code in prior and not links.exists():
            continue
        if links.exclude(concept=concept, relation_type=EXACT).exists():
            raise ValueError(f"{anchor.code} · 原义项已有其他概念或关系")
        if row["role"] == "link":
            results.append((link_row, anchor, plan_link(link_row, anchor, concept)))
            continue
        pin = links.filter(
            concept=concept,
            relation_type=EXACT,
            lexicon_sources__record_id=anchor.record_id,
        ).first()
        if (
            pin is None
            or not public_expression_links(evidence.scope_ids)
            .filter(pk=pin.pk)
            .exists()
        ):
            raise ValueError(f"{anchor.code} · 目标缺少已确认的公开书证")
    return concept, marker, results


def targeted_transcriptions(manifest, owned_books):
    candidates = defaultdict(list)
    for concept, anchor in owned_books:
        record = anchor.record
        if record.edition.source != JMCH:
            continue
        values = historical_signature(record, record.raw, book=True)
        if values:
            candidates[concept.code].append((anchor.code, signature(values)))
    if not candidates:
        return []
    proofs = (
        ExpressionSource.objects.select_for_update()
        .filter(
            link__concept__code__in=candidates,
            link__relation_type=EXACT,
            link__note__startswith=TRANSCRIPTION_NOTE,
            link__created_by__isnull=True,
            record__edition__source=LEGACY,
            record__edition__edition=manifest["edition"],
        )
        .select_related(
            "link__concept", "record__edition", "record__entry", "record__evidence"
        )
    )
    matches = []
    for proof in proofs:
        archive = proof.record
        anchor = (
            archive.sense_anchors.filter(sense_id=proof.link.sense_id)
            .select_related("sense")
            .first()
        )
        if anchor is None:
            continue
        for book_code, key in candidates[proof.link.concept.code]:
            note = TRANSCRIPTION_NOTE + digest(
                [
                    manifest["edition"],
                    anchor.code,
                    book_code,
                    proof.link.concept.code,
                    key,
                ]
            )
            if proof.link.note != note:
                continue
            current = historical_signature(archive, archive.raw, book=False)
            if (
                anchor.reviewed_proof_id
                or archive.owns_entry
                or archive.entry.status != Entry.Status.DRAFT
                or anchor.sense.status != EntrySense.Status.DRAFT
                or anchor.sense.gloss != archive.evidence.original_gloss
                or address(archive, anchor.number, anchor.gloss) != anchor.code
                or not current
                or signature(current) != key
                or proof.link.lexicon_sources.exclude(pk=proof.pk).exists()
                or not EntryWriting.objects.filter(
                    entry_id=archive.entry_id,
                    is_current=True,
                    relation_type=EntryWriting.RelationType.PRIMARY,
                    writing__text=archive.headword,
                    status__in=[
                        EntryWriting.Status.DRAFT,
                        EntryWriting.Status.REVIEWED,
                    ],
                ).exists()
            ):
                raise ValueError(
                    f"{anchor.code} · 关联转录已修改、已有人工复核或另有书证，须先处理"
                )
            matches.append(proof.link)
            break
    return matches


def revoke_groups(manifest, groups, evidence, apply):
    checks = []
    owned_books = []
    for group in groups:
        node = group["concept"]
        concept = Concept.objects.filter(code=node["code"]).first()
        child_manifest = exact_manifest(manifest, node)
        for row in group["sources"]:
            if row["role"] != "link" or concept is None:
                continue
            link_row = exact_row(row)
            link = (
                EntrySenseConcept.objects.select_for_update()
                .filter(
                    concept=concept,
                    relation_type=EXACT,
                    note=managed_note(child_manifest, link_row),
                )
                .first()
            )
            if link is None:
                continue
            _, anchor = checked_anchor(evidence, row)
            if (
                link.created_by_id is not None
                or link.sense_id != anchor.sense_id
                or link.lexicon_sources.count() != 1
                or not link.lexicon_sources.filter(
                    record_id=anchor.record_id, pk=anchor.reviewed_proof_id
                ).exists()
            ):
                raise ValueError(f"{anchor.code} · 书证已经人工接手或变更，保留")
            owned_books.append((concept, anchor))
            checks.append((child_manifest, link_row, concept))
    transcriptions = targeted_transcriptions(manifest, owned_books)
    if apply and transcriptions:
        EntrySenseConcept.objects.filter(
            pk__in=[link.pk for link in transcriptions]
        ).delete()
    counts = Counter(
        revoke_link(child_manifest, row, concept, apply)
        for child_manifest, row, concept in reversed(checks)
    )
    return dict(counts), len(transcriptions)


@transaction.atomic
def load(manifest, *, apply=False, revoke=False):
    groups = validate(manifest)
    evidence = RedirectEvidence(manifest["edition"])
    summary = {"batch": manifest["batch"], "apply": apply, "revoke": revoke}
    if revoke:
        counts, transcriptions = revoke_groups(manifest, groups, evidence, apply)
        return summary | {"counts": counts, "dependent_transcriptions": transcriptions}
    prior = set()
    counts = Counter()
    for group in groups:
        node = group["concept"]
        concept, marker, results = check_group(manifest, group, evidence, prior)
        if concept is None:
            counts["concepts_created" if apply else "concepts_would_create"] += 1
            if apply:
                concept = Concept.objects.create(
                    code=node["code"],
                    label=node["label"],
                    external_refs={OWNERSHIP: marker},
                )
                ConceptProfile.objects.create(
                    concept=concept, scope=evidence.scope, public=True
                )
        for row, anchor, new in results:
            if not new:
                counts["unchanged"] += 1
            elif apply:
                apply_link(
                    exact_manifest(manifest, node),
                    row,
                    anchor,
                    concept,
                    evidence.scope,
                    anchor.record.edition,
                )
                counts["added"] += 1
            else:
                counts["would_add"] += 1
            prior.add(anchor.code)
    return summary | {"counts": dict(counts)}


class Command(BaseCommand):
    help = "按原生键和原文摘要核对莆仙辞书精确书证，默认预览。"

    def add_arguments(self, parser):
        parser.add_argument("manifest", type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--revoke", action="store_true")

    def handle(self, *args, **options):
        try:
            manifest = json.loads(options["manifest"].read_text(encoding="utf-8"))
            result = load(manifest, apply=options["apply"], revoke=options["revoke"])
        except (IntegrityError, LookupError, OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
