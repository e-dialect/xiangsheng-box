import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .geography import administrative_labels, atlas_background


class AdministrativeAtlasTests(SimpleTestCase):
    def test_atlas_projects_operator_assets_and_labels(self):
        overlay = {
            "light": "admin/light.png",
            "dark": "admin/dark.png",
            "source_url": "admin/boundaries.geojson",
            "width": 800,
            "height": 600,
        }
        label = {"longitude": 0.25, "latitude": 0.5}
        background = {
            "bounds": {"west": 0, "south": 0, "east": 1, "north": 1},
            "basemap": {"light": "relief.png", "unused": "ignored.png"},
            "administrative": overlay,
            "attribution": "Synthetic test",
        }
        boundaries = {
            "features": [
                {
                    "id": "synthetic",
                    "properties": {
                        "name": "合成区",
                        "level": 6,
                        "tier": "district",
                        "label": label,
                        "internal": "not projected",
                    },
                },
                {"properties": {"name": "无标注区"}},
            ]
        }

        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "atlas-background.json").write_text(json.dumps(background))
            (path / "atlas-boundaries.geojson").write_text(json.dumps(boundaries))
            with patch.dict("os.environ", BOX_PUBLIC_MATERIALS_DIR=directory):
                with override_settings(BOX_ATLAS_ASSET_BASE_URL=""):
                    self.assertEqual(atlas_background()["administrative"], {})
                with override_settings(
                    BOX_ATLAS_ASSET_BASE_URL="https://atlas.invalid/"
                ):
                    administrative_labels.cache_clear()
                    self.addCleanup(administrative_labels.cache_clear)
                    atlas = atlas_background()

        self.assertEqual(atlas["bounds"], background["bounds"])
        self.assertEqual(
            atlas["basemap"], {"light": "https://atlas.invalid/relief.png"}
        )
        admin = atlas["administrative"]
        self.assertEqual(
            admin["source_url"], "https://atlas.invalid/admin/boundaries.geojson"
        )
        self.assertEqual(admin["dark"], "https://atlas.invalid/admin/dark.png")
        self.assertEqual((admin["width"], admin["height"]), (800, 600))
        self.assertEqual(
            admin["labels"],
            [
                {
                    "id": "synthetic",
                    "name": "合成区",
                    "level": 6,
                    "tier": "district",
                    **label,
                }
            ],
        )
