import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from guantou.dialect_codes import resolve_dialect
from guantou.models import AdministrativePlace, LocalPlace

TOWN_CODE = "350399888"
TOWN = "福建省莆田市合成区合成镇"
SOURCE = {"url": "https://fixture.gov.cn/", "version": "2026-01-01"}


class PutianPlaceDirectoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.town = AdministrativePlace.objects.create(
            code="synthetic-town",
            name="合成镇",
            full_name=TOWN,
            level=AdministrativePlace.Level.TOWN,
            coverage=resolve_dialect("闽.莆仙"),
            longitude=0.5,
            latitude=0.25,
        )
        cls.town.dialects.add(resolve_dialect("闽.莆仙.莆田"))

    def setUp(self):
        self.data = {
            "edition": SOURCE,
            "divisions": {TOWN_CODE: TOWN},
            "sources": [
                {
                    **SOURCE,
                    "villages": {TOWN_CODE: ["合成村"]},
                    "communities": {TOWN_CODE: ["合成社区"]},
                    "natural_villages": {TOWN_CODE: {"合成村": ["合成自然村"]}},
                }
            ],
        }
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "putian-place-directory.json"

    def run_import(self, *args):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        out = StringIO()
        call_command("load_putian_place_directory", *args, stdout=out)
        return json.loads(out.getvalue())

    def test_command_without_provisioned_material_has_clear_error(self):
        with patch.dict("os.environ", BOX_PUBLIC_MATERIALS_DIR=""):
            with self.assertRaisesMessage(CommandError, "--file"):
                call_command("load_putian_place_directory", stdout=StringIO())

    def test_preview_apply_and_repeat_preserve_existing_points(self):
        original = (
            self.town.pk,
            self.town.longitude,
            self.town.latitude,
            self.town.source,
        )
        dialects = list(self.town.dialects.values_list("pk", flat=True))

        with patch.dict("os.environ", BOX_PUBLIC_MATERIALS_DIR=str(self.path.parent)):
            preview = self.run_import()
            self.assertEqual(preview["mode"], "preview")
            self.assertEqual(preview["divisions_updated"], 1)
            self.assertEqual(preview["locals_created"], 3)
            self.assertFalse(LocalPlace.objects.exists())
            self.town.refresh_from_db()
            self.assertEqual(self.town.administrative_code, "")

            applied = self.run_import("--apply")
            self.assertEqual(applied["locals_created"], preview["locals_created"])
            self.town.refresh_from_db()
            self.assertEqual(
                (
                    self.town.pk,
                    self.town.longitude,
                    self.town.latitude,
                    self.town.source,
                ),
                original,
            )
            self.assertEqual(self.town.administrative_code, TOWN_CODE)
            self.assertEqual(
                list(self.town.dialects.values_list("pk", flat=True)), dialects
            )
            child = LocalPlace.objects.get(
                town=self.town, parent__name="合成村", name="合成自然村"
            )
            self.assertEqual(child.level, LocalPlace.Level.NATURAL_VILLAGE)
            self.assertTrue(child.code.startswith("putian-local-"))
            self.assertTrue(
                LocalPlace.objects.filter(
                    town=self.town, name="合成社区", level=LocalPlace.Level.COMMUNITY
                ).exists()
            )
            self.assertFalse(LocalPlace.objects.exclude(statistical_code="").exists())
            self.assertFalse(LocalPlace.objects.filter(dialects__isnull=False).exists())

            repeated = self.run_import("--apply")
            self.assertEqual(repeated["divisions_unchanged"], 1)
            self.assertEqual(repeated["locals_unchanged"], applied["locals_created"])
            self.assertEqual(LocalPlace.objects.get(code=child.code).pk, child.pk)

    def test_conflicting_existing_official_code_rolls_back(self):
        self.town.administrative_code = "350399887"
        self.town.administrative_source = SOURCE["url"]
        self.town.administrative_source_version = "2025-12-31"
        self.town.save()

        with self.assertRaisesMessage(CommandError, "需人工核对"):
            self.run_import("--apply", "--file", str(self.path))

        self.town.refresh_from_db()
        self.assertEqual(self.town.administrative_code, "350399887")
        self.assertFalse(LocalPlace.objects.exists())

    def test_missing_parent_cannot_apply_partial_data(self):
        self.data["sources"] = [
            {**SOURCE, "natural_villages": {TOWN_CODE: {"合成父村": ["合成自然村"]}}}
        ]
        with self.assertRaisesMessage(CommandError, "缺少所属村社"):
            self.run_import("--apply", "--file", str(self.path))

        self.town.refresh_from_db()
        self.assertEqual(self.town.administrative_code, "")
        self.assertFalse(LocalPlace.objects.exists())
