"""Sync public descriptions and optionally a parallel, evidence-free zone tree."""

import hashlib
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.public_materials import material_path
from guantou.dialect_profiles_v2 import (
    MACRO_ZONES,
    PROFILE_FIELDS,
    TAXONOMY_FIELDS,
    public_dialect_refs,
)
from guantou.hinghwa_accents import ROOT
from guantou.models import Dialect, DialectCircle

TAXONOMY_MATERIAL = "puxian-taxonomy-v2.json"
PROFILE_MATERIAL = "puxian-profiles-v2.json"
ZONE_KEY = "puxian_v2_zone"
PUBLIC_DIRECTORY = Path(__file__).resolve().parents[2] / "puxian_public_directory.json"
BRANCHES = {ROOT, *(f"{ROOT}.{s}" for s in ("莆田", "仙游", "山里", "莆田.界外"))}


def require(ok, message):
    if not ok:
        raise CommandError(message)


def zone_catalog(atlas, *, directory_only=False):
    """Build real paths from the authoritative hierarchy, never from anchor names."""
    zones = {}
    by_code = {}
    for level, key, count, suffix, parent in (
        ("macro", "macros", 5, "大片", None),
        ("sub", "subzones", 15, "小片", "macro"),
        ("micro", "microzones", 50, "微片", "sub"),
    ):
        rows = atlas[key]
        require(len(rows) == count, f"{suffix}数量不符")
        if level == "macro":
            require(
                {row["code"]: (row["name_2char"], row["name_4char"]) for row in rows}
                == MACRO_ZONES,
                "五大片名称或编号不符",
            )
        for position, row in enumerate(rows, 1):
            code, short = row["code"], row["name_2char"]
            require(code and code not in by_code, f"{suffix}分片码重复")
            require(len(short) == 2 and short.isalpha(), f"{suffix}短码无效")
            prefix, tax = ROOT, {}
            if parent:
                prefix = by_code[row[parent]]
                tax = zones[prefix]["taxonomy_v2"].copy()
                require(tax["level"] == parent, "分片上下级不符")
            path = f"{prefix}.{short}"
            require(path not in zones, f"{path} 重复")
            by_code[code] = path
            tax.update(
                {
                    "level": level,
                    f"{level}_code": code,
                    f"{level}_2char": short,
                    f"{level}_4char": row["name_4char"],
                }
            )
            zones[path] = dict(
                name=short + suffix,
                sort_order=100 + position,
                taxonomy_v2=tax,
            )
            if directory_only:
                continue
            if level == "micro":
                description = row["name_4char"]
                profile = {"distribution": row["scope"], "features": [row["feature"]]}
            else:
                profile = {"features": [row["iff_rule"], row["self_test"]]}
                tax["iff_rule"] = row["iff_rule"]
                if level == "macro":
                    description = row["summary"]
                else:
                    description = row["mother_lineage"]
                    tax.update(generation=row["generation"], mother_lineage=description)
            zones[path].update(description=description, profile=profile)
    return zones, by_code


def catalog(taxonomy, seed, include_zones):
    atlas = json.loads(taxonomy.read_text(encoding="utf-8"))
    zones, codes = zone_catalog(atlas)
    anchors = atlas["qualified_code_anchors"]
    rows = json.loads(seed.read_text(encoding="utf-8"))
    keyed = {row["key"]: row for row in rows}
    require(len(keyed) == len(rows), "种子含重复标识")
    plans = {}
    mapped = []
    for row in rows:
        cur, parts, seen = row, [], set()
        while cur:
            require(cur["key"] not in seen, "种子存在循环引用")
            seen.add(cur["key"])
            require(cur["code"] and "." not in cur["code"], "种子短码无效")
            parts.append(cur["code"])
            cur = keyed[cur["parent"]] if cur.get("parent") else None
        path = ".".join(reversed(parts))
        if path != ROOT and not path.startswith(f"{ROOT}."):
            continue
        require(path in anchors and path not in plans, f"{path} 未登记或重复")
        refs = public_dialect_refs(row["external_refs"])
        require(set(refs.get("profile", {})) == set(PROFILE_FIELDS), f"{path} 缺少介绍")
        tax = refs["taxonomy_v2"]
        expected = {"anchor_site": anchors[path]}
        if path in BRANCHES:
            expected["mnemonic_20"] = atlas["mnemonic_20"]
        else:
            micro = tax["micro_code"]
            mapped.append(micro)
            expected.update(zones[codes[micro]]["taxonomy_v2"])
            del expected["level"]
        require(tax == expected, f"{path} 分片资料不一致")
        plans[path] = dict(description=row["description"], **refs)
    require(set(plans) == set(anchors) and len(plans) == 73, "莆仙节点不全")
    require(len(mapped) == 68 and len(set(mapped)) == 34, "旧点对应微片数量不符")
    for suffix, target in (("莆田.城里", "荔城"), ("仙游.城关", "鲤城")):
        require(
            plans[f"{ROOT}.{suffix}"]["taxonomy_v2"]["micro_2char"] == target,
            "城区微片不符",
        )
    require(not set(plans).intersection(zones), "新旧限定码冲突")
    if include_zones:
        plans.update(zones)
    for path, row in plans.items():
        require(
            isinstance(row["description"], str) and row["description"].strip(),
            f"{path} 缺少描述",
        )
        refs = {key: row[key] for key in ("profile", "taxonomy_v2")}
        require(public_dialect_refs(refs) == refs, f"{path} 资料格式错误")
    return atlas["version"], plans


