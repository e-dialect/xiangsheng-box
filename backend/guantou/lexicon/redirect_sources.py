"""Publish one-hop book redirects into existing local concepts."""

import hashlib
import json
import re
from collections import Counter

from django.db import transaction

from config.public_materials import read_material

from guantou.models import Concept, EntrySenseConcept
from siteconfig.stations import root_for

from .importing import normalized
from .management.commands.load_puxian_exact_sources import (
    ANCHOR,
    EXACT,
    SCHEMA as EXACT_SCHEMA,
    SLUG,
    preflight,
    validate as validate_exact,
)
from .models import (
    DictionaryEdition,
    ExpressionSource,
    SenseRelation,
    SourceRecord,
    SourceSenseAnchor,
)
from .parsing import parse_definition
from .queries import public_expression_links
from .sources import DICTIONARY, JMCH

SCHEMA = "hinghwa-exact-source-redirects-v1"
QUOTED_WRITING = r"(?:“[^\W\d_]+”|【[^\W\d_]+】)"
LOCATOR = r"(?:在第[1-9][0-9]{0,3}页|见[上下]方)?"
PURE_REDIRECT = re.compile(
    rf"(?P<reference>(?:义同|同){QUOTED_WRITING}){LOCATOR}[。.]?"
)
ALTERNATE_NOTE = re.compile(
    rf"(?:也叫|又叫|另叫|亦叫|也说|又说|亦说){QUOTED_WRITING}{LOCATOR}"
    rf"(?:[，、,]{QUOTED_WRITING}{LOCATOR})*[。.]?"
)
ALTERNATE_POINTER = re.compile(rf"(?P<writing>{QUOTED_WRITING})(?P<locator>{LOCATOR})")
_MATERIAL = read_material("redirect-exclusions.json", {})
SUBSTANTIVE_EXCLUSIONS = _MATERIAL.get("SUBSTANTIVE_EXCLUSIONS", [])
BOOKS = (DICTIONARY, JMCH)


class UnverifiedRedirect(ValueError):
    """A particular redirect no longer establishes the claimed equivalence."""

    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason or message


def pure_reference(gloss):
    matched = PURE_REDIRECT.fullmatch(gloss)
    if matched is None:
        return None
    parsed = parse_definition(gloss)
    if len(parsed.references) != 1 or parsed.issues or parsed.notes:
        return None
    reference = parsed.references[0]
    if (
        reference.kind != SenseRelation.Kind.SAME_MEANING
        or reference.source_number != 1
        or reference.target_number is not None
        or reference.target_reading
        or reference.region
        or reference.text != matched["reference"]
    ):
        return None
    return reference


def consistent_direction(locator, start_key, end_key):
    if locator not in {"见上方", "见下方"}:
        return True
    if (
        not start_key.isascii()
        or not end_key.isascii()
        or not start_key.isdecimal()
        or not end_key.isdecimal()
    ):
        return False
    source, target = int(start_key), int(end_key)
    return source > target if locator == "见上方" else source < target


def validate(manifest):
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"schema", "batch", "edition", "entries"}
        or manifest["schema"] != SCHEMA
    ):
        raise ValueError("转指书证清单的版本或字段无效")
    if not isinstance(manifest["batch"], str) or not SLUG.fullmatch(manifest["batch"]):
        raise ValueError("转指书证批次标识无效")
    if (
        not isinstance(manifest["edition"], str)
        or not manifest["edition"].strip()
        or len(manifest["edition"]) > 80
    ):
        raise ValueError("转指书证版次无效")
    rows = manifest["entries"]
    if not isinstance(rows, list) or len(rows) > 2000:
        raise ValueError("转指书证清单须为不超过 2000 条的数组")
    sources = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"source", "target", "concept"}:
            raise ValueError("每条转指须提供原词义项、所指义项和既有概念")
        validate_exact(
            {
                "schema": EXACT_SCHEMA,
                "batch": manifest["batch"],
                "edition": manifest["edition"],
                "concept": row["concept"],
                "entries": [row["source"], row["target"]],
            }
        )
        source, target = row["source"], row["target"]
        if (
            source["mode"] != "reviewed"
            or target["mode"] != "reviewed"
            or source["source"] not in BOOKS
            or source["source"] != target["source"]
            or source["anchor"] in sources
        ):
            raise ValueError("转指须为同一公开辞书内不重复的独立义项")
        sources.add(source["anchor"])
    return rows


