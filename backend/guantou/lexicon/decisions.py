"""Consume review outputs without invoking external or local models."""

import hashlib
import json
import re
from collections import Counter

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from guantou.models import Concept, Dialect, EntrySenseConcept

from .models import (
    ConceptProfile,
    ConceptRelation,
    GraphBatch,
    GraphDecision,
    SourceRecord,
)
from .queries import public_expression_links, public_records

KEY = re.compile(r"^[a-zA-Z0-9_-]{1,100}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
MIN_GOLD_CASES = 30
MIN_PREDICTED_POSITIVES = 10
MIN_PRECISION = 0.95
DUAL_FLOORS = {"small": 0.80, "large": 0.90}
CONSENSUS_FLOOR = 0.90
MIN_CONSENSUS_MODELS = 3
MAX_CONSENSUS_MODELS = 8


def evaluation_metrics(evaluation, *, models):
    if not isinstance(evaluation, dict) or evaluation.get("models") != models:
        raise ValueError("评估报告必须标明与本批完全相同的两份模型标识")
    gold = evaluation.get("cases")
    if not isinstance(gold, list):
        raise ValueError("评估报告须列出逐例人工标签和预测")
    seen = set()
    matched = predicted_positives = critical_errors = 0
    critical = set()
    for item in gold:
        if not isinstance(item, dict):
            raise ValueError("评估样例无效")
        identifier = item.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            raise ValueError("评估报告有缺失或重复的样例 ID")
        expected, predicted = item.get("expected"), item.get("predicted")
        if type(expected) is not bool or type(predicted) is not bool:
            raise ValueError("评估报告的 expected 和 predicted 必须为布尔值")
        seen.add(identifier)
        matched += int(expected and predicted)
        predicted_positives += int(predicted)
        if item.get("critical") is True:
            critical.add(expected)
            critical_errors += int(expected != predicted)
    precision = matched / predicted_positives if predicted_positives else 0
    eligible = (
        len(seen) >= MIN_GOLD_CASES
        and predicted_positives >= MIN_PREDICTED_POSITIVES
        and precision >= MIN_PRECISION
        and critical == {True, False}
        and critical_errors == 0
    )
    return {
        "gold_cases": len(seen),
        "predicted_positives": predicted_positives,
        "precision": precision,
        "critical_errors": critical_errors,
        "eligible": eligible,
    }


def model_metadata(manifest):
    models = manifest.get("models")
    if not isinstance(models, dict):
        raise ValueError("须提供固定版本的模型")
    strategy = manifest.get("strategy", "dual_model")
    if strategy == "dual_model":
        if set(models) != set(DUAL_FLOORS):
            raise ValueError("须提供 small 和 large 两个模型的固定版本")
        floors = DUAL_FLOORS
        origin = ConceptRelation.Origin.DUAL_MODEL
    elif strategy == "cheap_consensus":
        if not MIN_CONSENSUS_MODELS <= len(models) <= MAX_CONSENSUS_MODELS:
            raise ValueError("多模型模式须提供 3 至 8 个固定版本")
        floors = dict.fromkeys(models, CONSENSUS_FLOOR)
        origin = ConceptRelation.Origin.MODEL_CONSENSUS
    else:
        raise ValueError("未知的模型决策模式")
    for key, identity in models.items():
        if (
            not isinstance(key, str)
            or not KEY.fullmatch(key)
            or not isinstance(identity, dict)
            or set(identity) != {"name", "sha256"}
            or not isinstance(identity["name"], str)
            or not 1 <= len(identity["name"]) <= 160
            or not isinstance(identity["sha256"], str)
            or not DIGEST.fullmatch(identity["sha256"])
        ):
            raise ValueError("每个模型须有标识、名称和 64 位 SHA-256")
    if len({item["sha256"] for item in models.values()}) != len(models):
        raise ValueError("所有参与判定的模型必须是独立版本")
    return models, floors, origin


def validate_candidate(candidate, floors):
    if not isinstance(candidate, dict):
        raise ValueError("候选须为 JSON 对象")
    for name in ("key", "source", "target"):
        value = candidate.get(name)
        if not isinstance(value, str) or not KEY.fullmatch(value):
            raise ValueError(f"候选缺少合法的 {name}")
    if candidate["source"] == candidate["target"]:
        raise ValueError("概念关系不能指向自身")
    if candidate.get("kind") not in ConceptRelation.Kind.values:
        raise ValueError("候选的关系类型无效")
    if (
        not isinstance(candidate.get("note"), str)
        or not 1 <= len(candidate["note"].strip()) <= 600
    ):
        raise ValueError("候选须提供可复核的关系说明")
    region_id = candidate.get("region_id")
    if region_id is not None and (type(region_id) is not int or region_id <= 0):
        raise ValueError("候选的地区 ID 无效")
    if region_id is not None and not Dialect.objects.filter(pk=region_id).exists():
        raise ValueError("候选的地区 ID 不存在")
    evidence = candidate.get("evidence")
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 20:
        raise ValueError("候选须提供 1 至 20 个来源记录地址")
    for address in evidence:
        if (
            not isinstance(address, dict)
            or set(address) != {"source", "edition", "key"}
            or any(
                not isinstance(value, str) or not value for value in address.values()
            )
        ):
            raise ValueError("来源记录地址须包含 source、edition、key")
    votes = candidate.get("votes")
    if not isinstance(votes, dict) or set(votes) != set(floors):
        raise ValueError("候选的判定须覆盖所有登记模型")
    for vote in votes.values():
        if (
            not isinstance(vote, dict)
            or type(vote.get("accept")) is not bool
            or type(vote.get("confidence")) not in (int, float)
            or not 0 <= vote["confidence"] <= 1
        ):
            raise ValueError("模型判定须包含 accept 和 0–1 的 confidence")


def resolve_candidate(candidate):
    nodes = Concept.objects.in_bulk(
        (candidate["source"], candidate["target"]), field_name="code"
    )
    if len(nodes) != 2:
        return None, None, []
    source, target = (nodes[candidate[key]] for key in ("source", "target"))
    profiles = ConceptProfile.objects.filter(
        concept__in=(source, target), public=True
    ).select_related("scope")
    region_id = candidate.get("region_id")
    if len(profiles) != 2:
        return source, target, []
    scope = None
    if region_id is not None:
        if any(region_id not in profile.scope.descendant_ids() for profile in profiles):
            return source, target, []
        scope = Dialect.objects.get(pk=region_id).descendant_ids()
    query = public_records(scope)
    evidence = []
    for address in candidate["evidence"]:
        item = query.filter(
            edition__source=address["source"],
            edition__edition=address["edition"],
            source_key=address["key"],
            kind=SourceRecord.Kind.ENTRY,
        ).first()
        if item is None:
            return source, target, []
        evidence.append(item)
    supported = (
        public_expression_links(scope)
        .filter(
            concept__in=(source, target),
            sense__entry_id__in={record.entry_id for record in evidence},
            relation_type=EntrySenseConcept.RelationType.EXACT,
        )
        .filter(
            Q(lexicon_sources__isnull=True)
            | Q(lexicon_sources__record_id__in={record.pk for record in evidence})
        )
        .values_list("concept_id", flat=True)
    )
    if set(supported) != {source.pk, target.pk}:
        return source, target, []
    return source, target, evidence


@transaction.atomic
def ingest_manifest(manifest, *, publish=False):
    if (
        not isinstance(manifest, dict)
        or not isinstance(manifest.get("batch"), str)
        or not KEY.fullmatch(manifest["batch"])
    ):
        raise ValueError("缺少合法的决策批次名称")
    models, floors, origin = model_metadata(manifest)
    metrics = evaluation_metrics(manifest.get("evaluation"), models=models)
    proposals = manifest.get("candidates")
    if not isinstance(proposals, list) or not proposals:
        raise ValueError("批次缺少候选")
    if publish and not metrics["eligible"]:
        raise ValueError("评估未达到自动发布门槛")
    raw = json.dumps(
        manifest,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    digest = hashlib.sha256(raw.encode()).hexdigest()
    batch, created = GraphBatch.objects.get_or_create(
        key=manifest["batch"],
        defaults={
            "manifest_checksum": digest,
            "manifest": {
                "models": models,
                "strategy": manifest.get("strategy", "dual_model"),
                "evaluation": manifest["evaluation"],
                "metrics": metrics,
                "publish": publish,
            },
        },
    )
    if batch.manifest_checksum != digest or batch.manifest.get("publish") != publish:
        raise ValueError("已存在同名异内容批次或发布模式，另建批次")
    if not created:
        return batch, Counter(batch.decisions.values_list("result", flat=True))
    results = Counter()
    seen = set()
    for candidate in proposals:
        validate_candidate(candidate, floors)
        if candidate["key"] in seen:
            raise ValueError("候选地址重复")
        seen.add(candidate["key"])
        source, target, evidence = resolve_candidate(candidate)
        votes = candidate["votes"]
        qualifies = bool(evidence) and all(
            votes[model]["accept"] and votes[model]["confidence"] >= floor
            for model, floor in floors.items()
        )
        result = GraphDecision.Result.REJECTED
        relation = None
        if qualifies:
            relation, edge_created = ConceptRelation.objects.get_or_create(
                source=source,
                target=target,
                kind=candidate["kind"],
                region_id=candidate.get("region_id"),
                defaults={
                    "status": (
                        ConceptRelation.Status.PUBLISHED
                        if publish
                        else ConceptRelation.Status.PENDING
                    ),
                    "origin": origin,
                    "batch": batch,
                    "note": candidate["note"].strip(),
                },
            )
            if edge_created:
                relation.evidence.set(evidence)
                result = (
                    GraphDecision.Result.ACCEPTED
                    if publish
                    else GraphDecision.Result.PENDING
                )
            else:
                result = GraphDecision.Result.CONFLICT
        GraphDecision.objects.create(
            batch=batch,
            candidate_key=candidate["key"],
            proposed=candidate,
            result=result,
            relation=relation,
        )
        results[result] += 1
    return batch, results


@transaction.atomic
def withdraw_batch(batch_id, actor=None):
    batch = GraphBatch.objects.select_for_update().get(pk=batch_id)
    if batch.state == GraphBatch.State.WITHDRAWN:
        return 0
    candidates = ConceptRelation.objects.filter(batch=batch, locked=False).exclude(
        status=ConceptRelation.Status.WITHDRAWN
    )
    withdrawn = candidates.update(status=ConceptRelation.Status.WITHDRAWN)
    batch.state = GraphBatch.State.WITHDRAWN
    batch.withdrawn_at = timezone.now()
    batch.withdrawn_by = actor
    batch.save(update_fields=["state", "withdrawn_at", "withdrawn_by"])
    return withdrawn
