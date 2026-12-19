import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .dialect_codes import resolve_dialect
from .dialect_profiles_v2 import MACRO_ZONES
from .management.commands.sync_puxian_profiles_v2 import BRANCHES, ROOT, zone_catalog
from .models import Dialect

CITY = f"{ROOT}.莆田.城里"
COUNTY = f"{ROOT}.仙游.城关"
ZONE = f"{ROOT}.洋面.城里.荔城"


def synthetic_profiles(folder):
    """Supply a complete topology with generated labels, descriptions and evidence."""
    macros = [
        {
            "code": code,
            "name_2char": short,
            "name_4char": full,
            "summary": "合成摘要",
            "iff_rule": "合成规则",
            "self_test": "合成校验",
        }
        for code, (short, full) in MACRO_ZONES.items()
    ]
    subs = []
    for macro in MACRO_ZONES:
        for index in range(1, 4):
            short = {"I": "城里", "III": "城关"}.get(macro) if index == 1 else None
            short = short or "分" + chr(0x7530 + len(subs))
            subs.append(
                {
                    "code": f"{macro}-{index}",
                    "name_2char": short,
                    "name_4char": short + "合成",
                    "macro": macro,
                    "generation": "合成世代",
                    "mother_lineage": "合成来源",
                    "iff_rule": "合成分类",
                    "self_test": "合成校验",
                }
            )
    micros = []
    for position, sub in enumerate(subs):
        for index in range(4 if position < 5 else 3):
            code = f"{sub['code']}{chr(ord('a') + index)}"
            short = {"I-1a": "荔城", "III-1a": "鲤城"}.get(code)
            short = short or "区" + chr(0x7530 + len(micros))
            micros.append(
                {
                    "code": code,
                    "name_2char": short,
                    "name_4char": short + "合成",
                    "sub": sub["code"],
                    "scope": "合成范围",
                    "feature": "合成特征",
                }
            )
    atlas = {
        "version": "synthetic",
        "mnemonic_20": "合成助记",
        "macros": macros,
        "subzones": subs,
        "microzones": micros,
        "qualified_code_anchors": {},
    }
    zones, codes = zone_catalog(atlas)
    mapped = [row["code"] for row in micros[:34]]
    points = {
        CITY: "I-1a",
        COUNTY: "III-1a",
        f"{ROOT}.莆田.合成甲": "II-1a",
        f"{ROOT}.莆田.合成乙": "II-1a",
    }
    for index, code in enumerate((mapped + mapped)[:64], 1):
        points[f"{ROOT}.山里.合成点{index}"] = code
    seed = [{"key": "闽", "code": "闽"}]
    for path in sorted(BRANCHES | points.keys()):
        parent_path, _, code = path.rpartition(".")
        parent = resolve_dialect(parent_path)
        Dialect.objects.get_or_create(parent=parent, code=code, defaults={"name": code})
        anchor = "合成调研点"
        atlas["qualified_code_anchors"][path] = anchor
        taxonomy = {"anchor_site": anchor}
        if path in points:
            taxonomy.update(zones[codes[points[path]]]["taxonomy_v2"])
            del taxonomy["level"]
        else:
            taxonomy["mnemonic_20"] = atlas["mnemonic_20"]
        seed.append(
            {
                "key": path,
                "parent": parent_path,
                "code": code,
                "description": "合成说明",
                "external_refs": {
                    "profile": {
                        "distribution": "合成分布",
                        "features": ["合成特征"],
                        "sources": ["合成来源"],
                    },
                    "taxonomy_v2": taxonomy,
                },
            }
        )
    taxonomy_file = folder / "puxian-taxonomy-v2.json"
    taxonomy_file.write_text(json.dumps(atlas), encoding="utf-8")
    profiles_file = folder / "puxian-profiles-v2.json"
    profiles_file.write_text(json.dumps(seed), encoding="utf-8")
    return {"taxonomy": taxonomy_file, "seed": profiles_file}


class DialectProfileSyncTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.materials = synthetic_profiles(Path(directory.name))
        cls.city = resolve_dialect(CITY)
        cls.city.external_refs = {
            "private": "内部引用",
            "profile": {"draft": "内部备注"},
            "taxonomy_v2": {"internal": "内部标签"},
        }
        cls.city.save(update_fields=["external_refs"])

    def run_sync(self, **kwargs):
        out = StringIO()
        call_command(
            "sync_puxian_profiles_v2", stdout=out, **{**self.materials, **kwargs}
        )
        return json.loads(out.getvalue())

    def test_dry_run_confirmation_scope_and_idempotence(self):
        other = Dialect.objects.create(
            parent=self.city, name="外加调查点", code="调查点", description="保留"
        )
        original = list(
            Dialect.objects.values_list(
                "pk", "parent_id", "name", "code", "aliases", "sort_order"
            )
        )
        preview = self.run_sync()
        self.assertEqual((preview["total"], preview["created"]), (73, 0))
        self.assertEqual(resolve_dialect(CITY).external_refs, self.city.external_refs)
        with self.assertRaises(CommandError):
            self.run_sync(apply=True)
        with self.assertRaises(CommandError):
            self.run_sync(include_zones=True, apply=True, confirm=preview["digest"])
        self.assertIsNone(resolve_dialect(ZONE))
        self.run_sync(apply=True, confirm=preview["digest"])
        self.assertEqual(self.run_sync()["unchanged"], 73)
        self.assertEqual(
            original,
            list(
                Dialect.objects.values_list(
                    "pk", "parent_id", "name", "code", "aliases", "sort_order"
                )
            ),
        )
        other.refresh_from_db()
        self.assertEqual(other.description, "保留")
        city = resolve_dialect(CITY)
        self.assertEqual(city.external_refs["private"], "内部引用")
        self.assertEqual(city.external_refs["profile"]["draft"], "内部备注")
        self.assertEqual(city.external_refs["taxonomy_v2"]["internal"], "内部标签")
        for path, micro in ((CITY, "荔城"), (COUNTY, "鲤城")):
            self.assertEqual(
                resolve_dialect(path).external_refs["taxonomy_v2"]["micro_2char"], micro
            )

    def test_parallel_directory_and_public_projection(self):
        preview = self.run_sync(include_zones=True)
        self.assertEqual((preview["total"], preview["created"]), (143, 70))
        self.run_sync(include_zones=True, apply=True, confirm=preview["digest"])
        self.assertEqual(self.run_sync(include_zones=True)["unchanged"], 143)
        self.assertEqual(self.run_sync()["unchanged"], 73)
        zone = resolve_dialect(ZONE)
        self.assertEqual(zone.name, "荔城微片")
        self.assertEqual(zone.external_refs["taxonomy_v2"]["level"], "micro")
        self.assertNotIn("anchor_site", zone.external_refs["taxonomy_v2"])
        self.assertEqual(resolve_dialect(CITY).pk, self.city.pk)
        for path in (CITY, ZONE, f"{ROOT}.仙溪.城关.鲤城"):
            response = self.client.get(
                "/dialects/resolve/", {"qualified_code": path}, HTTP_X_BOX_STATION="pxm"
            )
            self.assertEqual(response.status_code, 200)
            item = response.json()
            self.assertEqual(set(item["external_refs"]), {"profile", "taxonomy_v2"})
            self.assertIn("features", item["external_refs"]["profile"])
            self.assertNotIn("内部", str(item["external_refs"]))
            self.assertEqual(
                item["taxonomy_v2"]["micro_2char"],
                "鲤城" if path.endswith("鲤城") else "荔城",
            )
        data = self.client.get(
            "/dialects/", {"flat": "true", "search": "城里"}, HTTP_X_BOX_STATION="pxm"
        ).json()
        city = next(row for row in data["results"] if row["id"] == self.city.pk)
        self.assertNotIn("external_refs", city)
        self.assertNotIn("iff_rule", city["taxonomy_v2"])
        self.assertEqual(city["taxonomy_v2"]["micro_code"], "I-1a")

    def test_stale_digest_and_occupied_paths_rejected(self):
        preview = self.run_sync(include_zones=True)
        Dialect.objects.filter(pk=self.city.pk).update(description="刚调整")
        with self.assertRaises(CommandError):
            self.run_sync(include_zones=True, apply=True, confirm=preview["digest"])
        self.assertIsNone(resolve_dialect(ZONE))
        foreign = Dialect.objects.create(name="外站", code="外站", aliases=[ZONE])
        with self.assertRaises(CommandError):
            self.run_sync(include_zones=True)
        foreign.aliases = []
        foreign.external_refs = {"puxian_v2_zone": "I-1a"}
        foreign.save(update_fields=["aliases", "external_refs"])
        with self.assertRaises(CommandError):
            self.run_sync(include_zones=True)
        foreign.external_refs = {}
        foreign.save(update_fields=["external_refs"])
        Dialect.objects.create(parent=resolve_dialect(ROOT), code="洋面", name="其他点")
        with self.assertRaises(CommandError):
            self.run_sync(include_zones=True)
        self.assertEqual(resolve_dialect(CITY).description, "刚调整")

    def test_command_requires_material_when_directory_is_unconfigured(self):
        from unittest.mock import patch

        with patch.dict("os.environ", BOX_PUBLIC_MATERIALS_DIR=""):
            with self.assertRaisesMessage(CommandError, "--taxonomy"):
                call_command("sync_puxian_profiles_v2", stdout=StringIO())

    def test_inconsistent_seed_rejected(self):
        rows = json.loads(self.materials["seed"].read_text(encoding="utf-8"))
        row = next(row for row in rows if row["code"] == "城里")
        row["external_refs"]["taxonomy_v2"]["micro_2char"] = "鲤城"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "seed.json"
            path.write_text(json.dumps(rows), encoding="utf-8")
            with self.assertRaises(CommandError):
                self.run_sync(seed=path)