def ownership_note(manifest, row):
    identity = [
        manifest["batch"],
        manifest["edition"],
        row["concept"]["code"],
        row["source"]["anchor"],
        row["target"]["anchor"],
    ]
    digest = hashlib.sha256(
        json.dumps(identity, separators=(",", ":")).encode()
    ).hexdigest()
    return f"辞书明确转指 · {manifest['batch']} · {digest}"


def anchor_data(anchor):
    record = anchor.record
    return {
        "source": record.edition.source,
        "key": record.source_key,
        "anchor": anchor.code,
        "writing": record.headword,
        "original_gloss": record.evidence.original_gloss,
        "mode": "reviewed",
    }


class RedirectEvidence:
    def __init__(self, edition):
        self.scope = root_for("pxm")
        self.scope_ids = self.scope.descendant_ids()
        self.editions = {
            edition.source: edition
            for edition in DictionaryEdition.objects.filter(
                edition=edition, scope=self.scope, public=True, source__in=BOOKS
            )
        }
        self.headwords = Counter(
            (edition_id, normalized(word))
            for edition_id, word in SourceRecord.objects.filter(
                edition__in=self.editions.values(), kind=SourceRecord.Kind.ENTRY
            )
            .values_list("edition_id", "headword")
            .iterator(chunk_size=1000)
        )

    def checked_anchors(self, row):
        left, right = row["source"], row["target"]
        source_book = self.editions.get(left["source"])
        if source_book is None:
            raise UnverifiedRedirect("辞书版次未公开")
        reference = pure_reference(left["original_gloss"])
        if reference is None or normalized(reference.target_writing) != normalized(
            right["writing"]
        ):
            raise UnverifiedRedirect("原释义不是一条指向目标词形的纯转指")
        locator = left["original_gloss"].removeprefix(reference.text).rstrip("。.")
        if not consistent_direction(locator, left["key"], right["key"]):
            raise UnverifiedRedirect("书证的上下方指向与原记录顺序不一致")
        if normalized(left["writing"]) == normalized(right["writing"]):
            raise UnverifiedRedirect("同形可能涉及异读或异义，须独立核对")
        if any(
            self.headwords[source_book.pk, normalized(side["writing"])] != 1
            for side in (left, right)
        ):
            raise UnverifiedRedirect("转指任一端词形在同版辞书中不能唯一定位")
        target_gloss = right["original_gloss"]
        parsed = parse_definition(target_gloss)
        if (
            len(parsed.senses) != 1
            or parsed.issues
            or (parsed.notes and not ALTERNATE_NOTE.fullmatch(parsed.notes.strip()))
            or any(
                reference.kind != SenseRelation.Kind.ALTERNATIVE
                for reference in parsed.references
            )
            or parsed.senses[0].gloss.startswith(
                (*SUBSTANTIVE_EXCLUSIONS, "同【", "同“")
            )
        ):
            raise UnverifiedRedirect("所指义项不是可直接复验的独立释义")
        if parsed.notes:
            matching = [
                pointer["locator"]
                for pointer in ALTERNATE_POINTER.finditer(parsed.notes)
                if normalized(pointer["writing"][1:-1]) == normalized(left["writing"])
            ]
            if len(matching) != 1 or not consistent_direction(
                matching[0], right["key"], left["key"]
            ):
                raise UnverifiedRedirect("目标附记未明确回指此写法，或回指方向有冲突")
        try:
            source = preflight(left, source_book, self.scope_ids)
            target = preflight(
                right, source_book, self.scope_ids, allow_source_annotations=True
            )
        except ValueError as error:
            raise UnverifiedRedirect(str(error), "source_state_changed") from error

        outgoing = list(
            SenseRelation.objects.select_for_update()
            .filter(source_id=source.sense_id)
            .exclude(status=SenseRelation.Status.WITHDRAWN)
        )
        if len(outgoing) != 1:
            raise UnverifiedRedirect("原词没有唯一且无冲突的转指记录")
        (edge,) = outgoing
        if (
            edge.target_id != target.sense_id
            or edge.kind != SenseRelation.Kind.SAME_MEANING
            or edge.status != SenseRelation.Status.PUBLISHED
            or edge.origin != SenseRelation.Origin.DICTIONARY
            or edge.excerpt != reference.text
            or edge.region_id is not None
            or edge.batch_id is not None
            or set(edge.evidence.values_list("pk", flat=True))
            != {source.record_id, target.record_id}
        ):
            raise UnverifiedRedirect("公开辞书转指缺少精确的两端原书依据")
        if source.record.issues.filter(
            code__in=["ambiguous-target-sense", "missing-target"], resolved=False
        ).exists():
            raise UnverifiedRedirect("原书转指仍有未解决的定位疑点")
        return source, target

    def target_concept(self, target):
        links = EntrySenseConcept.objects.select_for_update().filter(
            sense_id=target.sense_id
        )
        exact = list(links.filter(relation_type=EXACT))
        if len(exact) != 1:
            raise UnverifiedRedirect("所指义项没有唯一的已有精确概念")
        (link,) = exact
        concept = Concept.objects.select_for_update().get(pk=link.concept_id)
        profile = getattr(concept, "lexicon_profile", None)
        if (
            profile is None
            or not profile.public
            or profile.scope_id != self.scope.pk
            or links.exclude(concept_id=link.concept_id).exists()
            or not ExpressionSource.objects.filter(
                link=link, record_id=target.record_id
            ).exists()
            or not public_expression_links(self.scope_ids).filter(pk=link.pk).exists()
        ):
            raise UnverifiedRedirect("所指概念缺少原书的公开精确依据")
        return concept

    def existing_link(self, manifest, row, source, concept):
        if {"code": concept.code, "label": concept.label} != row["concept"]:
            raise UnverifiedRedirect("所指已有概念或概念名称已变化")
        incoming = SenseRelation.objects.filter(
            target_id=source.sense_id,
            kind=SenseRelation.Kind.SAME_MEANING,
        ).exclude(status=SenseRelation.Status.WITHDRAWN)
        conflicts = EntrySenseConcept.objects.filter(
            sense_id__in=incoming.order_by().values("source_id"),
            relation_type=EXACT,
        ).exclude(concept_id=concept.pk)
        if conflicts.exists():
            raise UnverifiedRedirect("与已有其他概念的反向书证冲突")
        links = list(
            EntrySenseConcept.objects.select_for_update().filter(
                sense_id=source.sense_id
            )
        )
        if not links and not source.reviewed_proof_id:
            return None
        if len(links) == 1:
            (link,) = links
            if (
                link.concept_id == concept.pk
                and link.relation_type == EXACT
                and link.note == ownership_note(manifest, row)
                and ExpressionSource.objects.filter(
                    link=link, record_id=source.record_id
                ).exists()
            ):
                return link
        raise UnverifiedRedirect("原词已有概念或人工复核，未覆盖")


