"""Load one reversible batch of official categories and semantic neighbors."""

from collections import defaultdict
from hashlib import sha256
import json
import re
from sys import float_info

from django.db import transaction
from django.utils import timezone

from .models import (
    DictionaryEdition,
    SemanticNeighbor,
    SemanticRelease,
    SemanticTopicMembership,
    SemanticTopicPublication,
    Topic,
)
from .queries import public_concepts, public_topics

KEY = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
FIELDS = ("batch", "edition", "method", "catalog", "topics", "neighbors")
TOPIC_FIELDS = ("slug", "title", "parent", "sort_order", "description", "members")
NEIGHBOR_FIELDS = ("source", "target", "topic", "rank", "score")


def checksum(value):
    text = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return sha256(text.encode()).hexdigest()


def check_fields(item, fields, name, *, optional=()):
    required = set(fields)
    if (
        not isinstance(item, dict)
        or not required <= item.keys()
        or item.keys() - required - set(optional)
    ):
        raise ValueError(f"{name}的字段与发布格式不符")


def check_text(value, length, name, *, key=False, empty=False):
    if not isinstance(value, str) or len(value) > length or value.strip() != value:
        raise ValueError(f"{name}格式无效")
    if value:
        if key and not KEY.fullmatch(value):
            raise ValueError(f"{name}格式无效")
    elif not empty:
        raise ValueError(f"{name}不能为空")


def validate(manifest):
    check_fields(manifest, FIELDS, "清单")
    check_text(manifest["batch"], 100, "批次", key=True)
    check_text(manifest["edition"], 80, "版次")
    check_text(manifest["method"], 3000, "方法说明")
    catalog = manifest["catalog"]
    if not isinstance(catalog, dict) or not catalog:
        raise ValueError("概念目录不能为空")
    for code, label in catalog.items():
        check_text(code, 80, "概念代码", key=True)
        check_text(label, 160, "概念标题")

    topics = manifest["topics"]
    if not isinstance(topics, list):
        raise ValueError("栏目清单须为列表")
    rows = {}
    for row in topics:
        check_fields(row, TOPIC_FIELDS, "栏目")
        slug = row["slug"]
        check_text(slug, 64, "栏目代码", key=True)
        check_text(row["title"], 100, "栏目标题")
        check_text(row["parent"], 64, "父栏目代码", key=True, empty=True)
        check_text(row["description"], 3000, "栏目说明", empty=True)
        if slug in rows or not slug.startswith(("official-", "hinghwa-")):
            raise ValueError(f"栏目代码重复或不属于清单范围：{slug}")
        if (
            type(row["sort_order"]) is not int
            or not -(2**31) <= row["sort_order"] < 2**31
        ):
            raise ValueError(f"栏目排序无效：{slug}")
        members = row["members"]
        if not isinstance(members, list) or any(
            not isinstance(code, str) or code not in catalog for code in members
        ):
            raise ValueError(f"栏目包含不在目录中的概念：{slug}")
        if len(members) != len(set(members)):
            raise ValueError(f"栏目成员重复：{slug}")
        if slug.startswith("hinghwa-") and (
            row["description"] or members or not row["parent"]
        ):
            raise ValueError(f"旧栏目只允许声明新的父栏目：{slug}")
        rows[slug] = row

    for slug, row in rows.items():
        parent = row["parent"]
        if parent and not (
            parent.startswith("official-")
            and parent in rows
            and not rows[parent]["parent"]
        ):
            raise ValueError(f"栏目父链须指向清单中的一级官方栏目：{slug}")

    neighbors = manifest["neighbors"]
    if not isinstance(neighbors, list):
        raise ValueError("近邻须为列表")
    # A subsequent recommendation batch may refer to already public topics.
    # It must not recreate or reparent a topic merely to carry new neighbors.
    if not topics and not neighbors:
        raise ValueError("栏目与近邻不能同时为空")
    seen = set()
    for row in neighbors:
        check_fields(row, NEIGHBOR_FIELDS, "近邻", optional=("reason",))
        reason = row.get("reason", SemanticNeighbor.Reason.RELATED)
        if not isinstance(reason, str) or reason not in SemanticNeighbor.Reason.values:
            raise ValueError("近邻推荐理由无效")
        source, target = row["source"], row["target"]
        if (
            not isinstance(source, str)
            or not isinstance(target, str)
            or source not in catalog
            or target not in catalog
            or source == target
            or (source, target) in seen
        ):
            raise ValueError("近邻端点未知、重复或指向自身")
        seen.add((source, target))
        check_text(row["topic"], 64, "近邻栏目", key=True, empty=True)
        if type(row["rank"]) is not int or not 1 <= row["rank"] <= 2**31 - 1:
            raise ValueError("近邻名次须为正整数")
        if (
            type(row["score"]) not in (int, float)
            or not -float_info.max <= row["score"] <= float_info.max
        ):
            raise ValueError("近邻分值须为有限数值")
    return rows


