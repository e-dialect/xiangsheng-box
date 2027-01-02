from io import StringIO
import json

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceRecord,
    WritingForm,
)
from .anchors import prepare_anchors
from .credits import ANONYMOUS
from .example_index import rebuild_source_examples
from .models import (
    BookDisplay,
    DictionaryEdition,
    ExampleText,
    ExpressionSource,
    LegacyBookCredit,
    SourceExample,
    SourceRecord,
)
from .parsing import parse_definition
from .sources import JMCH, LEGACY, LITERARY, DICTIONARY


class SourceExampleTests(TestCase):
    def setUp(self):
        self.root = Dialect.objects.get(code="莆仙")
        self.book = self.edition(JMCH, "合成原表")
        self.archive = self.edition(LEGACY, "昔日转录")
        self.original = "样例义：𠀀～试～（两次词头）。△再试～。"
        self.sense, self.record = self.word(self.book, "甲乙", self.original)
        self.old, self.transcript = self.word(self.archive, "甲乙", self.original)
        self.credit = LegacyBookCredit.objects.create(
            record=self.transcript,
            proof=self.transcript.evidence,
            original=self.record,
            match="exact",
        )

    def edition(self, source, title):
        return DictionaryEdition.objects.create(
            source=source,
            title=title,
            edition="synthetic",
            scope=self.root,
            public=True,
        )

    def word(self, edition, writing, original):
        is_archive = edition.source == LEGACY
        reading = edition.source == LITERARY
        parsed = parse_definition(original).senses[0]
        gloss = original if is_archive or reading else parsed.gloss
        entry = Entry.objects.create(
            usage_dialect=edition.scope,
            visibility=True,
            summary=gloss,
            status="draft" if is_archive else "reviewed",
        )
        form, _ = WritingForm.objects.get_or_create(text=writing)
        EntryWriting.objects.create(
            entry=entry, writing=form, relation_type="primary", status="reviewed"
        )
        sense = EntrySense.objects.create(
            entry=entry,
            gloss=gloss,
            sense_number=1,
            status=entry.status,
            examples=[] if is_archive or reading else parsed.examples,
        )
        source = SourceRecord.objects.create(
            edition=edition,
            entry=entry,
            source_key=str(entry.pk),
            locator="第八页",
            headword=writing,
            kind="reading" if reading else "entry",
            owns_entry=not is_archive,
            raw={"释义": original},
            evidence=EvidenceRecord.objects.create(
                source_type="legacy" if is_archive else "book",
                original_writing=writing,
                original_gloss=original,
                original_text=original,
            ),
        )
        return sense, source

    def build(self):
        editions = DictionaryEdition.objects.filter(edition="synthetic")
        prepare_anchors(editions)
        return rebuild_source_examples(
            list(editions.values_list("id", flat=True)), apply=True
        )

    def get(self, path, **params):
        result = self.client.get(path, params, HTTP_X_BOX_STATION="pxm")
        self.assertEqual(result.status_code, 200)
        return result.json()

    def form(self, writing="甲乙"):
        return self.get("/lexicon/forms/", writing=writing)

    def search(self, term):
        return self.get("/entries/", mode="example", q=term)

    def test_printed_list_includes_shared_first_member(self):
        book = self.edition(DICTIONARY, "合成量词")
        sense, _ = self.word(book, "合乙", "量词：蜀～甲。")
        sense.examples = ["蜀～甲丨蜀～乙"]
        sense.save(update_fields=["examples"])
        raw = "量词：蜀～甲丨蜀～乙。"
        SourceRecord.objects.create(
            edition=book,
            entry=sense.entry,
            source_key="second",
            headword="合乙",
            kind="entry",
            owns_entry=False,
            raw={"释义": raw},
            evidence=EvidenceRecord.objects.create(
                source_type="book",
                original_writing="合乙",
                original_gloss=raw,
                original_text=raw,
            ),
        )
        for indexed in (False, True):
            if indexed:
                self.build()
            examples = self.form("合乙")["senses"][0]["examples"]
            self.assertEqual(
                [x["text"].rstrip("。") for x in examples], ["蜀合乙甲", "蜀合乙乙"]
            )
            self.assertEqual(len(examples[0]["sources"]), 2)

    def test_previous_parser_combined_list_falls_back_without_rewriting_index(self):
        from unittest.mock import patch

        from .example_queries import matching_examples

        book = self.edition(DICTIONARY, "合成量词")
        sense, record = self.word(book, "合乙", "量词：蜀～甲丨蜀～乙。")
        # Only the indexed witness can satisfy the search, never the JSON fallback.
        sense.examples = []
        sense.save(update_fields=["examples"])
        prepare_anchors([book])
        with patch("lexicon.example_index.VERSION", 1), patch(
            "lexicon.example_index.documented_examples",
            return_value={1: ["蜀～甲丨蜀～乙。"]},
        ):
            rebuild_source_examples([book.pk], apply=True)
        rows = SourceExample.objects.filter(record=record)
        before = list(rows.values())
        self.assertEqual(len(before), 1)
        examples = self.form("合乙")["senses"][0]["examples"]
        self.assertEqual([x["text"] for x in examples], ["蜀合乙甲", "蜀合乙乙。"])
        for query in ("蜀合乙甲", "蜀合乙乙"):
            self.assertEqual(
                [item["id"] for item in self.search(query)["results"]], [sense.entry_id]
            )
        self.assertEqual(self.search("蜀合乙甲丨蜀合乙乙")["count"], 0)
        self.assertEqual(self.search("甲丨蜀")["count"], 0)
        self.assertFalse(matching_examples("蜀合乙甲丨蜀合乙乙", [book.scope_id]))
        with self.assertRaises(ValueError):
            rebuild_source_examples([book.pk], apply=True)
        self.assertEqual(list(rows.values()), before)

        # An unrelated public witness cannot replace a hidden or invalid one.
        self.word(self.book, "合乙", "另义：另～。")
        rows.update(review_flags=["punctuation"])
        self.assertEqual(self.search("蜀合乙甲")["count"], 0)
        rows.update(review_flags=[], position=1)
        self.assertEqual(self.search("蜀合乙甲")["count"], 0)
        rows.update(position=0)
        book.public = False
        book.save(update_fields=["public"])
        self.assertEqual(self.search("蜀合乙甲")["count"], 0)
        book.public = True
        book.scope = Dialect.objects.create(code="other-index", name="异地")
        book.save(update_fields=["public", "scope"])
        self.assertEqual(self.search("蜀合乙乙")["count"], 0)
        self.assertEqual(list(rows.values()), before)

    def test_splitting_v1_list_does_not_reassign_other_slots(self):
        from unittest.mock import patch

        book = self.edition(DICTIONARY, "合成量词")
        parts = ["蜀～甲丨蜀～乙。", "跟～丙。"]
        sense, record = self.word(book, "合乙", "量词：" + "△".join(parts))
        sense.examples = []
        sense.save(update_fields=["examples"])
        prepare_anchors([book])
        with patch("lexicon.example_index.VERSION", 1), patch(
            "lexicon.example_index.documented_examples", return_value={1: parts}
        ):
            rebuild_source_examples([book.pk], apply=True)
        rows = SourceExample.objects.filter(record=record)
        self.assertEqual(self.search("跟合乙丙")["count"], 1)
        rows.filter(position=1).update(review_flags=["punctuation"])
        self.assertEqual(self.search("跟合乙丙")["count"], 0)
        self.assertEqual(self.search("蜀合乙乙")["count"], 1)
        # The semantic index must respect the same boundaries as literal search.
        from guantou.search_profiles.bm25_index import BM25Index

        notes = {}
        with patch.object(
            BM25Index,
            "add",
            lambda _, pk, region, fields: notes.update({pk: fields[3]}),
        ):
            BM25Index.build(None)
        self.assertIn("蜀合乙乙", notes[record.entry_id])
        self.assertNotIn("蜀合乙甲丨蜀合乙乙", notes[record.entry_id])
        self.assertNotIn("跟合乙丙", notes[record.entry_id])
        rows.filter(position=0).update(input_digest="0" * 64)
        self.assertEqual(self.search("蜀合乙乙")["count"], 0)

    def test_unchanged_version_one_witness_remains_searchable_and_untouched(self):
        self.build()
        SourceExample.objects.update(parser_version=1)
        before = list(SourceExample.objects.order_by("pk").values())
        self.assertGreater(self.search("再试甲乙")["count"], 0)
        self.assertEqual(self.build()["new_occurrences"], 0)
        self.assertEqual(list(SourceExample.objects.order_by("pk").values()), before)

    def test_one_text_many_originals_and_exact_archive_only(self):
        self.assertEqual(self.build()["new_texts"], 2)
        self.assertEqual(SourceExample.objects.count(), 4)
        self.assertEqual(self.build()["new_occurrences"], 0)
        self.assertEqual(self.build()["new_texts"], 0)
        before = self.sense.examples
        senses = self.form()["senses"]
        self.assertEqual(len(senses), 2)
        for sense in senses:
            self.assertEqual(sense["gloss"]["text"], "样例义")
            self.assertEqual(
                [x["text"] for x in sense["examples"]], ["𠀀甲乙试甲乙。", "再试甲乙。"]
            )
            first = sense["examples"][0]
            self.assertEqual(first["translation"], "两次词头")
            self.assertEqual(
                first["headword_ranges"],
                [{"start": 2, "end": 4}, {"start": 5, "end": 7}],
            )
            self.assertEqual(
                {x["id"] for x in first["sources"]},
                {self.record.id, self.transcript.id},
            )
            self.assertNotIn("ipa", first)
        self.sense.refresh_from_db()
        self.assertEqual(self.sense.examples, before)
        self.credit.match = "revised"
        self.credit.save(update_fields=["match"])
        for sense in self.form()["senses"]:
            self.assertEqual(len(sense["examples"][0]["sources"]), 1)

    def test_full_text_and_translation_without_enlarging_public_scope(self):
        self.build()
        for term in ("𠀀甲乙试甲乙", "两次词头", "再试甲乙"):
            self.assertEqual(
                [x["id"] for x in self.search(term)["results"]], [self.sense.entry_id]
            )
        self.book.public = False
        self.book.save(update_fields=["public"])
        self.assertEqual(self.search("两次词头")["count"], 0)
        self.assertEqual(self.search("再试甲乙")["count"], 0)
        remaining = self.form()["senses"]
        self.assertEqual([s["id"] for s in remaining], [self.old.id])
        self.assertEqual(len(remaining[0]["examples"][0]["sources"]), 1)

    def test_search_card_requires_one_public_expression_matching_the_filters(self):
        remote = self.edition(DICTIONARY, "异地合成书")
        remote.scope = Dialect.objects.create(code="remote-card", name="异地")
        remote.save(update_fields=["scope"])
        other, record = self.word(remote, "丙丁", "另义：再试～。")
        draft, _ = self.word(self.archive, "别形", self.original)
        concept = Concept.objects.create(code="retry", label="再试甲乙")
        EntrySenseConcept.objects.create(sense=draft, concept=concept)
        for sense, source in ((self.sense, self.record), (other, record)):
            link = EntrySenseConcept.objects.create(sense=sense, concept=concept)
            ExpressionSource.objects.create(link=link, record=source)
        self.build()
        self.assertEqual(self.search("再试甲乙")["count"], 1)

        def cards(**filters):
            return self.get(
                "/entries/",
                search="再试甲乙",
                include_concepts=1,
                include_writing_index=1,
                dialect_scope="subtree",
                page=1,
                page_size=20,
                **filters
            )["concepts"]

        self.assertEqual([row["id"] for row in cards()], [concept.pk])
        # A local public expression and a different station's matching
        # spelling must never combine to qualify a card.
        self.assertEqual(cards(writing="丙丁"), [])
        # This local spelling matches an entry, but its draft sense has no
        # published expression proof. The other sense cannot supply it.
        self.assertEqual(cards(writing="别形"), [])
        self.book.public = False
        self.book.save(update_fields=["public"])
        self.assertEqual(cards(), [])
        self.assertEqual(self.search("再试甲乙")["count"], 0)

    def test_edited_sense_and_different_station_are_not_new_hits(self):
        remote = self.edition(DICTIONARY, "异地合成书")
        remote.scope = Dialect.objects.create(code="example-remote", name="异地")
        remote.save(update_fields=["scope"])
        self.word(remote, "丙", "合成：隔壁～。")
        self.build()
        self.assertEqual(self.search("隔壁丙")["count"], 0)
        self.sense.gloss = "修订后的独立释义"
        self.sense.examples = [{"text": "人工新句", "translation": "另行补充"}]
        self.sense.save(update_fields=["gloss", "examples"])
        self.assertEqual(self.search("再试甲乙")["count"], 0)
        self.assertEqual(self.search("人工新句")["count"], 1)
        item = next(s for s in self.form()["senses"] if s["id"] == self.sense.pk)
        self.assertEqual([x["text"] for x in item["examples"]], ["人工新句"])

    def test_different_annotations_and_unaligned_source_numbers(self):
        other = self.edition(DICTIONARY, "隐名")
        self.word(other, "甲乙", "不同释义：𠀀～试～（不同译文）。")
        _, archive = self.word(self.archive, "多", "①一：甲～。②二：乙～。")
        self.build()
        rows = SourceExample.objects.filter(record=archive).order_by(
            "source_sense_number"
        )
        self.assertEqual(
            list(rows.values_list("source_sense_number", "sense_id")),
            [(1, None), (2, None)],
        )
        self.assertTrue(all("unaligned" in x.review_flags for x in rows))
        self.assertEqual(ExampleText.objects.filter(text="𠀀甲乙试甲乙。").count(), 2)
        BookDisplay.objects.create(scope=self.root, source=DICTIONARY, anonymous=True)
        data = self.form()
        serialized = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("隐名", serialized)
        self.assertIn(ANONYMOUS, serialized)

    def test_reading_examples_do_not_generate_a_compound_sound(self):
        edition = self.edition(LITERARY, "合成字表")
        self.word(edition, "金", "～石")
        self.word(edition, "石", "金～")
        self.build()
        self.assertEqual(ExampleText.objects.filter(text="金石").count(), 2)
        for writing in ("金", "石"):
            item = self.form(writing)["senses"][0]["examples"][0]
            self.assertEqual(item["type"], "字例")
            self.assertEqual(item["text"], "金石")
            self.assertNotIn("ipa", item)
        self.assertEqual(self.search("金石")["count"], 2)

    def test_no_index_compatibility_does_not_swallow_a_partial_or_manual_example(self):
        self.sense.examples.extend(
            ["另一～。△新补～。", {"content": "人工例", "translation": "手写"}]
        )
        self.sense.save(update_fields=["examples"])
        item = next(s for s in self.form()["senses"] if s["id"] == self.sense.pk)
        self.assertEqual(
            [x["text"] for x in item["examples"]],
            ["𠀀甲乙试甲乙。", "再试甲乙。", "另一甲乙。△新补甲乙。", "人工例"],
        )

    def test_preview_rejects_changed_plan_or_modified_evidence_atomically(self):
        prepare_anchors([self.book, self.archive])

        def command(*args):
            out = StringIO()
            call_command(
                "index_source_examples",
                "--edition-id",
                str(self.book.pk),
                *args,
                stdout=out
            )
            return json.loads(out.getvalue())

        preview = command()
        self.assertEqual(preview["new_occurrences"], 2)
        self.assertFalse(ExampleText.objects.exists())
        with self.assertRaises(CommandError):
            command("--apply", "--expect", "stale")
        self.assertFalse(SourceExample.objects.exists())
        command("--apply", "--expect", preview["sha256"])
        row = SourceExample.objects.first()
        row.fragment = "人工审校文本"
        row.save(update_fields=["fragment"])
        with self.assertRaises(CommandError):
            command()
        self.assertEqual(SourceExample.objects.count(), 2)
        self.assertEqual(SourceExample.objects.get(pk=row.pk).fragment, "人工审校文本")

    def test_anonymous_mentions_are_not_search_terms_in_either_storage_format(self):
        edition = self.edition(DICTIONARY, "合成书名")
        sense, _ = self.word(edition, "试", "合成义：看～《大词典》。")
        sense.examples = [
            "看试《大词典》。",
            {"content": "人工例句", "translation": "据《大词典》"},
        ]
        sense.save(update_fields=["examples"])
        self.build()
        BookDisplay.objects.create(scope=self.root, source=DICTIONARY, anonymous=True)
        self.assertEqual(self.search("大词典")["count"], 0)
        self.assertEqual(self.search("看试")["count"], 1)
        self.assertEqual(self.search("人工例句")["count"], 1)
        self.assertNotIn("大词典", json.dumps(self.form("试"), ensure_ascii=False))
        self.assertIn(ANONYMOUS, json.dumps(self.form("试"), ensure_ascii=False))

    def test_local_writing_does_not_disclose_foreign_edition(self):
        edition = self.edition(DICTIONARY, "外区底本")
        self.word(edition, "丙丁", "同域释义：边界～。")
        self.word(self.book, "丙丁", "本地区保留义。")
        self.build()
        edition.scope = Dialect.objects.create(code="foreign-edition", name="合成外区")
        edition.save(update_fields=["scope"])
        self.assertEqual(self.search("边界丙丁")["count"], 0)
        self.assertEqual(self.search("边界")["count"], 0)
        self.assertNotIn("外区底本", json.dumps(self.form("丙丁"), ensure_ascii=False))
        self.assertNotIn("边界丙丁", json.dumps(self.form("丙丁"), ensure_ascii=False))

    def test_inconsistent_body_uses_preserved_source_and_is_not_indexed(self):
        self.build()
        ExampleText.objects.filter(text="再试甲乙。").update(text="尚未确认的改动")
        self.assertEqual(self.search("尚未确认的改动")["count"], 0)
        self.assertNotIn("尚未确认的改动", json.dumps(self.form(), ensure_ascii=False))
        self.assertIn("再试甲乙。", json.dumps(self.form(), ensure_ascii=False))

    def test_non_dictionary_import_does_not_trigger_unsuitable_parser(self):
        from unittest.mock import patch

        from .example_queries import matching_examples
        from .testing import add_test_localities
        from tempfile import TemporaryDirectory
        from pathlib import Path

        add_test_localities()
        other = self.edition("external", "无专用解析规则")
        with TemporaryDirectory() as directory:
            file = Path(directory) / "synthetic.csv"
            file.write_text("id", encoding="utf-8")
            other.edition = "other-batch"
            other.save(update_fields=["edition"])
            with patch(
                "lexicon.management.commands.import_hinghwa_lexicon.EditionImporter"
            ) as mock:
                mock.return_value.run.return_value = (other, {})
                out = StringIO()
                call_command(
                    "import_hinghwa_lexicon",
                    jmch=file,
                    edition=other.edition,
                    apply=True,
                    stdout=out,
                )
                self.assertNotIn("source_examples", json.loads(out.getvalue()))
                other.edition = self.book.edition
                other.save(update_fields=["edition"])
                out = StringIO()
                call_command(
                    "import_hinghwa_lexicon",
                    jmch=file,
                    edition=other.edition,
                    apply=True,
                    stdout=out,
                )
                self.assertEqual(
                    json.loads(out.getvalue())["source_examples"]["occurrences"], 4
                )