def revoke(manifest, row, apply):
    proof = (
        ExpressionSource.objects.select_for_update()
        .filter(
            link__concept__code=row["concept"]["code"],
            link__relation_type=EXACT,
            link__note=ownership_note(manifest, row),
            link__created_by__isnull=True,
            record__edition__source=row["source"]["source"],
            record__edition__edition=manifest["edition"],
            record__source_key=row["source"]["key"],
        )
        .select_related("link")
        .first()
    )
    if proof is None:
        return "not_managed"
    if (
        SourceSenseAnchor.objects.filter(reviewed_proof=proof).exists()
        or ExpressionSource.objects.filter(link_id=proof.link_id)
        .exclude(pk=proof.pk)
        .exists()
    ):
        return "retained_reviewed"
    if not apply:
        return "would_revoke"
    proof.link.delete()
    return "revoked"


@transaction.atomic
def load(manifest, *, apply=False, withdraw=False):
    rows = validate(manifest)
    evidence = None if withdraw else RedirectEvidence(manifest["edition"])
    results = Counter()
    for row in rows:
        if withdraw:
            results[revoke(manifest, row, apply)] += 1
            continue
        try:
            source, target = evidence.checked_anchors(row)
            concept = evidence.target_concept(target)
            existing = evidence.existing_link(manifest, row, source, concept)
        except UnverifiedRedirect as error:
            raise ValueError(f"{row['source']['anchor']} · {error}") from error
        if existing:
            results["unchanged"] += 1
        elif apply:
            link = EntrySenseConcept.objects.create(
                sense_id=source.sense_id,
                concept=concept,
                relation_type=EXACT,
                note=ownership_note(manifest, row),
            )
            ExpressionSource.objects.create(link=link, record_id=source.record_id)
            if (
                not public_expression_links(evidence.scope_ids)
                .filter(pk=link.pk)
                .exists()
            ):
                raise ValueError(f"{source.code} 未通过公开规则")
            results["added"] += 1
        else:
            results["would_add"] += 1
    return {
        "batch": manifest["batch"],
        "apply": apply,
        "revoke": withdraw,
        "counts": dict(results),
    }


