"""Plan and install the public accent directory on an existing database."""

import json
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from config.public_materials import read_material
from guantou.dialect_codes import resolve_dialect
from guantou.hinghwa_accents import (
    MOVED,
    ROOT,
    dialect_catalog,
)
from guantou.models import AdministrativePlace, CuratorGrant, Dialect, DialectCircle
from siteconfig.models import RegionalGrant, StationRule

COAST = f"{ROOT}.莆田.界外"


def check_move_permissions(branches):
    """A branch policy follows tree membership; keep its meaning on existing data."""
    ids = [branch.pk for branch in branches]
    now = timezone.now()
    policies = {
        "CuratorGrant": CuratorGrant.objects.filter(
            dialect_id__in=ids,
            role=CuratorGrant.Role.REGIONAL,
            revoked_at__isnull=True,
            valid_until__gt=now,
        ),
        "RegionalGrant": RegionalGrant.objects.filter(
            dialect_id__in=ids, valid_until__gt=now
        ),
        "StationRule": StationRule.objects.filter(dialect_id__in=ids),
    }
    conflicts = [
        f"{name}={rows.count()}" for name, rows in policies.items() if rows.exists()
    ]
    branch_codes = {branch.qualified_code for branch in branches}
    for key, code in settings.BOX_STATION_ROOTS.items():
        if code in branch_codes:
            conflicts.append(f"BOX_STATION_ROOTS[{key}]={code}")
    if conflicts:
        raise CommandError(
            f"调整 {'、'.join(sorted(branch_codes))} 会改变分支权限或站点范围（{'，'.join(conflicts)}）。"
            "请先核对授权覆盖范围。"
        )


def tree_nodes(root, apply):
    """Read descendants in path order and lock the topology for an applied run."""
    query = Dialect.objects.all()
    if apply:
        query = query.select_for_update()
    paths = {root.pk: ROOT}
    nodes = {ROOT: root}
    level = [root.pk]
    while level:
        following = []
        for node in query.filter(parent_id__in=level).order_by("pk"):
            if node.pk in paths:
                raise CommandError("莆仙话方言树存在环")
            code = f"{paths[node.parent_id]}.{node.code}"
            paths[node.pk] = code
            nodes[code] = node
            following.append(node.pk)
        level = following
    return nodes


@transaction.atomic
def install_hinghwa_accents(*, apply=False):
    """Return (stats, administrative places). Preview only queries the database."""
    catalog = {point["code"]: point for point in dialect_catalog()}
    records = read_material("places.json", {}).get("places", [])
    if not catalog and not records:
        return {"places": 0}, []
    root = resolve_dialect(ROOT)
    if root is None:
        raise CommandError("未配置莆仙话，请先执行 migrate")
    if apply:
        root = Dialect.objects.select_for_update().get(pk=root.pk)
    nodes = tree_nodes(root, apply)
    stats = Counter()
    move_plan = {}
    alias_plan = {}
    changed_branches = set()
    for short_code, old_branch in MOVED.items():
        before = f"{ROOT}.{old_branch}.{short_code}"
        after = f"{ROOT}.山里.{short_code}"
        old, current = nodes.get(before), nodes.get(after)
        if old and current:
            raise CommandError(f"{before} 和 {after} 同时存在，请核对引用")
        if not old and not current:
            continue
        if old:
            changed_branches.update((f"{ROOT}.{old_branch}", f"{ROOT}.山里"))
            move_plan[after] = old
            for path in list(nodes):
                if path == before or path.startswith(before + "."):
                    new_path = after + path[len(before) :]
                    nodes[new_path] = nodes.pop(path)
        for path in nodes:
            if path == after or path.startswith(after + "."):
                alias_plan[path] = before + path[len(after) :]

    if changed_branches:
        check_move_permissions([nodes[code] for code in sorted(changed_branches)])

    alias_owners = {}
    for node in Dialect.objects.exclude(aliases=[]).only("aliases"):
        for alias in node.aliases:
            alias_owners.setdefault(alias, set()).add(node.pk)
    for path, alias in alias_plan.items():
        if alias_owners.get(alias, set()) - {nodes[path].pk}:
            raise CommandError(f"旧方言路径 {alias} 被其他节点占用")

    point_plan = {}
    if COAST not in nodes and any(code.startswith(COAST + ".") for code in catalog):
        point_plan[COAST] = "莆田沿海分支。详细海湾口音见口音目录。"
    for code, point in catalog.items():
        if code not in nodes:
            point_plan[code] = " ".join([*point["features"], point["hint"]])
    known_codes = nodes.keys() | point_plan.keys()
    new_aliases = {}
    for code in point_plan:
        if code.rpartition(".")[0] not in known_codes:
            raise CommandError(f"{code} 的父节点缺失")
        if code in alias_owners:
            raise CommandError(f"新方言路径 {code} 与历史别名冲突")
        point = catalog.get(code, {})
        for alias in set(point.get("aliases", [])):
            if alias in known_codes or alias in alias_owners or alias in new_aliases:
                raise CommandError(f"历史别名 {alias} 对应多个方言点")
            new_aliases[alias] = code

    stats["moved"] = len(move_plan)
    stats["created_dialects"] = len(point_plan)
    for path, alias in alias_plan.items():
        node = nodes[path]
        if alias not in node.aliases:
            stats["added_aliases"] += 1
            if apply:
                node.aliases = [*node.aliases, alias]
                node.save(update_fields=["aliases"])
    if apply:
        for path, node in move_plan.items():
            node.parent = nodes[path.rpartition(".")[0]]
            node.save(update_fields=["parent"])
        for order, (code, description) in enumerate(point_plan.items(), 1000):
            parent, _, name = code.rpartition(".")
            node = Dialect.objects.create(
                parent=nodes[parent],
                code=name,
                name=name,
                description=description,
                sort_order=order,
                aliases=catalog.get(code, {}).get("aliases", []),
            )
            DialectCircle.objects.create(
                dialect=node,
                name=f"{name}圈",
                description=f"一起听、录和校验{name}乡音。",
            )
            nodes[code] = node

    places_query = AdministrativePlace.objects.all()
    if apply:
        places_query = places_query.select_for_update()
    places = []
    existing = places_query.in_bulk(
        [record["code"] for record in records], field_name="code"
    )
    for record in records:
        codes = record.pop("dialects")
        place = existing.get(record["code"])
        if place is None:
            place = AdministrativePlace(**record, coverage=root)
            place.full_clean()
            stats["created_places"] += 1
            if apply:
                place.save(force_insert=True)
        elif place.coverage_id != root.pk:
            raise CommandError(f"{place.code} 已用于另一地区")
        if place.is_active:
            places.append(place)
        else:
            continue
        present_ids = (
            set(place.dialects.values_list("pk", flat=True)) if place.pk else set()
        )
        to_add = []
        for code in codes:
            if code not in known_codes:
                raise CommandError(f"{place.code} 引用了未知方言点 {code}")
            dialect = nodes.get(code)
            if dialect is None or dialect.pk not in present_ids:
                stats["added_place_links"] += 1
                if apply:
                    to_add.append(dialect)
        if to_add:
            place.dialects.add(*to_add)
    stats["places"] = len(places)
    return dict(stats), places


class Command(BaseCommand):
    help = "检查或安装莆仙口音、行政地点和旧方言码映射。默认只预览。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        stats, _ = install_hinghwa_accents(apply=options["apply"])
        self.stdout.write(json.dumps({"applied": options["apply"], **stats}))
