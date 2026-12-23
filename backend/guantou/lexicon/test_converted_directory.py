"""Regressions for sites that moved their existing locality IDs below microzones."""

import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from guantou.dialect_codes import resolve_dialect
from guantou.hinghwa_accents import ROOT
from guantou.models import Dialect, PronunciationVariant

from .accents import visible_points
from .importing import EditionImporter
from .management.commands.import_hinghwa_lexicon import dialects
from .sources import DICTIONARY
from .testing import add_test_localities
from .views import dialect_data


@override_settings(BOX_STATION_ROOTS={"pxm": ROOT})
class ConvertedDirectoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        add_test_localities()
        preview = StringIO()
        call_command("sync_puxian_profiles_v2", public_directory=True, stdout=preview)
        call_command(
            "sync_puxian_profiles_v2",
            public_directory=True,
            apply=True,
            confirm=json.loads(preview.getvalue())["digest"],
            stdout=StringIO(),
        )
        root = resolve_dialect(ROOT)
        branches = root.children.filter(code__in=["莆田", "仙游", "山里"])
        micros = {
            item.external_refs["puxian_v2_zone"]: item
            for item in Dialect.objects.filter(
                external_refs__taxonomy_v2__level="micro"
            )
        }
        cls.ids = {}
        points = Dialect.objects.filter(pk__in=root.descendant_ids()).select_related(
            "parent__parent__parent__parent"
        )
        moves = []
        for item in points:
            refs = item.external_refs
            micro = refs.get("taxonomy_v2", {}).get("micro_code")
            if micro and "puxian_v2_zone" not in refs:
                cls.ids[item.qualified_code] = item.pk
                item.aliases = [*item.aliases, item.qualified_code]
                item.parent = micros[micro]
                moves.append(item)
        Dialect.objects.bulk_update(moves, ["aliases", "parent"])
        # Keep any fixture FK and give this test its own converted root.
        for branch in branches:
            branch.code = "过渡" + branch.code
            branch.save(update_fields=["code"])

    def setUp(self):
        codes = [
            f"{ROOT}." + item
            for item in ["莆田.城里", "仙游.城关", "山里.游洋", "山里.新县"]
        ]
        self.codes = codes
        catalog = {
            "dialects": [
                {
                    "code": code,
                    "aliases": [],
                    "reference_path": [code],
                    "slice_key": "old",
                    "dialect_slice": "原片",
                }
                for code in codes
            ],
            "branches": [],
            "places": [],
        }
        self.enterContext(patch("lexicon.accents.accent_catalog", return_value=catalog))
        self.enterContext(
            patch(
                "lexicon.accents.load_phonology",
                return_value={
                    "source": "synthetic",
                    "points": [
                        {"key": "a", "code": codes[0]},
                        {"key": "b", "code": codes[1]},
                    ],
                    "pairs": [{"a": "a", "b": "b"}],
                },
            )
        )

    def catalogue(self, station="pxm"):
        response = self.client.get("/lexicon/accents/", HTTP_X_BOX_STATION=station)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_materials_resolve_to_current_sites_not_same_named_zones(self):
        data = self.catalogue()
        by_code = {row["code"]: row for row in data["dialects"]}
        self.assertEqual(
            [b["label"] for b in data["branches"]], ["洋面大片", "仙溪大片", "北山大片"]
        )
        self.assertEqual(
            {r["id"] for r in by_code.values()}, {self.ids[k] for k in self.codes}
        )
        for row in by_code.values():
            self.assertEqual(
                row["reference_path"], [row["code"], *row["fallback_codes"]]
            )
            self.assertEqual(row["fallback_codes"][-1], ROOT)
            self.assertIn("微片", row["dialect_slice"])
        survey = data["phonology"]
        self.assertEqual((len(survey["points"]), len(survey["pairs"])), (2, 1))
        self.assertTrue(all(p["code"] in by_code for p in survey["points"]))
        old = f"{ROOT}.莆田.城里"
        new = f"{ROOT}.洋面.城里.荔城.城里"
        self.assertEqual(by_code[new]["id"], self.ids[old])
        self.assertIn(old, by_code[new]["aliases"])
        self.assertEqual(visible_points({self.ids[old]})[old], self.ids[old])
        self.assertEqual(visible_points(set()), {})
        with self.settings(BOX_STATION_ROOTS={"local": new}):
            limited = self.catalogue("local")
        self.assertEqual([r["code"] for r in limited["dialects"]], [new])
        self.assertEqual([b["label"] for b in limited["branches"]], ["洋面大片"])

    def test_ambiguous_historical_address_is_not_made_unique_by_scope(self):
        old = f"{ROOT}.莆田.城里"
        other = resolve_dialect(f"{ROOT}.仙游.城关")
        other.aliases = [*other.aliases, old]
        other.save(update_fields=["aliases"])
        self.assertNotIn(old, visible_points({self.ids[old]}))
        self.assertNotIn(self.ids[old], [r["id"] for r in self.catalogue()["dialects"]])

    def test_unconverted_alias_owner_still_blocks_the_moved_site(self):
        old = self.codes[0]
        point = self.ids[old]
        old_branch = resolve_dialect(f"{ROOT}.过渡莆田")
        shadow = Dialect.objects.create(
            name="过渡点", code="过渡点", parent=old_branch, aliases=[old]
        )
        self.assertIsNone(resolve_dialect(old))
        self.assertNotIn(old, visible_points({point}))
        self.assertNotIn(point, [r["id"] for r in self.catalogue()["dialects"]])
        self.assertEqual(visible_points({shadow.pk})[shadow.qualified_code], shadow.pk)
        # Even an owner outside the site tree still participates in resolution.
        shadow.parent = None
        shadow.save(update_fields=["parent"])
        self.assertNotIn(old, visible_points({point}))
        shadow.aliases = []
        shadow.save(update_fields=["aliases"])
        self.assertEqual(visible_points({point})[old], point)

    def test_direct_word_link_has_compact_zone_tags_without_private_notes(self):
        city = resolve_dialect(self.codes[0])
        city.external_refs["taxonomy_v2"].update(
            internal="不公开", iff_rule="详情专用", anchor_site="仅供目录"
        )
        card = dialect_data(city)
        tag = card["taxonomy_v2"]
        self.assertEqual(tag["macro_code"], "I")
        self.assertEqual(tag["sub_2char"], "城里")
        self.assertEqual(tag["micro_2char"], "荔城")
        self.assertEqual(card["id"], self.ids[self.codes[0]])
        for private in ("不公开", "详情专用", "仅供目录"):
            self.assertNotIn(private, str(card))
        sparse = (
            Dialect.objects.defer("external_refs")
            .select_related("parent__parent__parent__parent__parent")
            .get(pk=city.pk)
        )
        with self.assertNumQueries(0):
            self.assertNotIn("taxonomy_v2", dialect_data(sparse))

    def test_import_keeps_book_scopes_and_exact_informant_points_distinct(self):
        sites = dialects()
        self.assertEqual(sites["莆"].qualified_code, f"{ROOT}.洋面.城里.荔城")
        self.assertEqual(sites["仙"].qualified_code, f"{ROOT}.仙溪.城关.鲤城")
        self.assertEqual(sites["山里"], sites["莆仙"])
        self.assertEqual(sites["新县"].pk, self.ids[f"{ROOT}.山里.新县"])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "edition.csv"
            path.write_text(
                "PDF页码,词条,拼音,莆田IPA,仙游IPA,释义\n"
                "5,甲乙,guai21,,kuoi21,合成义：看～。‖▲〔仙游游洋〕也念ta21。▲〔仙〕也念da21。\n",
                encoding="utf8",
            )
            edition, _ = EditionImporter(
                DICTIONARY, "after-move", path, sites, publish=True
            ).run()
        entry = edition.records.get().entry
        self.assertEqual(entry.usage_dialect_id, sites["仙"].pk)
        self.assertEqual(entry.senses.get().examples, ["看～"])
        self.assertEqual(
            dict(
                PronunciationVariant.objects.filter(entry=entry).values_list(
                    "surface_romanization", "dialect_id"
                )
            ),
            {
                "ta21": self.ids[f"{ROOT}.山里.游洋"],
                "da21": sites["仙"].pk,
                "guai21": self.ids[f"{ROOT}.仙游.城关"],
            },
        )
        self.assertFalse(
            sites["莆仙"].children.filter(code__in=["莆田", "仙游", "山里"]).exists()
        )
        sites["城里"].parent = sites["仙"]
        sites["城里"].save(update_fields=["parent"])
        with self.assertRaises(CommandError):
            dialects()