@transaction.atomic
def generate(edges, *, edition, batch):
    manifest = {"schema": SCHEMA, "batch": batch, "edition": edition, "entries": []}
    validate(manifest)
    if not isinstance(edges, list) or len(edges) > 100_000:
        raise ValueError("关系导出须为不超过十万条的数组")
    evidence = RedirectEvidence(edition)
    stats = Counter()
    candidates = []
    for edge in edges:
        if (
            not isinstance(edge, dict)
            or not {
                "kind",
                "source_code",
                "target_code",
                "x",
                "y",
                "a",
                "b",
                "ca",
                "cb",
                "excerpt",
            }
            <= edge.keys()
        ):
            raise ValueError("关系导出缺少稳定义项地址、原词、释义或概念名称")
        if (
            edge["kind"] != SenseRelation.Kind.SAME_MEANING
            or edge["ca"] is not None
            or not edge["cb"]
        ):
            continue
        if not all(
            isinstance(edge[key], str) and edge[key].strip()
            for key in (
                "source_code",
                "target_code",
                "x",
                "y",
                "a",
                "b",
                "cb",
                "excerpt",
            )
        ) or not all(
            ANCHOR.fullmatch(edge[key]) for key in ("source_code", "target_code")
        ):
            raise ValueError("关系导出存在无效的转指证据")
        candidates.append(edge)
    stats["candidates"] = len(candidates)
    occurrence = Counter(edge["source_code"] for edge in candidates)
    for edge in sorted(candidates, key=lambda item: item["source_code"]):
        if occurrence[edge["source_code"]] != 1:
            stats["duplicate_source"] += 1
            continue
        reference = pure_reference(edge["a"])
        if reference is None:
            stats["not_pure_redirect"] += 1
            continue
        anchors = list(
            SourceSenseAnchor.objects.filter(
                code__in=(edge["source_code"], edge["target_code"]),
                record__edition__in=evidence.editions.values(),
            ).select_related("record__edition", "record__evidence")
        )
        if len(anchors) != 2 or {anchor.code for anchor in anchors} != {
            edge["source_code"],
            edge["target_code"],
        }:
            stats["not_two_public_book_anchors"] += 1
            continue
        lookup = {anchor.code: anchor for anchor in anchors}
        source_anchor, target_anchor = (
            lookup[edge["source_code"]],
            lookup[edge["target_code"]],
        )
        source, target = anchor_data(source_anchor), anchor_data(target_anchor)
        if (
            source["source"] != target["source"]
            or source["writing"] != edge["x"]
            or target["writing"] != edge["y"]
            or source_anchor.gloss != edge["a"]
            or target_anchor.gloss != edge["b"]
            or source["original_gloss"] != edge["a"]
            or reference.text != edge["excerpt"]
        ):
            stats["snapshot_mismatch"] += 1
            continue
        row = {"source": source, "target": target}
        try:
            source_anchor, target_anchor = evidence.checked_anchors(row)
            concept = evidence.target_concept(target_anchor)
            row["concept"] = {"code": concept.code, "label": concept.label}
            if concept.label != edge["cb"]:
                raise UnverifiedRedirect("导出所指概念标签已变化")
            evidence.existing_link(manifest, row, source_anchor, concept)
        except UnverifiedRedirect as error:
            stats[error.reason] += 1
            continue
        manifest["entries"].append(row)
        stats["accepted"] += 1
    validate(manifest)
    return manifest, dict(stats)
