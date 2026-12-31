import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ImproperlyConfigured
from django.conf import settings
from django.test import TestCase

from guantou.models import Entry
from siteconfig.stations import root_for
from .station_registry import bind_station_hosts


class StationRegistryTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "stations.json"
        self.catalog = {
            "box": {"dialect": ""},
            "sample-region": {
                "dialect": "闽.莆仙.仙游",
                "h5": {"test": "https://sample.test/"},
                "api": {"test": "https://api.sample.test"},
                "mini_api": {"test": "https://mini.sample.test"},
                "separate_mini_api": True,
                "xhs_api": {"test": "https://xhs.sample.test"},
            },
        }

    def bindings(self):
        self.path.write_text(json.dumps(self.catalog))
        roots, hosts, mini, xhs = {}, {}, {}, {}
        bind_station_hosts(self.path, "test", roots, hosts, mini, xhs)
        return dict(
            BOX_STATION_ROOTS=roots,
            BOX_STATION_HOSTS=hosts,
            BOX_MINI_API_HOSTS=mini,
            BOX_XHS_API_HOSTS=xhs,
        )

    def test_new_station_pins_scope_and_client_from_catalog(self):
        self.assertEqual(
            self.client.get(
                "/dialects/", HTTP_X_BOX_STATION="sample-region"
            ).status_code,
            503,
        )
        outside = Entry.objects.create(
            usage_dialect=root_for("pxm"), summary="不属于该站", visibility=True
        )
        with self.settings(**self.bindings()):
            self.assertEqual(root_for("sample-region").code, "仙游")
            for host in [
                "sample.test",
                "api.sample.test",
                "mini.sample.test",
                "xhs.sample.test",
            ]:
                response = self.client.get(
                    f"/entries/{outside.pk}/", HTTP_HOST=host, HTTP_X_BOX_STATION="box"
                )
                self.assertEqual(response.status_code, 404)
            data = self.client.get(
                "/site-settings/capabilities",
                HTTP_HOST="mini.sample.test",
                HTTP_X_BOX_PLATFORM="h5",
            ).json()
            self.assertFalse(data["actions"]["comment_write"])
            data = self.client.get(
                "/site-settings/capabilities", HTTP_HOST="api.sample.test"
            ).json()
            self.assertTrue(data["actions"]["comment_write"])

    def test_mini_hosts_pin_both_station_and_platform(self):
        with self.settings(**self.bindings()):
            for host, expected, hint in (
                ("xhs.sample.test", "mp-xhs", "mp-weixin"),
                ("mini.sample.test", "mp-weixin", "mp-xhs"),
            ):
                response = self.client.get(
                    "/site-settings/capabilities",
                    HTTP_HOST=host,
                    HTTP_X_BOX_PLATFORM=hint,
                    HTTP_X_BOX_STATION="box",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.wsgi_request.station_key, "sample-region")
                self.assertEqual(response.wsgi_request.station_platform, expected)

    def test_production_catalog_station_and_client(self):
        self.path = Path(settings.PROJECT_ROOT, "frontend/profiles/stations.json")
        roots, web, mini = {}, {}, {}
        bind_station_hosts(self.path, "production", roots, web, mini)
        with self.settings(
            ALLOWED_HOSTS=[*web, *mini],
            BOX_STATION_ROOTS=roots,
            BOX_STATION_HOSTS=web,
            BOX_MINI_API_HOSTS=mini,
        ):
            for host, client in (
                ("api.pxm.example.invalid", "h5"),
                ("mp-api.pxm.example.invalid", "mp-weixin"),
            ):
                with self.subTest(host=host):
                    response = self.client.get(
                        "/site-settings/capabilities", HTTP_HOST=host, secure=True
                    )
                    request = response.wsgi_request
                    self.assertEqual(request.station_key, "pxm")
                    self.assertEqual(request.station_platform, client)
                    self.assertEqual(request.station_root_id, root_for("pxm").pk)
                    self.assertEqual(
                        response.json()["actions"]["comment_write"], client == "h5"
                    )

    def test_missing_region_never_uses_the_shared_dictionary(self):
        entry = Entry.objects.create(summary="公开样词", visibility=True)
        path = f"/entries/{entry.pk}/"
        for roots in ({}, {"sample": "absent"}):
            with self.settings(
                BOX_STATION_HOSTS={"sample.test": "sample"},
                BOX_MINI_API_HOSTS={"mini.sample.test": "sample"},
                BOX_PRODUCT_PROFILE_ORIGINS={"https://public.sample.test": "sample"},
                BOX_STATION_ROOTS=roots,
            ):
                for headers in (
                    {"HTTP_HOST": "sample.test"},
                    {"HTTP_HOST": "mini.sample.test"},
                    {"HTTP_HOST": "public.sample.test"},
                    {"HTTP_ORIGIN": "https://public.sample.test"},
                    {"HTTP_X_BOX_STATION": "sample"},
                ):
                    with self.subTest(roots=roots, headers=headers):
                        reply = self.client.get(path, secure=True, **headers)
                        self.assertEqual(reply.status_code, 503)
                        self.assertNotIn(entry.summary, reply.json().values())
                for key in ("box", "general"):
                    self.assertEqual(
                        self.client.get(path, HTTP_X_BOX_STATION=key).status_code, 200
                    )

    def test_bad_declarations_do_not_open_unscoped_fallback(self):
        profile = self.catalog["sample-region"]
        for field, bad in [
            ("dialect", ""),
            ("api", {"test": "http://x.test"}),
            ("api", {"test": "https://*.sample.test"}),
            ("mini_api", profile["api"]),
            ("xhs_api", profile["mini_api"]),
            ("xhs_api", profile["api"]),
            ("xhs_api", profile["h5"]),
            ("xhs_api", {"test": "https://xhs.example.test/path"}),
        ]:
            good = profile[field]
            profile[field] = bad
            with self.subTest(field=field), self.assertRaises(ImproperlyConfigured):
                self.bindings()
            profile[field] = good
        self.catalog["another"] = {**profile, "dialect": "其他"}
        with self.assertRaises(ImproperlyConfigured):
            self.bindings()
