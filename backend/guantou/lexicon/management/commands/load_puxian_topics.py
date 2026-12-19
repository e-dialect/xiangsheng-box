"""Preview and apply an explicitly reviewed, source-addressed Puxian graph."""

import hashlib
import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q

from guantou.models import Concept, Dialect, EntrySenseConcept
from lexicon.anchors import address
from lexicon.models import (
    ConceptRelation,
    ExpressionSource,
    GraphBatch,
    GraphDecision,
    SourceRecord,
    SourceSenseAnchor,
    Topic,
)
from lexicon.queries import public_expression_links, public_records

SCHEMA = "hinghwa-puxian-editorial-graph-v1"
KEY = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
SOURCE_ANCHOR = re.compile(r"^hhs-[0-9a-f]{40}$")
SOURCE_KINDS = {
    ConceptRelation.Kind.RELATED,
    ConceptRelation.Kind.NARROWER,
    ConceptRelation.Kind.INGREDIENT,
    ConceptRelation.Kind.TOOL,
}


def record(value, fields, label):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError(f"{label}须包含：{'、'.join(fields)}")
    return value


def string(value, label, limit, pattern=None):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value.strip() != value
        or len(value) > limit
        or (pattern is not None and not pattern.fullmatch(value))
    ):
        raise ValueError(f"{label}不合法")
    return value


def items(value, label, minimum=1):
    if not isinstance(value, list) or len(value) < minimum:
        raise ValueError(f"{label}须为非空列表")
    return value


def evidence_key(value):
    record(value, ("source", "key", "anchor"), "书证")
    return (
        string(value["source"], "来源代码", 48, KEY),
        string(value["key"], "来源地址", 120),
        string(value["anchor"], "义项地址", 44, SOURCE_ANCHOR),
    )


def validate(manifest):
    record(
        manifest, ("schema", "batch", "edition", "concepts", "edges", "topics"), "清单"
    )
    if manifest["schema"] != SCHEMA:
        raise ValueError("清单版本无效")
    string(manifest["batch"], "批次", 100, KEY)
    string(manifest["edition"], "书证版次", 80)
    codes, references, edge_keys, topic_keys = set(), set(), set(), set()
    for row in items(manifest["concepts"], "概念"):
        record(row, ("code", "label", "evidence"), "概念")
        code = string(row["code"], "概念代码", 80, KEY)
        string(row["label"], "概念名称", 160)
        if code in codes:
            raise ValueError(f"概念代码重复：{code}")
        codes.add(code)
        references.add(evidence_key(row["evidence"]))
    for row in items(manifest["edges"], "关系"):
        if not isinstance(row, dict) or row.get("basis") not in ("source", "editorial"):
            raise ValueError("关系须标明辞书明示或编者导览")
        fields = ("source", "target", "kind", "basis", "note", "evidence")
        attested = row["basis"] == "source"
        record(row, (*fields, "attestation") if attested else fields, "关系")
        source = string(row["source"], "起点", 80, KEY)
        target = string(row["target"], "终点", 80, KEY)
        if source == target or not {source, target}.issubset(codes):
            raise ValueError(f"关系端点有误：{source} → {target}")
        kind = string(row["kind"], "关系类型", 20, KEY)
        if kind not in (SOURCE_KINDS if attested else {ConceptRelation.Kind.RELATED}):
            raise ValueError("编者导览仅可添加相关概念关系")
        key = (frozenset((source, target)), kind)
        if key in edge_keys:
            raise ValueError(f"正向或反向关系重复：{source} → {target}")
        edge_keys.add(key)
        string(row["note"], "关系说明", 500)
        proof = items(row["evidence"], "两端书证", minimum=2)
        if len(proof) != 2:
            raise ValueError("关系须按起点、终点提供各一项书证")
        references.update(evidence_key(item) for item in proof)
        if attested:
            claim = record(row["attestation"], ("endpoint", "text"), "原文依据")
            if claim["endpoint"] not in ("source", "target"):
                raise ValueError("原文依据须指向一个关系端点")
            string(claim["text"], "原文依据", 96)
    for row in items(manifest["topics"], "主题"):
        record(row, ("slug", "title", "description", "members"), "主题")
        slug = string(row["slug"], "主题代码", 64, KEY)
        string(row["title"], "主题名称", 100)
        string(row["description"], "主题说明", 500)
        if slug in topic_keys:
            raise ValueError(f"主题代码重复：{slug}")
        topic_keys.add(slug)
        members = [
            string(value, "主题成员", 80, KEY)
            for value in items(row["members"], "主题成员", minimum=2)
        ]
        if not codes.issuperset(members) or len(members) != len(set(members)):
            raise ValueError(f"主题存在未核对或重复的概念：{slug}")
    return codes, references


def resolve_proof(edition, scope, codes, references):
    records = public_records(scope).filter(
        edition__edition=edition,
        edition__scope_id__in=scope,
        kind=SourceRecord.Kind.ENTRY,
    )
    anchors = SourceSenseAnchor.objects.filter(
        code__in={ref[2] for ref in references}, record__in=records
    ).select_related("record__edition", "record__evidence")
    matches = {}
    for anchor in anchors.iterator(chunk_size=500):
        key = (anchor.record.edition.source, anchor.record.source_key, anchor.code)
        if (
            key in references
            and address(anchor.record, anchor.number, anchor.gloss) == anchor.code
        ):
            matches[key] = anchor
    expressions = (
        public_expression_links(scope)
        .filter(
            concept__code__in=codes, relation_type=EntrySenseConcept.RelationType.EXACT
        )
        .order_by()
    )
    links = set(
        ExpressionSource.objects.filter(
            record_id__in={anchor.record_id for anchor in matches.values()},
            link__in=expressions,
        ).values_list("link__concept__code", "record_id", "link__sense_id")
    )

    def find(code, reference):
        ref = evidence_key(reference)
        anchor = matches.get(ref)
        if anchor is None or (code, anchor.record_id, anchor.sense_id) not in links:
            raise ValueError(f"{code} 的精确书证不可公开、已变化或未绑定：{ref[2]}")
        return anchor

    return find