def public_directory(path):
    atlas = json.loads(path.read_text(encoding="utf-8"))
    plans, codes = zone_catalog(atlas, directory_only=True)
    points = atlas["points"]
    require(
        len(points) == 68 and len(set(points.values())) == 34, "旧点对应微片数量不符"
    )
    for point, code in points.items():
        require(
            point.startswith(ROOT + ".")
            and point not in plans
            and point not in BRANCHES,
            "旧点限定码无效",
        )
        tag = plans[codes[code]]["taxonomy_v2"].copy()
        require(tag.pop("level") == "micro", "旧点必须对应微片")
        plans[point] = {"taxonomy_v2": tag}
    return atlas["version"], plans


def existing_nodes(plans, apply):
    query = Dialect.objects.order_by("pk")
    if apply:
        query = query.select_for_update()
    # Read aliases even outside the station: a new path must not shadow a former one.
    for aliases in query.exclude(aliases=[]).values_list("aliases", flat=True):
        require(isinstance(aliases, list), "历史限定码格式错误")
        for alias in aliases:
            require(
                isinstance(alias, str) and alias not in plans,
                "目标路径与历史限定码冲突",
            )
    root = query.filter(parent__parent=None, parent__code="闽", code="莆仙").first()
    require(root is not None, f"未找到 {ROOT}")
    paths = {root.pk: ROOT}
    nodes = {ROOT: root}
    level = [root.pk]
    while level:
        following = []
        for node in query.filter(parent_id__in=level):
            path = f"{paths[node.parent_id]}.{node.code}"
            require(path not in nodes and node.pk not in paths, "莆仙方言树路径重复")
            paths[node.pk] = path
            nodes[path] = node
            following.append(node.pk)
        level = following
    return nodes


def merge_profiles(path, old, plan):
    require(isinstance(old, dict), f"{path} 外部引用格式错误")
    refs = old.copy()
    for key, fields in (("profile", PROFILE_FIELDS), ("taxonomy_v2", TAXONOMY_FIELDS)):
        previous = old.get(key, {})
        require(isinstance(previous, dict), f"{path} {key} 格式错误")
        refs[key] = {k: v for k, v in previous.items() if k not in fields}
        refs[key].update(plan[key])
    return refs


def merge_directory_tags(path, old, tag):
    require(isinstance(old, dict), f"{path} 外部引用格式错误")
    saved = old.get("taxonomy_v2", {})
    require(isinstance(saved, dict), f"{path} taxonomy_v2 格式错误")
    require(
        all(key not in saved or saved[key] == value for key, value in tag.items()),
        f"{path} 已登记不同的分片资料，请先核对",
    )
    return {**old, "taxonomy_v2": {**saved, **tag}}