def catalog_entries(manifest, scope):
    entries = {
        code: (pk, label)
        for pk, code, label in public_concepts(scope)
        .order_by()
        .values_list("pk", "code", "label")
    }
    current = {code: label for code, (_, label) in entries.items()}
    if current != manifest["catalog"]:
        supplied = manifest["catalog"]
        raise ValueError(
            "公开概念目录已变化："
            f"新增 {len(current.keys() - supplied.keys())}，"
            f"减少 {len(supplied.keys() - current.keys())}，"
            f"改名 {sum(current[code] != supplied[code] for code in current.keys() & supplied.keys())}"
        )
    return {code: pk for code, (pk, _) in entries.items()}


def prepare_topics(rows, scope, neighbors):
    existing = {
        topic.slug: topic for topic in Topic.objects.all().select_related("parent")
    }
    old = {}
    for slug, row in rows.items():
        topic = existing.get(slug)
        if slug.startswith("official-"):
            if topic:
                raise ValueError(f"不能覆盖现有官方栏目：{slug}")
        elif topic and topic.title == row["title"]:
            old[slug] = topic
        else:
            raise ValueError(f"旧栏目缺失或题名与清单不一致：{slug}")

    if SemanticTopicPublication.objects.filter(
        topic__in=old.values(),
        release__withdrawn_at__isnull=True,
    ).exists():
        raise ValueError("旧栏目已由其他有效批次挂接")

    parents = {
        slug: topic.parent.slug if topic.parent else ""
        for slug, topic in existing.items()
    }
    parents.update({slug: row["parent"] for slug, row in rows.items()})
    for slug, parent in parents.items():
        if parent and parents.get(parent) and (slug in rows or parent in rows):
            raise ValueError(f"调整会产生第三级栏目：{slug}")

    references = {
        row["topic"] for row in neighbors if row["topic"] and row["topic"] not in rows
    }
    public = set(
        public_topics(scope).filter(slug__in=references).values_list("slug", flat=True)
    )
    if public != references:
        raise ValueError("近邻关联了未公开或站外的栏目")
    return existing, old


def new_topic(row, parent=None):
    return Topic(
        slug=row["slug"],
        title=row["title"],
        description=row["description"],
        sort_order=row["sort_order"],
        parent=parent,
        public=True,
    )


def create_topics(release, rows, existing, old):
    created = Topic.objects.bulk_create(
        [
            new_topic(row)
            for slug, row in rows.items()
            if slug not in old and not row["parent"]
        ]
    )
    topics = {**existing, **{topic.slug: topic for topic in created}}
    children = Topic.objects.bulk_create(
        [
            new_topic(row, topics[row["parent"]])
            for slug, row in rows.items()
            if slug not in old and row["parent"]
        ]
    )
    created.extend(children)
    topics.update({topic.slug: topic for topic in children})

    publications = [
        SemanticTopicPublication(
            release=release,
            topic=topic,
            published_parent_id=topic.parent_id,
            created=True,
            created_metadata={
                "title": topic.title,
                "description": topic.description,
                "sort_order": topic.sort_order,
            },
        )
        for topic in created
    ]
    for slug, topic in old.items():
        parent = topics[rows[slug]["parent"]]
        publications.append(
            SemanticTopicPublication(
                release=release,
                topic=topic,
                previous_parent_id=topic.parent_id,
                published_parent=parent,
            )
        )
        topic.parent = parent
    Topic.objects.bulk_update(old.values(), ["parent"])
    SemanticTopicPublication.objects.bulk_create(publications)
    return topics, publications


def populate_memberships(rows, publications, concept_ids):
    members = {
        row.topic_id: {concept_ids[code] for code in rows[row.topic.slug]["members"]}
        for row in publications
        if row.created
    }
    child_ids = [
        publication.topic_id for publication in publications if not publication.created
    ]
    visible_ids = set(concept_ids.values())
    old_members = defaultdict(set)
    membership_table = Topic.concepts.through
    for topic_id, concept_id in membership_table.objects.filter(
        topic_id__in=child_ids
    ).values_list("topic_id", "concept_id"):
        if concept_id in visible_ids:
            old_members[topic_id].add(concept_id)

    for row in publications:
        if row.published_parent_id in members:
            members[row.published_parent_id].update(
                members[row.topic_id] if row.created else old_members[row.topic_id]
            )

    rows = membership_table.objects.bulk_create(
        [
            membership_table(topic_id=topic_id, concept_id=concept_id)
            for topic_id, ids in members.items()
            for concept_id in sorted(ids)
        ],
        batch_size=1000,
    )
    by_topic = {row.topic_id: row for row in publications}
    SemanticTopicMembership.objects.bulk_create(
        [
            SemanticTopicMembership(
                publication=by_topic[membership.topic_id],
                concept_id=membership.concept_id,
                membership_id=membership.pk,
            )
            for membership in rows
        ],
        batch_size=1000,
    )
    return len(rows)


