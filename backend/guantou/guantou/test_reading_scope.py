import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from .dialect_codes import resolve_dialect
from .legacy_import import SOURCE_SYSTEM
from .legacy_recordings import CLIP_TABLE
from .models import Dialect, DialectCircle, Recording, LegacyImportRecord
from .reading_scope import reading_caption, reading_subtree
from .test_dialect_profiles_v2 import synthetic_profiles
from .v2_views import selected_dialect_ids


class ZoneReadingScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.materials = synthetic_profiles(Path(directory.name))
        out = StringIO()
        call_command(
            "sync_puxian_profiles_v2", include_zones=True, stdout=out, **cls.materials
        )
        call_command(
            "sync_puxian_profiles_v2",
            include_zones=True,
            apply=True,
            confirm=json.loads(out.getvalue())["digest"],
            stdout=StringIO(),
            **cls.materials,
        )

    def test_public_zone_does_not_reparent_sites_or_carry_grants(self):
        micro = resolve_dialect("闽.莆仙.洋面.城里.荔城")
        city = resolve_dialect("闽.莆仙.莆田.城里")
        county = resolve_dialect("闽.莆仙.仙游.城关")
        street = Dialect.objects.create(code="后街", name="后街", parent=micro)
        self.assertEqual(reading_caption(city), "洋面 · 城里")
        self.assertEqual(reading_caption(county), "仙溪 · 城关")
        self.assertEqual(reading_caption(street), "洋面 · 城里")
        self.assertNotIn(city.pk, micro.descendant_ids())
        for area in (micro.parent.parent, micro.parent, micro):
            with self.subTest(scope=area.code):
                ids = reading_subtree(area)
                self.assertIn(street.pk, ids)
                self.assertIn(city.pk, ids)
                self.assertNotIn(county.pk, ids)
                self.assertNotIn(resolve_dialect("闽.莆仙.莆田.合成甲").pk, ids)
        self.assertEqual(reading_subtree(micro, {micro.pk}), [micro.pk])
        self.assertEqual(reading_subtree(micro, {city.pk}), [])
        self.assertEqual(reading_subtree(city), [city.pk])

    def test_exact_query_and_writes_stay_on_the_physical_tree(self):
        micro = resolve_dialect("闽.莆仙.仙溪.城关.鲤城")
        point = resolve_dialect("闽.莆仙.仙游.城关")
        params = {"dialect_id": micro.pk, "dialect_scope": "subtree"}
        request = SimpleNamespace(method="GET", query_params=params)
        self.assertIn(point.pk, selected_dialect_ids(request))
        request.method = "POST"
        self.assertNotIn(point.pk, selected_dialect_ids(request))
        request.method = "GET"
        params["dialect_scope"] = "exact"
        self.assertEqual(selected_dialect_ids(request), [micro.pk])

    def test_circle_directory_only_lists_macros_and_keeps_root_separate(self):
        headers = {"HTTP_X_BOX_STATION": "pxm"}
        root = resolve_dialect("闽.莆仙")
        old = resolve_dialect("闽.莆仙.莆田")
        other = Dialect.objects.create(name="其他方言", code="其他")
        other_circle = DialectCircle.objects.create(dialect=other, name="莆田圈")
        path = "/circles/"
        page = self.client.get(path, {"page_size": 2}, **headers).json()
        self.assertEqual(page["count"], 5)
        self.assertEqual([r["name"] for r in page["results"]], ["洋面大片", "山海大片"])
        all_rows = self.client.get(path, **headers).json()["results"]
        self.assertEqual(
            [r["name"] for r in all_rows],
            ["洋面大片", "山海大片", "仙溪大片", "北山大片", "下路大片"],
        )
        self.assertEqual(
            self.client.get(path, {"search": "莆田"}, **headers).json()["count"], 0
        )
        self.assertEqual(
            self.client.get(path, {"search": "莆田"}).json()["results"][0]["id"],
            other_circle.pk,
        )
        self.assertEqual(
            self.client.get(path + str(old.circle.pk) + "/", **headers).status_code, 404
        )
        self.assertTrue(DialectCircle.objects.filter(dialect=old).exists())
        umbrella = self.client.get(path, {"station_root": "true"}, **headers).json()[
            "results"
        ]
        self.assertEqual([r["id"] for r in umbrella], [root.circle.pk])
        area = self.client.get(f"/circles/{root.circle.pk}/", **headers).json()[
            "navigation"
        ]
        self.assertEqual(
            [r["id"] for r in area["divisions"]], [r["id"] for r in all_rows]
        )
        self.assertEqual(area["root_id"], root.circle.pk)
        for point in ["莆田.城里", "洋面.城里.荔城", "洋面.城里"]:
            target = resolve_dialect("闽.莆仙." + point)
            rows = self.client.get(
                path, {"dialect_id": target.pk, "dialect_scope": "subtree"}, **headers
            ).json()["results"]
            self.assertEqual([r["name"] for r in rows], ["洋面大片"])
        first = DialectCircle.objects.get(pk=all_rows[0]["id"])
        first.is_active = False
        first.save()
        out = StringIO()
        call_command(
            "sync_puxian_profiles_v2", include_zones=True, stdout=out, **self.materials
        )
        self.assertEqual(json.loads(out.getvalue())["circles_created"], 0)
        self.assertEqual(self.client.get(path, **headers).json()["count"], 4)

    def test_circle_counts_equal_playable_scope_and_only_legacy_defaults_expand(self):
        owner = User.objects.create_user(username="recorder")
        old = resolve_dialect("闽.莆仙.莆田")
        zone = resolve_dialect("闽.莆仙.洋面")

        def clip(node, **extra):
            return Recording.objects.create(
                usage_dialect=node,
                recorder=owner,
                audio_url="https://example.test/demo.mp3",
                visibility=True,
                status=extra.pop("status", Recording.Status.PUBLISHED),
                **extra,
            )

        city = clip(resolve_dialect("闽.莆仙.莆田.城里"))
        micro = clip(resolve_dialect("闽.莆仙.洋面.城里.荔城"))
        clip(resolve_dialect("闽.莆仙.莆田.合成乙"))
        clip(old)
        clip(zone, status=Recording.Status.DRAFT)
        imported = clip(
            old,
            metadata={
                "legacy": {"system": SOURCE_SYSTEM, "table": CLIP_TABLE, "id": 1}
            },
        )
        LegacyImportRecord.objects.create(
            source_system=SOURCE_SYSTEM,
            source_table=CLIP_TABLE,
            source_id="1",
            target_model=Recording._meta.label,
            target_id=imported.pk,
        )
        headers = {"HTTP_X_BOX_STATION": "pxm"}
        path = f"/circles/{zone.circle.pk}/"
        expected = {city.pk, micro.pk, imported.pk}
        self.assertEqual(
            self.client.get(path, **headers).json()["recording_count"], len(expected)
        )
        rows = self.client.get(path + "recordings/", **headers).json()["results"]
        self.assertEqual({r["id"] for r in rows}, expected)
        imported.refresh_from_db()
        self.assertEqual(imported.usage_dialect_id, old.pk)