@transaction.atomic
def synchronize(version, plans, include_zones, apply, confirm, *, directory_only=False):
    nodes = existing_nodes(plans, apply)
    owned = {
        path: row["taxonomy_v2"][row["taxonomy_v2"]["level"] + "_code"]
        for path, row in plans.items()
        if "name" in row
    }
    if include_zones:
        require(
            not Dialect.objects.filter(external_refs__has_key=ZONE_KEY)
            .exclude(pk__in=[node.pk for node in nodes.values()])
            .exists(),
            "莆仙分片标识已在站外使用，请核对目录",
        )
        for path, node in nodes.items():
            if isinstance(node.external_refs, dict) and ZONE_KEY in node.external_refs:
                require(
                    path in owned and owned[path] == node.external_refs[ZONE_KEY],
                    f"{path} 分片码或路径冲突",
                )

    snapshot, changes, additions, unmatched = {}, [], [], []
    for path, plan in sorted(plans.items()):
        node = nodes.get(path)
        if not node:
            snapshot[path] = None
            if directory_only and path not in owned:
                unmatched.append(path)
                continue
            require(path in owned, f"缺少旧节点 {path}，请先核对方言目录")
            additions.append(path)
            continue
        old = node.external_refs
        refs = (
            merge_directory_tags(path, old, plan["taxonomy_v2"])
            if directory_only
            else merge_profiles(path, old, plan)
        )
        if path in owned:
            require(
                old.get(ZONE_KEY) == owned[path] and node.name == plan["name"],
                f"{path} 已被占用或名称不符",
            )
        snapshot[path] = [
            node.pk,
            node.parent_id,
            node.name,
            node.aliases,
            node.description,
            old,
        ]
        description = plan.get("description", node.description)
        if node.description != description or old != refs:
            node.description, node.external_refs = description, refs
            changes.append(node)
    # Only macros get public circles. Do not create circles for every child,
    # overwrite curated copy, re-enable disabled circles or move memberships.
    macros = {
        path: plan
        for path, plan in plans.items()
        if plan["taxonomy_v2"].get("level") == "macro"
    }
    existing = DialectCircle.objects.filter(
        dialect_id__in=[nodes[path].pk for path in macros if path in nodes]
    )
    if apply:
        existing = existing.select_for_update()
    circles = dict(existing.values_list("dialect_id", "pk"))
    missing = {
        path: {
            "name": plan["name"],
            "description": "、".join(
                child["taxonomy_v2"]["sub_2char"]
                for key, child in plans.items()
                if key.rpartition(".")[0] == path
                and child["taxonomy_v2"].get("level") == "sub"
            ),
        }
        for path, plan in macros.items()
        if path not in nodes or nodes[path].pk not in circles
    }
    digest_input = [version, include_zones, plans, snapshot, circles, missing]
    if directory_only:
        digest_input.append("public-directory")
    digest = hashlib.sha256(
        json.dumps(
            digest_input,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    if apply:
        require(confirm == digest, "请用相同参数重新预览，以 --confirm 提交最新摘要")
        Dialect.objects.bulk_update(changes, ["description", "external_refs"])
        for path in additions:
            prefix, code = path.rsplit(".", 1)
            plan = plans[path]
            nodes[path] = Dialect.objects.create(
                parent=nodes[prefix],
                code=code,
                name=plan["name"],
                sort_order=plan["sort_order"],
                description=plan.get("description", ""),
                external_refs={
                    ZONE_KEY: owned[path],
                    **(
                        merge_directory_tags(path, {}, plan["taxonomy_v2"])
                        if directory_only
                        else merge_profiles(path, {}, plan)
                    ),
                },
            )
        for path, fields in missing.items():
            DialectCircle.objects.create(dialect=nodes[path], **fields)
    result = dict(
        circles_created=len(missing),
        version=version,
        applied=apply,
        include_zones=include_zones,
        total=len(plans),
        updated=len(changes),
        created=len(additions),
        unchanged=len(plans) - len(changes) - len(additions) - len(unmatched),
        assigned_points=68 - len(unmatched),
        assigned_micros=34,
        digest=digest,
    )
    if directory_only:
        result["unmatched_points"] = unmatched
        result["assigned_micros"] = len(
            {
                plan["taxonomy_v2"]["micro_code"]
                for path, plan in plans.items()
                if path not in owned and path in nodes
            }
        )
    return result


class Command(BaseCommand):
    help = "预览莆仙话 V2 公开资料。可另建并行分片树，保留原点位编号、层级和权限。"

    def add_arguments(self, parser):
        parser.add_argument("--taxonomy", type=Path, help="公开分片层级 JSON")
        parser.add_argument("--seed", type=Path, help="公开方言介绍 JSON")
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--include-zones", action="store_true", help="另建 5 大片、15 小片、50 微片"
        )
        mode.add_argument(
            "--public-directory",
            action="store_true",
            help="只同步内置的公开分片和已核对的旧点对应，不导入口音介绍",
        )
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--confirm", help="同参数预览返回的 digest")

    def handle(self, *args, **options):
        if options["public_directory"]:
            require(
                not (options["taxonomy"] or options["seed"]),
                "公开目录模式不读取外部资料",
            )
            try:
                version, plans = public_directory(PUBLIC_DIRECTORY)
            except (KeyError, ValueError, TypeError, OSError, AttributeError) as exc:
                raise CommandError("内置公开分片目录格式错误") from exc
            result = synchronize(
                version,
                plans,
                True,
                options["apply"],
                options["confirm"],
                directory_only=True,
            )
            self.stdout.write(json.dumps(result, ensure_ascii=False))
            return
        include_zones = options["include_zones"]
        taxonomy = options["taxonomy"] or material_path(TAXONOMY_MATERIAL)
        seed = options["seed"] or material_path(PROFILE_MATERIAL)
        if taxonomy is None or seed is None:
            raise CommandError(
                f"请指定 --taxonomy 和 --seed，或配置 {TAXONOMY_MATERIAL} 与 {PROFILE_MATERIAL}"
            )
        try:
            version, plans = catalog(Path(taxonomy), Path(seed), include_zones)
        except (KeyError, ValueError, TypeError, OSError, AttributeError) as exc:
            raise CommandError("请核对 V2 公开资料种子和分片文件") from exc
        result = synchronize(
            version, plans, include_zones, options["apply"], options["confirm"]
        )
        self.stdout.write(json.dumps(result, ensure_ascii=False))