def relation_identity(source, target, kind):
    return frozenset((source, target)), kind


@transaction.atomic
def load_graph(manifest, *, apply=False):
    codes, references = validate(manifest)
    digest = hashlib.sha256(
        json.dumps(
            manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()
    batch = GraphBatch.objects.select_for_update().filter(key=manifest["batch"]).first()
    if batch and (
        batch.manifest_checksum != digest
        or batch.manifest.get("schema") != SCHEMA
        or batch.state != GraphBatch.State.ACTIVE
    ):
        raise ValueError("此批次已有异内容或已撤回，请使用新批次名称")
    region = Dialect.objects.get(
        code="莆仙", parent__code="闽", parent__parent__isnull=True
    )
    concepts = {
        item.code: item
        for item in Concept.objects.filter(
            code__in=codes, lexicon_profile__public=True, lexicon_profile__scope=region
        )
    }
    find_proof = resolve_proof(
        manifest["edition"], region.descendant_ids(), codes, references
    )
    for row in manifest["concepts"]:
        node = concepts.get(row["code"])
        if node is None or node.label != row["label"]:
            raise ValueError(f"概念不公开、超出莆仙范围或名称已改：{row['code']}")
        find_proof(node.code, row["evidence"])

    existing = {
        relation_identity(*values)
        for values in ConceptRelation.objects.filter(
            source__in=concepts.values(), target__in=concepts.values()
        )
        .filter(Q(region__isnull=True) | Q(region=region))
        .values_list("source__code", "target__code", "kind")
    }
    edge_plan = []
    for row in manifest["edges"]:
        proof = [
            find_proof(row[endpoint], reference)
            for endpoint, reference in zip(
                ("source", "target"), row["evidence"], strict=True
            )
        ]
        if row["basis"] == "source":
            claim = row["attestation"]
            anchor = proof[0 if claim["endpoint"] == "source" else 1]
            if claim["text"] not in anchor.gloss:
                raise ValueError(f"{anchor.code} 的原文依据不匹配")
        if relation_identity(row["source"], row["target"], row["kind"]) not in existing:
            edge_plan.append((row, proof))

    topic_plan = []
    for row in manifest["topics"]:
        topic = Topic.objects.filter(slug=row["slug"]).first()
        if topic and (
            not topic.public
            or topic.title != row["title"]
            or topic.description != row["description"]
        ):
            raise ValueError(f"已有主题未公开或标题、说明有改动：{row['slug']}")
        present = set(topic.concepts.values_list("code", flat=True)) if topic else set()
        missing = [code for code in row["members"] if code not in present]
        topic_plan.append((topic, row, missing))

    report = {
        "batch": manifest["batch"],
        "already_applied": bool(batch),
        "concepts_checked": len(concepts),
        "attested_edges": sum(row["basis"] == "source" for row, _ in edge_plan),
        "editorial_edges": sum(row["basis"] == "editorial" for row, _ in edge_plan),
        "edges_to_add": len(edge_plan),
        "existing_edges": len(manifest["edges"]) - len(edge_plan),
        "topics_to_create": sum(topic is None for topic, _, _ in topic_plan),
        "memberships_to_add": sum(len(missing) for _, _, missing in topic_plan),
        "applied": apply and not batch,
    }
    if not apply or batch:
        return report

    batch = GraphBatch.objects.create(
        key=manifest["batch"],
        manifest_checksum=digest,
        manifest={
            "schema": SCHEMA,
            "edition": manifest["edition"],
            "topic_additions": {
                row["slug"]: missing for _, row, missing in topic_plan if missing
            },
        },
    )
    for index, (row, proof) in enumerate(edge_plan, start=1):
        attested = row["basis"] == "source"
        origin = (
            ConceptRelation.Origin.DICTIONARY
            if attested
            else ConceptRelation.Origin.EDITOR
        )
        note = f"{'辞书明示' if attested else '编者导览'} · {row['note']}"
        relation = ConceptRelation.objects.create(
            source=concepts[row["source"]],
            target=concepts[row["target"]],
            kind=row["kind"],
            status=ConceptRelation.Status.PUBLISHED,
            origin=origin,
            region=region,
            batch=batch,
            note=note,
        )
        relation.evidence.set({anchor.record_id for anchor in proof})
        GraphDecision.objects.create(
            batch=batch,
            candidate_key=f"editorial-edge-{index:03}",
            proposed=row,
            result=GraphDecision.Result.ACCEPTED,
            relation=relation,
        )
    for topic, row, missing in topic_plan:
        if topic is None:
            topic = Topic.objects.create(
                slug=row["slug"],
                title=row["title"],
                description=row["description"],
                public=True,
            )
        if missing:
            topic.concepts.add(*(concepts[code] for code in missing))
    return report


class Command(BaseCommand):
    help = "预览莆仙话主题及概念关系；人工核对后用 --apply 发布。"

    def add_arguments(self, parser):
        parser.add_argument("manifest", type=Path)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            manifest = json.loads(options["manifest"].read_text(encoding="utf-8"))
            report = load_graph(manifest, apply=options["apply"])
        except (OSError, ValueError, IntegrityError, Dialect.DoesNotExist) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
