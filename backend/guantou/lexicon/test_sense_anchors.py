import csv
import json
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from siteconfig.models import RegionalGrant

from guantou.dialect_codes import resolve_dialect
from guantou.models import Concept, Dialect, EntrySenseConcept

from .models import ConceptProfile, DictionaryEdition, SourceSenseAnchor


class SourceSenseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for branch, name in (("莆田", "城里"), ("仙游", "城关"), ("山里", "游洋"), ("山里", "新县")):
            Dialect.objects.create(
                code=name, name=name, parent=resolve_dialect(f"闽.莆仙.{branch}")
            )

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "words.csv"
        self.review = self.path.with_suffix(".json")
        self.load("first")
        self.rows = SourceSenseAnchor.objects.filter(record__edition__edition="first")
        self.candidates = self.rows.filter(cue="样本甲")
        self.codes = list(self.candidates.values_list("code", flat=True))
        self.group = dict(code="hh-loofah", label="样本甲", anchors=self.codes)
        self.review.write_text(json.dumps([self.group]))

    def load(self, edition, second="样本甲。"):
        with self.path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["PDF页码", "词条", "拼音", "莆田IPA", "仙游IPA", "释义"])
            for i, (word, meaning) in enumerate(
                [
                    ("甲词", "①样本甲。②工具。"),
                    ("乙词", second),
                    ("丙词", "义同【丁词】。"),
                    ("丁词", "星星。"),
                ],
                1,
            ):
                writer.writerow([i, word, "a21", "a21", "", meaning])
        call_command(
            "import_hinghwa_lexicon",
            edition=edition,
            dictionary=self.path,
            apply=True,
            publish=True,
            index_direct=True,
            stdout=StringIO(),
        )

    def prepare(self, **options):
        out = StringIO()
        call_command(
            "prepare_hinghwa_senses",
            edition=options.pop("edition", "first"),
            stdout=out,
            **options,
        )
        return json.loads(out.getvalue())

    def test_addresses_survive_replay_and_change_only_for_edited_sources(self):
        self.assertEqual(self.rows.count(), 5)
        self.assertEqual(len(set(self.codes)), 2)
        self.assertEqual(self.prepare(apply=True)["new_source_sense_ids"], 0)
        original = Concept.objects.get(code__startswith="hh-ref-")
        original.code = "hh-ref-preexisting"
        original.save()
        self.load("next")
        self.assertEqual(
            set(
                SourceSenseAnchor.objects.filter(
                    record__edition__edition="next", cue="样本甲"
                ).values_list("code", flat=True)
            ),
            set(self.codes),
        )
        self.assertEqual(Concept.objects.filter(code__startswith="hh-ref-").count(), 1)
        self.assertEqual(EntrySenseConcept.objects.filter(concept=original).count(), 4)
        self.load("changed", "苦瓜。")
        self.assertFalse(
            SourceSenseAnchor.objects.filter(
                record__edition__edition="changed",
                record__headword="乙词",
                code__in=self.codes,
            ).exists()
        )
        with self.assertRaises(CommandError):
            self.prepare(edition="changed", reviewed=self.review)

    def test_backfill_preview_is_reversible_and_never_guesses_a_match(self):
        self.rows.delete()
        result = self.prepare()
        self.assertEqual(result["new_source_sense_ids"], 5)
        self.assertFalse(self.rows.exists())
        coverage = self.prepare(apply=True)["coverage"]
        self.assertEqual(coverage["source_senses"], 5)
        self.assertEqual(coverage["linked"], 2)
        self.assertEqual(coverage["multi_form_hints"], 1)
        self.assertEqual(
            set(self.candidates.values_list("code", flat=True)), set(self.codes)
        )
        self.assertEqual(self.prepare(reviewed=self.review)["coverage"]["linked"], 4)
        self.assertFalse(Concept.objects.filter(code="hh-loofah").exists())
        with self.assertRaises(CommandError):
            self.prepare(reviewed=self.review, apply=True)
        for links in (2, 0):
            result = self.prepare(reviewed=self.review, apply=True, publish=True)
            self.assertEqual(result["reviewed"][0]["new_links"], links)
        node = Concept.objects.get(code="hh-loofah")
        self.assertEqual(EntrySenseConcept.objects.filter(concept=node).count(), 2)
        route = "/lexicon/concepts/by-code/hh-loofah/"
        self.assertEqual(
            self.client.get(route).json(),
            self.client.get(f"/lexicon/concepts/{node.pk}/").json(),
        )
        ConceptProfile.objects.filter(concept=node).update(public=False)
        self.assertEqual(self.client.get(route).status_code, 404)

    def test_only_editor_approved_proof_replays_across_editions(self):
        self.assertEqual(self.prepare(export_reviewed=True), [])
        self.prepare(reviewed=self.review, apply=True, publish=True)
        selected = self.prepare(export_reviewed=True)
        self.assertEqual(selected, [dict(self.group, anchors=sorted(self.codes))])
        with self.assertRaises(CommandError):
            self.prepare(export_reviewed=True, apply=True)
        self.load("next")
        self.review.write_text(json.dumps(selected))
        result = self.prepare(
            edition="next", reviewed=self.review, apply=True, publish=True
        )
        self.assertEqual(result["reviewed"][0]["new_links"], 2)
        self.assertEqual(self.prepare(edition="next", export_reviewed=True), selected)
        ConceptProfile.objects.filter(concept__code="hh-loofah").update(public=False)
        with self.assertRaises(CommandError):
            self.prepare(export_reviewed=True)

    def test_conflict_or_stale_link_aborts_whole_batch(self):
        self.review.write_text(json.dumps([self.group, dict(self.group, code="other")]))
        with self.assertRaises(CommandError):
            self.prepare(reviewed=self.review, apply=True, publish=True)
        self.assertFalse(Concept.objects.filter(code="hh-loofah").exists())
        self.review.write_text(json.dumps([self.group]))
        first = self.candidates.first()
        first.sense.gloss = "校订后别义"
        first.sense.save()
        with self.assertRaises(CommandError):
            self.prepare(reviewed=self.review)
        first.sense = None
        first.save()
        with self.assertRaises(CommandError):
            self.prepare(reviewed=self.review)
        DictionaryEdition.objects.update(public=False)
        with self.assertRaises(CommandError):
            self.prepare(reviewed=self.review)

    def test_admin_preview_confirmation_and_role_boundary(self):
        path = "/admin/lexicon/sourcesenseanchor/"
        staff = get_user_model().objects.create_user("editor", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(path).status_code, 403)
        RegionalGrant.objects.create(
            user=staff,
            dialect=DictionaryEdition.objects.get().scope,
            role="editor",
            valid_until=timezone.now() + timedelta(days=1),
        )
        for name in ("senserelation", "conceptrelation", "graphbatch"):
            self.assertEqual(
                self.client.get(f"/admin/lexicon/{name}/").status_code, 200
            )
        self.assertContains(
            self.client.get(path, {"alignment": "waiting"}), "待关联概念"
        )
        hints = self.client.get(path, {"alignment": "similar"})
        self.assertContains(hints, "甲词")
        self.assertContains(hints, "乙词")
        self.assertNotContains(hints, "工具。")
        selected = list(self.candidates.values_list("pk", flat=True))
        action = dict(action="confirm_concept", _selected_action=selected, index="0")
        response = self.client.post(path, action)
        self.assertContains(response, "确认并公开关联")
        self.assertFalse(Concept.objects.filter(code="hh-loofah").exists())
        result = self.client.post(
            path,
            dict(
                action,
                confirm_group="1",
                confirmed="on",
                code="hh-loofah",
                label="样本甲",
            ),
        )
        self.assertEqual(result.status_code, 302)
        self.assertEqual(
            EntrySenseConcept.objects.filter(
                concept__code="hh-loofah", created_by=staff
            ).count(),
            2,
        )
