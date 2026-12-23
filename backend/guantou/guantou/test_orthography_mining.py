import json
import hashlib
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from heritage.models import Reading
from lexicon.models import DictionaryEdition, SourceRecord
from .models import (
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    WritingForm,
)
from .orthography_mining import Observation, han_units, ipa_units, mine_candidates
from .orthography_sources import (
    _orthography_quotes,
    database_observations,
    register_signals,
)


def observation(id, writing, ipa="tai55", **overrides):
    return Observation(
        **(
            {
                "entry_id": id,
                "dialect_id": 1,
                "writing": writing,
                "ipa": ipa,
                "ipa_context": "citation",
                "gloss": "宰杀",
                "source_work": f"book-{id}",
                "citation": f"page-{id}",
                "original_writing": writing,
                "original_gloss": "原文",
            }
            | overrides
        )
    )


class OrthographyMiningTests(SimpleTestCase):
    def test_file_to_review_report_preserves_five_whole_writings(self):
        writings = ("刣魚", "杀魚", "台魚", "宰魚", "□魚")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path, output = root / "source.jsonl", root / "report.json"
            rows = [
                observation(i, writing, "tai⁵⁵ hy²⁴")
                for i, writing in enumerate(writings, 1)
            ]
            rows[0] = replace(
                rows[0],
                explicit_alternates=writings[1:],
                quote="又作“杀魚”、“台魚”、“宰魚”、“□魚”",
            )
            duplicates = [
                replace(rows[4], source_work="book-5", citation="reprint 5"),
                replace(rows[0], source_work="another-book", citation="page 17"),
            ]
            data = "\n".join(
                json.dumps(asdict(row), ensure_ascii=False) for row in rows + duplicates
            )
            path.write_text(data, encoding="utf-8")
            call_command(
                "mine_orthography_clusters",
                "--input",
                str(path),
                "--output",
                str(output),
                stdout=StringIO(),
            )
            report = json.loads(output.read_text())
            self.assertEqual(path.read_text(), data)
            self.assertEqual(report["schema"], "orthography-candidates/v1")
            self.assertEqual(report["cluster_sizes"], {"5": 1})
            (cluster,) = report["clusters"]
            self.assertEqual(cluster["suggested_primary_id"], 1)
            (case,) = cluster["cases"]
            self.assertEqual(len(case["pair_evidence"]), 10)
            self.assertEqual({m["writing"] for m in case["members"]}, set(writings))
            square = case["members"][-1]
            self.assertEqual(square["source_count"], 1)
            self.assertTrue(square["contains_square_placeholder"])
            self.assertEqual(
                {a["original_writing"] for a in square["observations"]}, {"□魚"}
            )
            self.assertNotIn("form_type", output.read_text())
            with self.assertRaisesRegex(CommandError, "已存在"):
                call_command(
                    "mine_orthography_clusters",
                    "--input",
                    str(path),
                    "--output",
                    str(output),
                )
            self.assertEqual(report, json.loads(output.read_text()))

    def test_exact_concept_and_homophony_only_yield_pairwise_leads(self):
        rows = [
            observation(i, writing, concept_ids=(9, 10))
            for i, writing in enumerate("刣杀台", 1)
        ]
        report = mine_candidates(rows)
        self.assertEqual(report["clusters"], [])
        self.assertEqual(len(report["weak_pairs"]), 3)
        self.assertEqual(report, mine_candidates(reversed(rows)))

    def test_quoted_writings_do_not_inherit_a_headword_reading_or_entry_id(self):
        cited = observation(
            1,
            "刣魚",
            ipa="tai55hy24",
            explicit_alternates=("杀魚", "宰魚", "□魚"),
            quote="又作“杀魚”、“宰魚”、“□魚”",
        )
        other_point = replace(cited, dialect_id=2, ipa="tai53hy24")
        rows = [cited, other_point, cited, observation(2, "杀魚", ipa="tai55hy22")]
        report = mine_candidates(rows)
        self.assertEqual(report["clusters"], [])
        self.assertEqual(report["weak_pairs"], [])
        self.assertEqual(report, mine_candidates(reversed(rows)))
        (group,) = report["source_quoted_groups"]
        self.assertEqual(group["writings"], ("刣魚", "杀魚", "宰魚", "□魚"))
        self.assertEqual(group["headword_entry_id"], 1)
        self.assertEqual(len(group["headword_observations"]), 2)
        self.assertNotIn("entry_ids", group)
        self.assertNotIn("台魚", str(report))

    def test_annotation_is_an_excerpt_only(self):
        notes = ["【本字】刣", "【训读】杀", "本字作台"]
        source = observation(1, "刣", original_gloss="。".join([*notes, "本字未详"]))
        (pair,) = mine_candidates([source, observation(2, "杀")])["weak_pairs"]
        row = pair["members"][0]["observations"][0]
        self.assertEqual(row["source_annotation_excerpts"], notes)
        self.assertFalse(row["gloss_contains_writing"])
        self.assertNotIn("form_type", row)

    def test_incomplete_graph_and_multisense_bridge_never_make_triples(self):
        a = observation(
            1, "刣", concept_ids=(9,), explicit_alternates=("台",), quote="又作“台”"
        )
        b = observation(
            2,
            "杀",
            concept_ids=(9,),
            sense_id="slaughter",
            explicit_alternates=("刣",),
            quote="又作“刣”",
        )
        b_other = replace(
            b,
            sense_id="knock",
            gloss="击打",
            explicit_alternates=("台",),
            quote="又作“台”",
        )
        c = observation(3, "台", concept_ids=(9,))
        report = mine_candidates([a, b, b_other, c])
        self.assertEqual(report["cluster_sizes"], {2: 2})
        self.assertEqual(
            {tuple(cluster["entry_ids"]) for cluster in report["clusters"]},
            {(1, 2), (1, 3)},
        )

    def test_slot_evidence_comes_from_two_distinct_attested_frames(self):
        rows = [
            observation(1, "刣"),
            observation(2, "杀"),
            observation(3, "刣魚", "tai55hy24", gloss="宰鱼"),
            observation(4, "杀魚", "tai55hy24", gloss="宰鱼"),
            observation(5, "刣雞", "tai55ke24", gloss="宰鸡"),
            observation(6, "杀雞", "tai55ke24", gloss="宰鸡"),
            observation(7, "刣牛", "tai55gø24", gloss="宰牛"),
        ]
        # A duplicate source row for the fish frame does not create a second frame.
        one_frame = rows[:4] + [replace(rows[3], source_work="second-fish-work")]
        self.assertEqual(mine_candidates(one_frame)["clusters"], [])
        equivalent_frame = one_frame + [
            observation(8, "刣鱼", "tai55hy24", gloss="宰鱼"),
            observation(9, "杀鱼", "tai55hy24", gloss="宰鱼"),
        ]
        self.assertEqual(mine_candidates(equivalent_frame)["clusters"], [])
        report = mine_candidates(rows)
        self.assertEqual(len(report["clusters"]), 1)
        (cluster,) = report["clusters"]
        self.assertEqual(cluster["entry_ids"], [1, 2])
        (signal,) = cluster["cases"][0]["pair_evidence"][0]["signals"]
        self.assertEqual(signal["independent_frames"], 2)
        self.assertEqual(
            {
                tuple(proof["writing"] for proof in f["observations"])
                for f in signal["sample_frames"]
            },
            {("刣魚", "杀魚"), ("刣雞", "杀雞")},
        )
        self.assertNotIn("杀牛", str(report))

    def test_dialect_tones_stratum_context_and_unicode_are_distinct(self):
        self.assertEqual(ipa_units("/tai⁵⁵ hy˨˦ /"), ("tai55", "hy24"))
        self.assertEqual(ipa_units("[tai55hy24]"), ("tai55", "hy24"))
        self.assertEqual(ipa_units("tai hy24"), ())
        self.assertEqual(han_units("𩵼\U000e0101〇□"), ("𩵼\U000e0101", "〇", "□"))
        base = observation(
            1, "𩵼\U000e0101", explicit_alternates=("魚",), quote="又作“魚”"
        )
        alt = observation(2, "魚")
        for conflict in (
            {"dialect_id": 2},
            {"ipa": "tai53"},
            {"ipa": "taĩ55"},
            {"ipa": "tai"},
            {"ipa_context": "connected"},
            {"reading_type": "literary"},
            {"writing": "𩵼"},
        ):
            with self.subTest(conflict=conflict):
                self.assertEqual(
                    mine_candidates([base, replace(alt, **conflict)])["clusters"], []
                )
        row = observation(3, "〇", explicit_alternates=("□",), quote="又作“□”")
        (cluster,) = mine_candidates([row, observation(4, "□")])["clusters"]
        first, second = cluster["cases"][0]["members"]
        self.assertFalse(first["contains_square_placeholder"])
        self.assertTrue(second["contains_square_placeholder"])
        self.assertEqual(cluster["suggested_primary_id"], 3)

    def test_homophone_exploration_keeps_distinct_senses_without_a_candidate(self):
        report = mine_candidates(
            [
                observation(1, "刣"),
                observation(2, "台", gloss="平台"),
                observation(3, "台", gloss="台阶"),
                observation(4, "抬", gloss="举起"),
            ]
        )
        (bucket,) = report["exploratory_homophones"]
        self.assertEqual(bucket["writing_count"], 3)
        self.assertEqual(bucket["member_count"], 4)
        self.assertEqual(
            {row["writing"] for row in bucket["sample_observations"]},
            {"刣", "台", "抬"},
        )
        self.assertEqual(report["clusters"], [])
        self.assertEqual(report["weak_pairs"], [])

    def test_jsonl_rejects_a_negative_quote_as_positive_evidence(self):
        row = observation(1, "刣", explicit_alternates=("杀",), quote="不能写成“杀”")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bad.jsonl"
            output = Path(directory) / "report.json"
            path.write_text(json.dumps(asdict(row)))
            with self.assertRaisesRegex(CommandError, "JSONL 第 1 行"):
                call_command(
                    "mine_orthography_clusters",
                    "--input",
                    str(path),
                    "--output",
                    str(output),
                )
            self.assertFalse(output.exists())

    def test_huge_bucket_reports_omission(self):
        report = mine_candidates(
            [observation(i, text) for i, text in enumerate("刣杀台", 1)],
            max_bucket_size=2,
        )
        self.assertEqual(report["skipped_buckets"][0]["reason"], "bucket_size")
        self.assertEqual(report["clusters"], [])