@transaction.atomic
def load_release(manifest, scope, *, withdraw=False, apply=False):
    rows = validate(manifest)
    digest = checksum(manifest)
    release = (
        SemanticRelease.objects.select_for_update()
        .filter(batch=manifest["batch"])
        .first()
    )
    if release and release.manifest_checksum != digest:
        raise ValueError("该批次已经存在，发布清单与已保存的摘要不一致")
    if withdraw:
        if release is None:
            raise ValueError("找不到要撤回的已加载批次")
        result = withdraw_release(release)
    elif release:
        result = {
            "batch": release.batch,
            "status": "withdrawn" if release.withdrawn_at else "existing",
            "summary": release.summary,
        }
    else:
        result = apply_release(manifest, digest, rows, scope)
    if not apply:
        transaction.set_rollback(True)
    return {**result, "applied": apply}


def apply_release(manifest, digest, rows, scope):
    roots = scope.descendant_ids()
    if not DictionaryEdition.objects.filter(
        edition=manifest["edition"], scope=scope, public=True
    ).exists():
        raise ValueError("指定莆仙辞书版次未公开")
    concept_ids = catalog_entries(manifest, roots)
    existing, old = prepare_topics(rows, roots, manifest["neighbors"])
    if SemanticNeighbor.objects.filter(batch=manifest["batch"]).exists():
        raise ValueError("同名语义近邻已存在，不能接管来源不明的批次")

    release = SemanticRelease.objects.create(
        batch=manifest["batch"],
        edition=manifest["edition"],
        method=manifest["method"],
        manifest_checksum=digest,
        catalog_checksum=checksum(manifest["catalog"]),
    )
    topics, publications = create_topics(release, rows, existing, old)
    membership_count = populate_memberships(rows, publications, concept_ids)
    SemanticNeighbor.objects.bulk_create(
        [
            SemanticNeighbor(
                source_id=concept_ids[item["source"]],
                target_id=concept_ids[item["target"]],
                topic=topics.get(item["topic"]),
                reason=item.get("reason", SemanticNeighbor.Reason.RELATED),
                rank=item["rank"],
                score=item["score"],
                batch=release.batch,
                public=True,
            )
            for item in manifest["neighbors"]
        ],
        batch_size=1000,
    )
    release.summary = {
        "concepts": len(concept_ids),
        "topics_created": len(rows) - len(old),
        "topics_reparented": len(old),
        "memberships_added": membership_count,
        "neighbors_added": len(manifest["neighbors"]),
    }
    release.save(update_fields=["summary"])
    return {"batch": release.batch, "status": "loaded", "summary": release.summary}


def restore_parents(publications, topics):
    previous = {
        item.topic_id: item.previous_parent_id
        for item in publications
        if not item.created
        and topics[item.topic_id].parent_id == item.published_parent_id
    }
    original = {topic_id: topic.parent_id for topic_id, topic in topics.items()}
    while previous:
        parent_map = {**original, **previous}
        conflicts = {
            changed
            for child, parent in parent_map.items()
            if parent is not None and parent_map.get(parent) is not None
            for changed in (child, parent)
            if changed in previous
        }
        if not conflicts:
            break
        for topic_id in conflicts:
            previous.pop(topic_id)
    for topic_id, parent_id in previous.items():
        topics[topic_id].parent_id = parent_id
    Topic.objects.bulk_update([topics[pk] for pk in previous], ["parent"])
    return len(previous)


def hide_generated_topics(publications, topics):
    generated = [row for row in publications if row.created]
    members = set(
        Topic.concepts.through.objects.filter(
            topic_id__in=[row.topic_id for row in generated]
        ).values_list("topic_id", flat=True)
    )
    children = defaultdict(list)
    for topic in topics.values():
        if topic.parent_id and topic.public:
            children[topic.parent_id].append(topic.pk)

    disabled = set()
    for row in sorted(generated, key=lambda item: item.published_parent_id is None):
        topic = topics[row.topic_id]
        if (
            topic.public
            and topic.parent_id == row.published_parent_id
            and all(
                getattr(topic, field) == value
                for field, value in row.created_metadata.items()
            )
            and topic.pk not in members
            and all(child in disabled for child in children[topic.pk])
        ):
            disabled.add(topic.pk)
    return Topic.objects.filter(pk__in=disabled).update(public=False)


def withdraw_release(release):
    if release.withdrawn_at is not None:
        return {
            "batch": release.batch,
            "status": "withdrawn",
            "summary": release.summary,
        }

    neighbors = SemanticNeighbor.objects.filter(
        batch=release.batch, public=True
    ).update(public=False)
    memberships, _ = Topic.concepts.through.objects.filter(
        pk__in=SemanticTopicMembership.objects.filter(
            publication__release=release
        ).values("membership_id")
    ).delete()
    publications = list(release.topic_publications.all())
    topics = Topic.objects.select_for_update().in_bulk()
    restored = restore_parents(publications, topics)
    hidden = hide_generated_topics(publications, topics)
    release.summary = {
        **release.summary,
        "withdrawal": {
            "neighbors_disabled": neighbors,
            "memberships_removed": memberships,
            "topics_restored": restored,
            "topics_hidden": hidden,
        },
    }
    release.withdrawn_at = timezone.now()
    release.save(update_fields=["summary", "withdrawn_at"])
    return {"batch": release.batch, "status": "withdrawn", "summary": release.summary}
