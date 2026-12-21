from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .models import Dialect


class FlatDialectDirectoryTests(TestCase):
    def test_only_public_common_names_are_available_to_cards_and_selectors(self):
        from .shared_serializers import DialectRefSerializer

        node = Dialect.objects.create(
            name="示例微片",
            code="public-name-example",
            external_refs={
                "display": {
                    "common_name": " 示例话 ",
                    "region_name": ["样市", "样县"],
                    "street": "内部街巷",
                },
                "private_note": "不能公开",
            },
        )
        card = DialectRefSerializer(node).data
        flat = self.client.get(
            "/dialects/", {"flat": "true", "search": node.code}
        ).json()["results"][0]
        for row in (card, flat):
            self.assertEqual(row["common_name"], "示例话")
            self.assertEqual(row["region_name"], ["样市", "样县"])
            self.assertNotIn("内部街巷", str(row))
            self.assertNotIn("不能公开", str(row))
        for invalid in (
            {"name": "内部"},
            ["甲", "乙", "丙"],
            "门牌123号",
            "甲\n乙",
            "某村",
            ["甲市", "乙镇"],
            "丙社区",
        ):
            node.external_refs = {"display": {"region_name": invalid}}
            self.assertNotIn("region_name", DialectRefSerializer(node).data)

    def test_search_and_order_keep_the_station_scope_and_deep_ancestors(self):
        station = Dialect.objects.get(code="莆仙")
        ordinary = Dialect.objects.create(
            parent=station, code="catalog-normal", name="目录测试普通", sort_order=2
        )
        foreign = Dialect.objects.create(code="catalog-foreign", name="目录测试站外")
        codes = ["闽", station.code]
        names = [station.parent.name, station.name]
        leaf = station
        for depth in range(8):
            code = f"catalog-depth-{depth}"
            name = "目录测试深处" if depth == 7 else f"上一级{depth}"
            leaf = Dialect.objects.create(
                parent=leaf, code=code, name=name, sort_order=1
            )
            codes.append(code)
            names.append(name)

        response = self.client.get(
            "/dialects/",
            {"flat": "true", "search": "目录测试", "page_size": 100},
            HTTP_X_BOX_STATION="pxm",
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["count"], 2)
        self.assertEqual(
            [row["id"] for row in result["results"]], [leaf.pk, ordinary.pk]
        )
        self.assertNotIn(foreign.pk, [row["id"] for row in result["results"]])
        self.assertEqual(result["results"][0]["qualified_code"], ".".join(codes))
        self.assertEqual(result["results"][0]["path_names"], names)

    def test_flat_catalogue_does_not_load_each_rows_ancestors_separately(self):
        station = Dialect.objects.get(code="莆仙")
        parent = Dialect.objects.get(parent=station, code="莆田")
        town = Dialect.objects.create(parent=parent, code="catalog-town", name="示例镇")
        for position in range(24):
            Dialect.objects.create(
                parent=town,
                code=f"catalog-village-{position}",
                name=f"示例村{position}",
            )

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                "/dialects/",
                {"flat": "true", "search": "示例村", "page_size": 100},
                HTTP_X_BOX_STATION="pxm",
            )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["count"], 24)
        self.assertEqual(
            result["results"][0]["path_names"][-2:], [town.name, "示例村0"]
        )
        dialect_selects = [
            query for query in queries if 'FROM "guantou_dialect"' in query["sql"]
        ]
        self.assertLessEqual(len(dialect_selects), 14)