class OrthographyDatabaseSourceTests(TestCase):
    def setUp(self):
        self.point = Dialect.objects.create(code="synthetic", name="合成测试点")
        self.edition = DictionaryEdition.objects.create(
            source="synthetic",
            title="合成测试书",
            edition="a",
            scope=self.point,
            public=True,
        )

    def make_source(self, writing, quote="", status="reviewed"):
        entry = Entry.objects.create(usage_dialect=self.point, status=status)
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text=writing),
            status="reviewed",
            relation_type="primary",
        )
        sense = EntrySense.objects.create(entry=entry, status="reviewed", gloss="宰杀")
        variant = PronunciationVariant.objects.create(
            entry=entry, dialect=self.point, ipa="tai55", status="reviewed"
        )
        evidence = EvidenceRecord.objects.create(
            source_type="book",
            original_writing=writing,
            original_text=quote,
            original_gloss="原释义",
            citation="第 1 页",
        )
        SourceRecord.objects.create(
            edition=self.edition,
            source_key=writing,
            locator="第 1 页",
            kind="entry",
            headword=writing,
            raw={},
            entry=entry,
            evidence=evidence,
        )
        EvidenceLink.objects.create(evidence=evidence, sense=sense)
        EvidenceLink.objects.create(evidence=evidence, pronunciation_variant=variant)
        return entry, evidence

    def test_source_adapter_checks_attestation_and_executes_only_selects(self):
        primary, evidence = self.make_source(
            "刣", "原释义。‖《样本》：“合成例。”俗作“杀”；另见“宰”"
        )
        alternate, _ = self.make_source("杀")
        self.make_source("宰", status="draft")
        EntryWriting.objects.create(
            entry=primary,
            writing=WritingForm.objects.create(text="既有"),
            status="reviewed",
            relation_type="alternate",
        )
        Reading.objects.create(
            source_id=3, character="刣", ipa="tai⁵⁵", locality="原表本地名"
        )
        with CaptureQueriesContext(connection) as executed:
            report = mine_candidates(
                database_observations("default", [self.point.pk], Counter())
            )
            signals = register_signals("default", report)
        self.assertTrue(executed.captured_queries)
        self.assertTrue(
            all(
                query["sql"].startswith("SELECT") for query in executed.captured_queries
            )
        )
        (cluster,) = report["clusters"]
        self.assertEqual(set(cluster["entry_ids"]), {primary.pk, alternate.pk})
        (quote,) = cluster["cases"][0]["pair_evidence"][0]["signals"]
        self.assertEqual(quote["evidence_id"], evidence.pk)
        self.assertEqual(quote["quote"], "俗作“杀”")
        self.assertEqual(
            signals["existing_reviewed_alternates"], {primary.pk: ["既有"]}
        )
        self.assertTrue(signals["single_character_register"]["刣"][0]["same_toned_ipa"])
        self.assertEqual(signals["single_character_register"]["杀"], [])

    def test_ye_zuo_is_a_cited_spelling_only_and_does_not_grant_review(self):
        primary, proof = self.make_source(
            "甲", "合成释义。‖◆也说“丙”。也作“乙”；也讹称“丁”。"
        )
        alternate, _ = self.make_source("乙")
        self.make_source("丙")
        self.make_source("丁")
        before = list(EntryWriting.objects.order_by("pk").values())
        with CaptureQueriesContext(connection) as queries:
            report = mine_candidates(database_observations("default", [], Counter()))
        self.assertTrue(all(q["sql"].startswith("SELECT") for q in queries))
        (group,) = report["source_quoted_groups"]
        self.assertEqual(group["headword_entry_id"], primary.pk)
        self.assertEqual(group["writings"], ("甲", "乙"))
        (cluster,) = report["clusters"]
        self.assertEqual(set(cluster["entry_ids"]), {primary.pk, alternate.pk})
        (signal,) = cluster["cases"][0]["pair_evidence"][0]["signals"]
        self.assertEqual(signal["quote"], "也作“乙”")
        self.assertEqual(signal["evidence_id"], proof.pk)
        self.assertNotIn("form_type", str(report))
        self.assertEqual(list(EntryWriting.objects.order_by("pk").values()), before)

    def test_ye_zuo_requires_a_complete_note_outside_examples(self):
        proof = EvidenceRecord(original_gloss="原释义。‖也作“乙”、“丙”。")
        self.assertEqual(
            list(_orthography_quotes(proof)), [("也作“乙”、“丙”", ("乙", "丙"))]
        )
        for text in (
            "也说“乙”。",
            "‖◆也说“乙”。",
            "〔莆〕说“乙”。",
            "■〔仙〕说“乙”。",
            "义同“乙”。",
            "不能也作“乙”。",
            "某地也作“乙”。",
            "义①也作“乙”。",
            "也作乙。",
            "也作“乙」。",
            "也作“乙”，另有别义。",
            "也作“乙”、“丙、丁”。",
            "举例：「上句。也作“乙”。」",
            "合成注。‖”也作“乙”。",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    list(_orthography_quotes(EvidenceRecord(original_gloss=text))), []
                )

    def test_management_command_reads_a_synthetic_sqlite_snapshot(self):
        primary, evidence = self.make_source("刣", "原释义。又作“杀”、“台”")
        bound = primary.pronunciation_variants.get()
        unrelated = PronunciationVariant.objects.create(
            entry=primary,
            dialect=Dialect.objects.create(code="remote", name="合成异地点"),
            ipa="tai53",
            status="reviewed",
        )
        EvidenceLink.objects.create(evidence=evidence, pronunciation_variant=unrelated)
        alternate, _ = self.make_source("杀")
        self.make_source(
            "宰", "不宜又作“甲”、“乙”。亦作“丁”，“丙”指别字。又作“甲”、“甲乙”。"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.sqlite3"
            output = Path(directory) / "report.json"
            snapshot = sqlite3.connect(path)
            try:
                snapshot.executescript("\n".join(connection.connection.iterdump()))
                # A copy can contain the binding even on a pre-binding checkout.
                names = {
                    row[1]
                    for row in snapshot.execute("PRAGMA table_info(guantou_entrysense)")
                }
                if "bound_pronunciation_id" not in names:
                    snapshot.execute(
                        "ALTER TABLE guantou_entrysense ADD COLUMN bound_pronunciation_id INTEGER"
                    )
                snapshot.execute(
                    "UPDATE guantou_entrysense SET bound_pronunciation_id = ? WHERE entry_id = ?",
                    (bound.pk, primary.pk),
                )
                snapshot.commit()
            finally:
                snapshot.close()
            original = hashlib.sha256(path.read_bytes()).digest()
            result = subprocess.run(
                [
                    sys.executable,
                    "manage.py",
                    "mine_orthography_clusters",
                    "--sqlite",
                    str(path),
                    "--output",
                    str(output),
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=os.environ
                | {"SQLITE_PATH": str(Path(directory) / "unused.sqlite3")},
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(original, hashlib.sha256(path.read_bytes()).digest())
            self.assertFalse((Path(directory) / "unused.sqlite3").exists())
            report = json.loads(output.read_text())
            self.assertEqual(report["input_kind"], "sqlite_entry_ids")
            (quote,) = report["source_quoted_groups"]
            self.assertEqual(quote["writings"], ["刣", "杀", "台"])
            self.assertEqual(quote["headword_entry_id"], primary.pk)
            self.assertEqual(report["statistics"]["readings_outside_sense_binding"], 1)
            self.assertEqual(
                [row["reading_id"] for row in quote["headword_observations"]],
                [bound.pk],
            )
            self.assertEqual(
                set(report["clusters"][0]["entry_ids"]), {primary.pk, alternate.pk}
            )

    def test_command_rejects_writable_database_alias(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "not-created.json"
            with self.assertRaisesRegex(CommandError, "mode=ro"):
                call_command(
                    "mine_orthography_clusters",
                    "--database",
                    "default",
                    "--output",
                    str(output),
                )
            self.assertFalse(output.exists())
