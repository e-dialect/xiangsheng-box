"""Index a frozen, independently checked two-book lookup set. No graph edges."""

import hashlib
import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import F

from guantou.models import Concept, Entry, EntrySense, EntrySenseConcept, EntryWriting
from lexicon.anchors import address, cue_for
from lexicon.models import ConceptProfile, ExpressionSource, SourceSenseAnchor
from lexicon.sources import DICTIONARY, JMCH
from siteconfig.stations import root_for

SOURCES = {DICTIONARY, JMCH}
META = "puxian_gloss_index"


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def node_code(label):
    return (
        "hinghwa-sense-"
        + hashlib.sha256(("pxm-concept-v1|" + label).encode()).hexdigest()[:16]
    )


def validate(data):
    if not isinstance(data, dict) or set(data) != {
        "edition",
        "input_sha256",
        "judges",
        "groups",
    }:
        raise ValueError("请提供版次、原始问题摘要、独立判读清单及对应组")
    judges, groups = data["judges"], data["groups"]
    if not (
        isinstance(data["edition"], str)
        and data["edition"]
        and digest(data["input_sha256"])
        and isinstance(judges, list)
        and len(judges) == 4
        and all(
            isinstance(j, dict)
            and set(j) == {"version", "sha256"}
            and isinstance(j["version"], str)
            and re.fullmatch("[A-Za-z0-9_.-]{2,80}", j["version"])
            and digest(j["sha256"])
            for j in judges
        )
        and len({j["version"].lower() for j in judges}) == 4
        and len({j["sha256"] for j in judges}) == 4
        and isinstance(groups, list)
        and groups
    ):
        raise ValueError("需要四份不同的模型版本与判读文件摘要")
    seen, labels, ids = set(), set(), set()
    for group in groups:
        if not isinstance(group, dict) or set(group) != {
            "n",
            "label",
            "anchors",
            "scores",
        }:
            raise ValueError("组字段错误")
        n, label, codes, scores = (
            group["n"],
            group["label"],
            group["anchors"],
            group["scores"],
        )
        if not (
            type(n) is int
            and n > 0
            and n not in ids
            and isinstance(label, str)
            and label
            and cue_for(label) == label
            and label not in labels
            and isinstance(codes, list)
            and 2 <= len(codes) <= 6
            and all(
                isinstance(a, str) and re.fullmatch("hhs-[0-9a-f]{40}", a)
                for a in codes
            )
            and len(set(codes)) == len(codes)
            and seen.isdisjoint(codes)
            and isinstance(scores, list)
            and len(scores) == 4
            and all(type(v) in (int, float) and 0.90 <= v <= 1 for v in scores)
        ):
            raise ValueError("同组须有四份高置信判读，义项和组名不得重复")
        seen.update(codes)
        labels.add(label)
        ids.add(n)


def index_group(group, metadata, root, scope, withdraw):
    label, codes = group["label"], group["anchors"]
    code = node_code(label)
    decision = {**metadata, **group}
    concept = Concept.objects.select_for_update().filter(code=code).first()
    note = "跨书同释义索引 · 四模型一致 · "
    if concept and (
        concept.label != label or concept.external_refs.get(META) != decision
    ):
        raise ValueError(f"{label} 已有不同的概念或依据")
    if withdraw:
        if not concept:
            return False, 0
        # Hide only this batch's nodes; never delete IDs, proofs or manual edits.
        if (
            EntrySenseConcept.objects.filter(concept=concept)
            .exclude(note__in=[note + c for c in codes])
            .exists()
        ):
            raise ValueError(f"{label} 已被另行编辑，需单独处理")
        return (
            bool(
                ConceptProfile.objects.filter(
                    concept=concept, scope=root, public=True
                ).update(public=False)
            ),
            0,
        )
    if Concept.objects.filter(label=label).exclude(code=code).exists():
        raise ValueError(f"{label} 已在词库中，需先核对编号")
    anchors = list(
        SourceSenseAnchor.objects.filter(
            record__edition__scope=root,
            record__edition__public=True,
            record__edition__edition=metadata["edition"],
            record__edition__source__in=SOURCES,
            record__entry__visibility=True,
            record__entry__usage_dialect_id__in=scope,
            record__entry__status=Entry.Status.REVIEWED,
            record__entry__entry_writings__is_current=True,
            record__entry__entry_writings__relation_type=EntryWriting.RelationType.PRIMARY,
            record__entry__entry_writings__writing__text=F("record__headword"),
            sense__status=EntrySense.Status.REVIEWED,
            sense__entry=F("record__entry"),
            sense__sense_number=F("number"),
            sense__gloss=F("gloss"),
            cue=label,
            code__in=codes,
        ).select_related("record__edition", "record__evidence")
    )
    if (
        len(anchors) != len(codes)
        or {r.code for r in anchors} != set(codes)
        or {r.record.edition.source for r in anchors} != SOURCES
        or len({r.record.headword for r in anchors}) < 2
        or len({r.sense_id for r in anchors}) != len(anchors)
        or any(
            cue_for(a.gloss) != label or address(a.record, a.number, a.gloss) != a.code
            for a in anchors
        )
    ):
        raise ValueError(f"{label} 缺乏两书相同的公开义项、不同写法或原始证据已变化")
    exact = EntrySenseConcept.objects.select_for_update().filter(
        sense_id__in=[a.sense_id for a in anchors], relation_type="exact"
    )
    if concept:
        if (
            not ConceptProfile.objects.filter(
                concept=concept, scope=root, public=True
            ).exists()
            or exact.count() != len(anchors)
            or any(
                not exact.filter(
                    sense_id=a.sense_id,
                    concept=concept,
                    note=note + a.code,
                    lexicon_sources__record=a.record,
                ).exists()
                for a in anchors
            )
        ):
            raise ValueError(f"{label} 已经撤回或编辑，请单独处理")
        return False, 0
    if exact.exists():
        raise ValueError(f"{label} 已关联其他精确概念")
    concept = Concept.objects.create(
        code=code, label=label, external_refs={META: decision}
    )
    ConceptProfile.objects.create(concept=concept, scope=root, public=True)
    for a in anchors:
        link = EntrySenseConcept.objects.create(
            sense_id=a.sense_id,
            concept=concept,
            relation_type="exact",
            note=note + a.code,
        )
        ExpressionSource.objects.create(link=link, record=a.record)
    return True, len(anchors)


class Command(BaseCommand):
    help = (
        "按四份判读一致的跨书同释义清单建检索索引。默认回滚；不写人工审定、不建同义边。"
    )

    def add_arguments(self, parser):
        parser.add_argument("manifest", type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--withdraw", action="store_true", help="下架本批索引，保留编号与记录"
        )

    def handle(self, *args, **options):
        try:
            data = json.loads(options["manifest"].read_text(encoding="utf-8"))
            validate(data)
            groups = data.pop("groups")
            with transaction.atomic():
                root = root_for("pxm")
                scope = root.descendant_ids()
                changes = [
                    index_group(g, data, root, scope, options["withdraw"])
                    for g in groups
                ]
                if not options["apply"]:
                    transaction.set_rollback(True)
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            json.dumps(
                dict(
                    groups=len(groups),
                    changed=sum(r[0] for r in changes),
                    new_links=sum(r[1] for r in changes),
                    applied=options["apply"],
                    withdraw=options["withdraw"],
                )
            )
        )
