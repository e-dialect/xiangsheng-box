"""Install public map centres and attach exact legacy recording localities."""

import json
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from guantou.dialect_codes import resolve_dialect
from guantou.legacy_import import SOURCE_SYSTEM
from guantou.models import EvidenceLink, Recording

from .load_hinghwa_accents import install_hinghwa_accents


def local_name(name):
    return name.removesuffix("镇").removesuffix("乡").removesuffix("街道")


def resolve_place(index, district, town):
    district, town = district.strip(), town.strip()
    district = {"仙游": "仙游县", "涵江": "涵江区", "莆田市": "", "莆田": ""}.get(
        district, district
    )
    if not district and town.endswith(("区", "县")):
        district, town = town, ""
    if not district or district in ("山里", "山里片"):
        return None
    if not town or town == "-":
        return index.get("福建省莆田市" + district)
    return index.get(f"福建省莆田市{district}{local_name(town)}")


def place_index(places):
    result = {}
    for p in places:
        key = local_name(p.full_name) if p.level == "town" else p.full_name
        if key in result:
            raise CommandError("行政地点简称重复，需人工确认")
        result[key] = p
    return result


class Command(BaseCommand):
    help = "载入莆田行政代表点，按旧录音原始行政记录补地点。默认只预览，不覆盖编辑。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        catalog_stats, places = install_hinghwa_accents(apply=options["apply"])
        scope_ids = resolve_dialect("闽.莆仙").descendant_ids()
        stats = Counter(created=catalog_stats.get("created_places", 0))
        index = place_index(places)
        evidence = EvidenceLink.objects.filter(
            recording__usage_dialect_id__in=scope_ids,
            evidence__source_metadata__system=SOURCE_SYSTEM,
            evidence__source_metadata__table="word_pronunciation",
        ).select_related("recording", "evidence")
        pending = {}
        for link in evidence.iterator(chunk_size=500):
            rec = link.recording
            meta = link.evidence.source_metadata
            legacy = rec.metadata.get("legacy", {})
            if (
                rec.recorded_place_id
                or legacy.get("system") != SOURCE_SYSTEM
                or legacy.get("table") != "word_pronunciation"
                or legacy.get("id") != meta.get("id")
            ):
                continue
            place = resolve_place(index, meta.get("county", ""), meta.get("town", ""))
            if place:
                if rec.id in pending and pending[rec.id][1].code != place.code:
                    raise CommandError(f"录音 {rec.pk} 地点有分歧")
                pending[rec.id] = (rec, place)
            else:
                stats["unplaced"] += 1
        if pending and options["apply"]:
            # An editor may set the place while this command checks evidence.
            # Limit the write to rows which are still unset after locking them.
            locked_ids = set(
                Recording.objects.select_for_update()
                .filter(pk__in=pending, recorded_place__isnull=True)
                .values_list("pk", flat=True)
            )
            recordings = []
            for pk in locked_ids:
                rec, place = pending[pk]
                rec.recorded_place = place
                recordings.append(rec)
            Recording.objects.bulk_update(
                recordings, ["recorded_place"], batch_size=200
            )
            pending = recordings
        stats.update(places=len(places), linked=len(pending))
        self.stdout.write(json.dumps(dict(applied=options["apply"], **stats)))
