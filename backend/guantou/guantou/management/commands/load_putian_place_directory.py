"""Apply public administrative names without changing any recording locations."""

import hashlib
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.public_materials import material_path
from guantou.models import AdministrativePlace, LocalPlace

MATERIAL = "putian-place-directory.json"
CITY = "福建省莆田市"
PREVIOUS_NAMES = {
    CITY + "秀屿区笏石街道": CITY + "秀屿区笏石镇",
    CITY + "秀屿区月塘镇": CITY + "秀屿区月塘乡",
}


def provenance(row):
    url = row["url"]
    version = row["version"]
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(".gov.cn")
        or parsed.username is not None
        or len(url) > 500
        or date.fromisoformat(version).isoformat() != version
    ):
        raise ValueError("名录须提供可核的政府官网来源及 ISO 日期")
    return url, version


def local_rows(sources, division_codes):
    rows = {}
    section_levels = {
        "villages": LocalPlace.Level.VILLAGE,
        "communities": LocalPlace.Level.COMMUNITY,
        "natural_villages": LocalPlace.Level.NATURAL_VILLAGE,
    }
    for source in sources:
        url, version = provenance(source)
        if source.keys() - section_levels.keys() - {"title", "url", "version"}:
            raise ValueError(f"{url} 有未知名录分组")
        for kind, level in section_levels.items():
            for town, entries in source.get(kind, {}).items():
                if town not in division_codes or len(town) != 9:
                    raise ValueError(f"村社引用未知乡镇代码 {town}")
                batches = (
                    entries.items() if kind == "natural_villages" else [("", entries)]
                )
                for parent, names in batches:
                    if not isinstance(names, list) or (
                        kind == "natural_villages" and not parent
                    ):
                        raise ValueError(f"乡镇 {town} 下的地名清单有误")
                    for name in names:
                        if (
                            not isinstance(name, str)
                            or not name
                            or name.strip() != name
                            or len(name) > 80
                        ):
                            raise ValueError(f"乡镇 {town} 下的地名有误")
                        path = (town, parent, name)
                        if path in rows:
                            raise ValueError(f"同一地点出现多次：{town} {parent}{name}")
                        rows[path] = (level, url, version)
    return rows


