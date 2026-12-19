from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from config.public_materials import read_material
from guantou.dialect_codes import resolve_dialect
from guantou.models import AdministrativePlace, Entry, Recording
from guantou.reading_scheme import citation_plan, dictionary_plan, flat_spelling
from lexicon.models import SourceRecord, Topic
from localtools.models import MaterialRevision


class MaterialLoaderTests(SimpleTestCase):
    def test_reads_only_explicitly_provisioned_files(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "fixture.json"
            file.write_text(json.dumps({"label": "合成资料"}), encoding="utf-8")
            with patch.dict(os.environ, BOX_PUBLIC_MATERIALS_DIR=""):
                self.assertEqual(read_material(file.name, []), [])
            with patch.dict(os.environ, BOX_PUBLIC_MATERIALS_DIR=directory):
                self.assertEqual(read_material(file.name, []), {"label": "合成资料"})
                self.assertEqual(read_material("missing.json", []), [])

    def test_corrupt_configured_material_is_reported(self):
        with TemporaryDirectory() as directory:
            (Path(directory) / "malformed.json").write_text("{", encoding="utf-8")
            with patch.dict(os.environ, BOX_PUBLIC_MATERIALS_DIR=directory):
                with self.assertRaises(json.JSONDecodeError):
                    read_material("malformed.json", {})


class PublicCodeBootstrapTests(TestCase):
    def test_local_tool_import_requires_explicit_material_and_publication(self):
        draft = {
            "dialect": "闽.莆仙",
            "kind": "quiz",
            "version": "synthetic-v1",
            "title": "合成问答",
            "accent": "合成口音",
            "source": "Synthetic test",
            "source_url": "",
            "rights": "Synthetic test",
            "payload": {
                "schema": 1,
                "questions": [
                    {
                        "prompt": "选甲",
                        "options": ["甲", "乙"],
                        "answer": 0,
                        "explanation": "示例答案为甲。",
                    }
                ],
            },
        }
        with TemporaryDirectory() as directory:
            file = Path(directory) / "synthetic-quiz.json"
            file.write_text(json.dumps(draft), encoding="utf-8")
            call_command("import_local_material", file, stdout=StringIO())
        local = self.client.get("/local-tools/", {"dialect": "闽.莆仙"})
        self.assertEqual(local.json()["packs"], {})
        MaterialRevision.objects.get(version=draft["version"]).publish()
        packs = self.client.get("/local-tools/", {"dialect": "闽.莆仙"}).json()["packs"]
        self.assertEqual(packs["quiz"]["version"], draft["version"])

    def test_reading_normalization_preserves_the_parser_without_source_tables(self):
        self.assertEqual(flat_spelling("sa1 da4"), "sada")
        self.assertEqual(citation_plan("sa1da4"), "sa1 da4")
        self.assertEqual(dictionary_plan("sa55", "合成点", "甲"), ("", "original", ""))

    def test_fresh_database_has_catalogue_roots_and_no_source_content(self):
        self.assertIsNotNone(resolve_dialect("闽.莆仙"))
        for model in (User, Entry, Recording, SourceRecord, Topic, AdministrativePlace):
            self.assertEqual(model.objects.count(), 0)

    def test_public_discovery_routes_have_stable_empty_payloads(self):
        search = self.client.get("/entries/", {"q": "合成词形"})
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json()["results"], [])
        accents = self.client.get("/lexicon/accents/")
        self.assertEqual(accents.status_code, 200)
        self.assertEqual(accents.json()["dialects"], [])
        self.assertEqual(accents.json()["places"], [])
        self.assertEqual(accents.json()["phonology"]["points"], [])
        atlas = self.client.get("/lexicon/atlas/")
        self.assertEqual(atlas.status_code, 200)
        self.assertEqual(atlas.json()["basemap"], {})
        self.assertIsNone(atlas.json()["bounds"])
        self.assertEqual(atlas.json().get("administrative", {}), {})
        self.assertEqual(atlas.json()["points"], [])
        local = self.client.get("/local-tools/", {"dialect": "闽.莆仙"})
        self.assertEqual(local.status_code, 200)
        self.assertEqual(local.json()["packs"], {})
        self.assertEqual(
            self.client.get("/login/hinghwa/availability").json(), {"enabled": False}
        )

    def test_optional_directory_load_is_idempotent_with_a_synthetic_accent(self):
        code = "闽.莆仙.莆田.合成点"
        old = "闽.莆仙.莆田.模拟旧名"
        point = {
            "code": code,
            "label": "合成点",
            "features": [],
            "hint": "",
            "aliases": [old],
        }
        directory = "guantou.management.commands.load_hinghwa_accents"
        with patch(f"{directory}.dialect_catalog", return_value=[point]):
            output = StringIO()
            call_command("load_hinghwa_accents", stdout=output)
            self.assertIsNone(resolve_dialect(code))
            call_command("load_hinghwa_accents", "--apply", stdout=StringIO())
            asset = resolve_dialect(code)
            self.assertIsNotNone(asset)
            self.assertEqual(resolve_dialect(old).pk, asset.pk)
            call_command("load_hinghwa_accents", "--apply", stdout=StringIO())
            self.assertEqual(resolve_dialect(code).pk, asset.pk)
