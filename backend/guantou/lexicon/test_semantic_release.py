from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import CommandError, call_command
from django.test import TestCase

from guantou.models import Concept, Dialect, Entry, EntrySense, EntrySenseConcept
from localtools.models import MaterialPack

from .models import (
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    SemanticNeighbor,
    SemanticRelease,
    SemanticTopicMembership,
    Topic,
)


class SemanticReleaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.scope = Dialect.objects.get(code="莆仙")
        cls.other = Dialect.objects.create(code="release-outside", name="外站")
        labels = {"parents": "父母", "brother": "兄弟", "sun": "太阳", "moon": "月亮"}
        cls.concepts = {}
        for code, label in {**labels, "private": "隐藏词", "away": "外站词"}.items():
            node = Concept.objects.create(code=code, label=label)
            scope = cls.other if code == "away" else cls.scope
            ConceptProfile.objects.create(
                concept=node, scope=scope, public=code != "private"
            )
            entry = Entry.objects.create(
                usage_dialect=scope, status=Entry.Status.REVIEWED
            )
            sense = EntrySense.objects.create(
                entry=entry, gloss=label, status=EntrySense.Status.REVIEWED
            )
            EntrySenseConcept.objects.create(concept=node, sense=sense)
            cls.concepts[code] = node
        cls.release_edition = DictionaryEdition.objects.create(
            source="release-book",
            title="发版样本",
            edition="2026-12-15",
            scope=cls.scope,
            public=True,
        )
        cls.old_kinship = Topic.objects.create(
            slug="hinghwa-kinship",
            title="旧亲属",
            public=True,
            description="保留旧说明",
            sort_order=4,
        )
        cls.old_branch = Topic.objects.create(
            slug="hinghwa-siblings",
            title="旧兄弟",
            parent=cls.old_kinship,
            public=True,
            sort_order=5,
        )
        cls.other_topic = Topic.objects.create(
            slug="editorial-untouched", title="人工栏目", public=True
        )
        cls.old_kinship.concepts.add(cls.concepts["parents"])
        cls.old_branch.concepts.add(cls.concepts["brother"])
        cls.other_topic.concepts.add(cls.concepts["moon"])
        cls.pack = MaterialPack.objects.create(
            dialect=cls.scope, kind="kinship", official_topic=cls.old_kinship
        )
        cls.other_neighbor = SemanticNeighbor.objects.create(
            source=cls.concepts["parents"],
            target=cls.concepts["brother"],
            topic=cls.old_kinship,
            batch="other-batch",
            public=True,
            rank=1,
            score=0.8,
        )

        def topic(slug, title, parent="", members=()):
            return {
                "slug": slug,
                "title": title,
                "parent": parent,
                "sort_order": 40,
                "description": "" if slug.startswith("hinghwa-") else "新栏目说明",
                "members": list(members),
            }

        cls.manifest = {
            "batch": "pxm-test-v1",
            "edition": cls.release_edition.edition,
            "method": "合成发版测试",
            "catalog": labels,
            "topics": [
                topic("official-family", "家庭"),
                topic("hinghwa-kinship", "旧亲属", "official-family"),
                topic("hinghwa-siblings", "旧兄弟", "official-family"),
                topic("official-sky", "天文"),
                topic("official-stars", "星体", "official-sky", ("sun", "moon")),
                topic("official-empty", "暂无成员"),
            ],
            "neighbors": [
                {
                    "source": "moon",
                    "target": "sun",
                    "topic": "official-stars",
                    "rank": 1,
                    "score": 0.89,
                },
                {
                    "source": "sun",
                    "target": "moon",
                    "topic": "",
                    "rank": 1,
                    "score": 0.84,
                },
            ],
        }

    def run_manifest(self, manifest=None, *, apply=False, withdraw=False):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "release.json"
            value = manifest if manifest is not None else self.manifest
            path.write_text(
                (
                    value
                    if isinstance(value, str)
                    else json.dumps(value, ensure_ascii=False)
                ),
                encoding="utf-8",
            )
            result = StringIO()
            call_command(
                "load_puxian_semantics",
                path,
                apply=apply,
                withdraw=withdraw,
                stdout=result,
            )
            return json.loads(result.getvalue())

    def test_neighbor_only_release_keeps_existing_shelves(self):
        manifest = deepcopy(self.manifest)
        manifest["topics"] = []
        manifest["neighbors"][0].update(topic=self.other_topic.slug, reason="contrast")
        manifest["neighbors"][1]["reason"] = "contrast"
        original = list(Topic.objects.order_by("pk").values())
        self.assertEqual(self.run_manifest(manifest)["summary"]["topics_created"], 0)
        self.assertFalse(SemanticRelease.objects.exists())
        self.run_manifest(manifest, apply=True)
        rows = SemanticNeighbor.objects.filter(batch=manifest["batch"], public=True)
        self.assertEqual(rows.filter(reason="contrast").count(), 2)
        self.assertEqual(rows.filter(topic=self.other_topic).count(), 1)
        self.assertEqual(self.run_manifest(manifest, apply=True)["status"], "existing")
        self.run_manifest(manifest, apply=True, withdraw=True)
        self.assertFalse(rows.exists())
        self.assertEqual(original, list(Topic.objects.order_by("pk").values()))
        self.assertFalse(SemanticTopicMembership.objects.exists())

    def test_neighbor_only_release_still_requires_public_targets_and_topics(self):
        manifest = deepcopy(self.manifest)
        manifest["topics"] = []
        with self.assertRaises(CommandError):
            self.run_manifest(manifest, apply=True)  # Unknown topic
        manifest["neighbors"][0].update(topic="", target="private")
        with self.assertRaises(CommandError):
            self.run_manifest(manifest, apply=True)
        manifest["neighbors"] = []
        with self.assertRaises(CommandError):
            self.run_manifest(manifest, apply=True)
        self.assertFalse(SemanticRelease.objects.exists())

    def test_preview_rolls_back_and_apply_is_repeatable(self):
        report = self.run_manifest()
        self.assertFalse(report["applied"])
        self.assertEqual(report["summary"]["topics_created"], 4)
        self.assertFalse(SemanticRelease.objects.exists())
        self.assertFalse(Topic.objects.filter(slug__startswith="official-").exists())
        self.old_branch.refresh_from_db()
        self.assertEqual(self.old_branch.parent_id, self.old_kinship.pk)

        published = self.run_manifest(apply=True)
        self.assertEqual(published["status"], "loaded")
        self.assertEqual(self.run_manifest(apply=True)["status"], "existing")
        self.assertEqual(SemanticRelease.objects.count(), 1)
        self.assertEqual(SemanticTopicMembership.objects.count(), 6)
        family = Topic.objects.get(slug="official-family")
        self.assertEqual(
            set(family.concepts.values_list("code", flat=True)), {"parents", "brother"}
        )
        self.assertEqual(
            set(family.children.values_list("slug", flat=True)),
            {"hinghwa-kinship", "hinghwa-siblings"},
        )
        self.old_kinship.refresh_from_db()
        self.assertEqual(self.old_kinship.description, "保留旧说明")
        self.assertEqual(self.old_kinship.sort_order, 4)
        self.assertEqual(self.pack.official_topic_id, self.old_kinship.pk)
        neighbors = SemanticNeighbor.objects.filter(
            batch=self.manifest["batch"], public=True
        )
        self.assertEqual(neighbors.count(), 2)
        self.assertEqual(
            set(neighbors.values_list("reason", flat=True)),
            {SemanticNeighbor.Reason.RELATED},
        )
        self.assertFalse(ConceptRelation.objects.exists())

    def test_optional_neighbor_reasons_are_validated_and_stored(self):
        manifest = deepcopy(self.manifest)
        for invalid in ("same_as", "", [], None):
            with self.subTest(reason=invalid):
                manifest["neighbors"][0]["reason"] = invalid
                with self.assertRaisesMessage(CommandError, "近邻推荐理由无效"):
                    self.run_manifest(manifest, apply=True)
        self.assertFalse(SemanticRelease.objects.exists())

        manifest["neighbors"][0]["reason"] = "family"
        self.run_manifest(manifest, apply=True)
        reasons = dict(
            SemanticNeighbor.objects.filter(batch=manifest["batch"]).values_list(
                "target__code", "reason"
            )
        )
        self.assertEqual(reasons, {"sun": "family", "moon": "related"})

    def test_withdraw_keeps_manual_edits_and_unrelated_release(self):
        self.run_manifest(apply=True)
        self.run_manifest(withdraw=True)
        self.assertTrue(
            SemanticNeighbor.objects.filter(
                batch=self.manifest["batch"], public=True
            ).exists()
        )

        stars = Topic.objects.get(slug="official-stars")
        stars.concepts.remove(self.concepts["sun"])
        stars.concepts.add(self.concepts["sun"])
        stars.title = "人工修订星体"
        stars.save(update_fields=["title"])
        self.concepts["moon"].label = "重新命名"
        self.concepts["moon"].save(update_fields=["label"])

        summary = self.run_manifest(withdraw=True, apply=True)
        self.assertEqual(summary["summary"]["withdrawal"]["neighbors_disabled"], 2)
        self.assertEqual(summary["summary"]["withdrawal"]["memberships_removed"], 5)
        self.assertEqual(self.run_manifest(withdraw=True, apply=True), summary)
        self.old_kinship.refresh_from_db()
        self.old_branch.refresh_from_db()
        self.assertIsNone(self.old_kinship.parent_id)
        self.assertEqual(self.old_branch.parent_id, self.old_kinship.pk)
        stars.refresh_from_db()
        self.assertTrue(stars.public)
        self.assertEqual(stars.title, "人工修订星体")
        self.assertEqual(set(stars.concepts.values_list("code", flat=True)), {"sun"})
        self.assertFalse(Topic.objects.get(slug="official-family").public)
        self.other_neighbor.refresh_from_db()
        self.assertTrue(self.other_neighbor.public)
        self.assertFalse(
            SemanticNeighbor.objects.filter(
                batch=self.manifest["batch"], public=True
            ).exists()
        )
        self.assertEqual(self.run_manifest(apply=True)["status"], "withdrawn")

    def test_catalog_drift_and_batch_conflict_do_not_overwrite(self):
        changed = deepcopy(self.manifest)
        changed["catalog"]["sun"] = "旧标题"
        with self.assertRaisesMessage(CommandError, "概念目录已变化"):
            self.run_manifest(changed, apply=True)
        changed = deepcopy(self.manifest)
        changed["catalog"]["private"] = "隐藏词"
        with self.assertRaisesMessage(CommandError, "概念目录已变化"):
            self.run_manifest(changed, apply=True)
        self.assertFalse(SemanticRelease.objects.exists())
        self.run_manifest(apply=True)
        changed = deepcopy(self.manifest)
        changed["method"] = "重名但内容变化"
        for withdraw in (False, True):
            with self.assertRaisesMessage(CommandError, "摘要不一致"):
                self.run_manifest(changed, apply=True, withdraw=withdraw)
        self.assertTrue(
            SemanticNeighbor.objects.filter(
                batch=self.manifest["batch"], public=True
            ).exists()
        )

    def test_invalid_hierarchy_and_duplicate_links_are_rejected(self):
        changes = deepcopy(self.manifest)
        changes["topics"].pop(2)
        with self.assertRaisesMessage(CommandError, "第三级"):
            self.run_manifest(changes, apply=True)
        changes = deepcopy(self.manifest)
        changes["neighbors"].append(changes["neighbors"][0].copy())
        with self.assertRaisesMessage(CommandError, "近邻端点"):
            self.run_manifest(changes, apply=True)
        with self.assertRaisesMessage(CommandError, "重复字段"):
            self.run_manifest('{"batch":"one","batch":"two"}', apply=True)
        self.assertFalse(SemanticRelease.objects.exists())