def directory_data(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    division_source = provenance(data["edition"])
    divisions = data["divisions"]
    if (
        not divisions
        or len(set(divisions.values())) != len(divisions)
        or any(
            not re.fullmatch(r"3503(?:[0-9]{2}|[0-9]{5})", code)
            or not name.startswith(CITY)
            or name.strip() != name
            or len(name) > 200
            for code, name in divisions.items()
        )
    ):
        raise ValueError("莆田市行政区划名称或代码格式有误")
    locals_by_path = local_rows(data["sources"], divisions)
    return division_source, divisions, locals_by_path


def fill_fields(obj, fields, stats, apply, *, kind):
    old = {key: getattr(obj, key) for key in fields}
    if old == fields:
        stats[f"{kind}_unchanged"] += 1
        return
    if any(old[key] and old[key] != value for key, value in fields.items()):
        raise CommandError(f"{obj} 已有不同来源、版本或正式编码，需人工核对")
    stats[f"{kind}_updated"] += 1
    if apply:
        for key, value in fields.items():
            setattr(obj, key, value)
        obj.save(update_fields=list(fields))


def unique_index(items, key_of):
    result = {}
    for item in items:
        key = key_of(item)
        if key in result:
            raise CommandError(f"{item} 有多个既有地点，需人工核对")
        result[key] = item
    return result


def planned_towns(divisions, source, stats, apply):
    names = set(divisions.values())
    names.update(PREVIOUS_NAMES[name] for name in names & PREVIOUS_NAMES.keys())
    places = AdministrativePlace.objects.filter(full_name__in=names)
    formal_places = AdministrativePlace.objects.filter(
        administrative_code__in=divisions
    )
    if apply:
        places = places.select_for_update()
        formal_places = formal_places.select_for_update()
    by_name = unique_index(places, lambda place: place.full_name)
    assigned = unique_index(formal_places, lambda place: place.administrative_code)
    towns = {}
    for code, full_name in sorted(divisions.items()):
        names = [full_name, PREVIOUS_NAMES.get(full_name)]
        matches = [by_name[name] for name in names if name in by_name]
        if len(matches) != 1:
            raise CommandError(
                f"{full_name} 缺失或不唯一，请核对 load_hinghwa_accents 装入的地点"
            )
        place = matches[0]
        level = (
            "town" if len(code) == 9 else ("city" if full_name == CITY else "district")
        )
        if place.level != level or (code in assigned and assigned[code].pk != place.pk):
            raise CommandError(f"{full_name} 的地点层级或正式代码存在冲突")
        fill_fields(
            place,
            dict(
                administrative_code=code,
                administrative_source=source[0],
                administrative_source_version=source[1],
            ),
            stats,
            apply,
            kind="divisions",
        )
        if level == "town":
            towns[code] = place
    return towns


def internal_code(town, parent, name):
    # Derive from the stable internal town code, never the authority's numeric code.
    name_key = "\n".join((town.code, parent, name)).encode("utf-8")
    return f"putian-local-{hashlib.sha256(name_key).hexdigest()[:24]}"


def install_local_rows(rows, towns, stats, apply):
    places = LocalPlace.objects.filter(town__in=towns.values())
    if apply:
        places = places.select_for_update()
    places = list(places)
    places_by_id = {place.pk: place for place in places}
    for place in places:
        if place.parent_id:
            parent = places_by_id.get(place.parent_id)
            if not parent or parent.town_id != place.town_id or parent.parent_id:
                raise CommandError(f"{place.name} 已有不合法的所属村社，需人工核对")
    existing = unique_index(
        places,
        lambda place: (
            place.town_id,
            places_by_id[place.parent_id].name if place.parent_id else "",
            place.name,
        ),
    )
    new_codes = {
        (towns[town_code].pk, parent, name): internal_code(
            towns[town_code], parent, name
        )
        for town_code, parent, name in rows
        if (towns[town_code].pk, parent, name) not in existing
    }
    if (
        len(set(new_codes.values())) != len(new_codes)
        or LocalPlace.objects.filter(code__in=new_codes.values()).exists()
    ):
        raise CommandError("新地点的内部编码冲突，需人工核对")
    for (town_code, parent, name), (level, url, version) in sorted(
        rows.items(), key=lambda item: (bool(item[0][1]), item[0])
    ):
        town = towns[town_code]
        parent_place = existing.get((town.pk, "", parent)) if parent else None
        if parent and not parent_place:
            raise CommandError(f"{town}下的{name}缺少所属村社{parent}")
        path = (town.pk, parent, name)
        place = existing.get(path)
        if place:
            if place.level != level or (
                parent_place and place.parent_id != parent_place.pk
            ):
                raise CommandError(f"{town}下的{name}已有不同地点层级或上级")
            # A verified statistical code and its provenance remain an edited record.
            if place.statistical_code:
                stats["locals_with_verified_code_preserved"] += 1
                continue
            fill_fields(
                place,
                dict(source=url, source_version=version),
                stats,
                apply,
                kind="locals",
            )
        else:
            place = LocalPlace(
                code=new_codes[path],
                town=town,
                parent=parent_place,
                level=level,
                name=name,
                source=url,
                source_version=version,
            )
            existing[path] = place
            stats["locals_created"] += 1
            if apply:
                place.save(force_insert=True)


class Command(BaseCommand):
    help = "预览或导入莆田市公开行政区划和村社名录。不修改录音、口音关系或地图代表点。"

    def add_arguments(self, parser):
        parser.add_argument("--file", type=Path, help="已核实的公开名录 JSON")
        parser.add_argument("--apply", action="store_true", help="应用检查通过的导入")

    @transaction.atomic
    def handle(self, *args, **options):
        path = options["file"] or material_path(MATERIAL)
        if path is None:
            raise CommandError(f"请用 --file 指定公开名录，或配置 {MATERIAL}")
        try:
            source, divisions, rows = directory_data(Path(path))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise CommandError(f"无法读取公开名录：{error}") from error
        apply = options["apply"]
        stats = Counter()
        towns = planned_towns(divisions, source, stats, apply)
        install_local_rows(rows, towns, stats, apply)
        output = {"mode": "apply" if apply else "preview", **stats}
        self.stdout.write(json.dumps(output, ensure_ascii=False, sort_keys=True))
