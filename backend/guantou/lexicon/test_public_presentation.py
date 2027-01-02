from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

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

from .models import (
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    SenseRelation,
    SourceRecord,
)
from .parsing import reviewed_sections
from .presentation import public_book_gloss, public_regional_note
from .sources import DICTIONARY, LEGACY


class BookDisplayTests(SimpleTestCase):
    def test_full_numbered_proof_requires_exact_glosses_examples_and_order(self):
        rows = {
            1: SimpleNamespace(status="reviewed", gloss="量词。用于笔。", examples=[]),
            2: SimpleNamespace(status="reviewed", gloss="集体", examples=["一～人。"]),
        }
        text = "量词。①用于笔。。②集体△一～人。"
        self.assertEqual(
            reviewed_sections(text, rows), {1: "量词。①用于笔。。", 2: "集体"}
        )
        for stale in (
            text.replace("一～人", "一～车"),
            text.replace("②", "③"),
            text.replace("②", "①②"),
            "长约①0米宽约②米。",
            "量词。①用于笔。。②集体△",
        ):
            self.assertEqual(reviewed_sections(stale, rows), {})
        self.assertEqual(reviewed_sections(text, {1: rows[1]}), {})

    def test_checked_sections_refuse_ascii_colon_in_reviewed_heading(self):
        rows = {
            1: SimpleNamespace(status="reviewed", gloss="玩具", examples=["纸～"]),
            2: SimpleNamespace(status="reviewed", gloss="车架。", examples=[]),
        }
        self.assertEqual(
            reviewed_sections("①玩具：纸～②车架。", rows), {1: "玩具", 2: "车架。"}
        )
        self.assertEqual(reviewed_sections("①玩具:纸～②车架。", rows), {})
        # Even if an earlier import had put the example in the edited gloss,
        # an unsupported separator cannot certify it as a source excerpt.
        rows[1].gloss = "玩具:纸～"
        rows[1].examples = []
        self.assertEqual(reviewed_sections("①玩具:纸～②车架。", rows), {})

    def test_presentation_preserves_prose_and_plain_numbers(self):
        ordinary = "《玉篇》成书于543年。第246页有两说；表格 A4 保留3个例字。"
        self.assertEqual(public_book_gloss(ordinary, archived=True), ordinary)
        authored = "这句话含有 hɒ55 写法，作者在正文解释。"
        self.assertEqual(public_book_gloss(authored), authored)
        self.assertEqual(
            public_book_gloss("头疼：我有人～。○另见【头疼】tʰau13。", archived=True),
            "头疼：我有人～。",
        )
        self.assertEqual(
            public_book_gloss("“平～”读如ba2 tüo3。", archived=True),
            "“平～”读音见原文。",
        )
        self.assertEqual(
            public_book_gloss(
                "曲谱的‘尺tse533、工kɒŋ533、六liu533’三个音。", archived=True
            ),
            "曲谱的‘尺、工、六’三个音。",
        )

    def test_regional_note_retains_usage_and_has_no_raw_spelling_or_old_label(self):
        self.assertEqual(
            public_regional_note("仙游游洋一带有此说法。《玉篇》：“齿露也。”"),
            "游洋一带有此说法。《玉篇》：“齿露也。”",
        )
        self.assertEqual(
            public_regional_note("▲〔仙〕也念ɑ21bênɡ55nɡui453。"),
            "仙游另有读音，见原文。",
        )
        self.assertEqual(
            public_regional_note("莆田也念dệ21nɡ533，游洋则念bi21nnɡ13。"),
            "莆田另有读音，见原文，游洋另有读音，见原文。",
        )
        self.assertEqual(
            public_regional_note("仙游也念lik1dnɡ533。"),
            "仙游另有读音，见原文。",
        )


class PublicBookPresentationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.station = Dialect.objects.get(code="莆仙", parent__code="闽")
        cls.dictionary = DictionaryEdition.objects.create(
            source=DICTIONARY,
            edition="sample",
            title="莆仙方言大词典（校对版）",
            scope=cls.station,
            public=True,
        )
        cls.archive = DictionaryEdition.objects.create(
            source=LEGACY,
            edition="sample",
            title="兴化语记旧词条",
            scope=cls.station,
            public=True,
        )
        cls.archive_gloss = "烧香。○另见上方【点火】[tiaŋ21ŋuai453]。"
        cls.legacy_sense, cls.legacy_record = cls.make_sense(
            "点火",
            cls.archive_gloss,
            cls.archive,
            cls.archive_gloss,
        )
        cls.main_sense, cls.main_record = cls.make_sense(
            "鸦片鬼",
            "对鸦片成瘾者的鄙称。",
            cls.dictionary,
            "对鸦片成瘾者的鄙称。‖▲〔仙〕也念ɑ21bênɡ55nɡui453。",
        )
        cls.concept = Concept.objects.create(
            code="sample-opium", label="对鸦片成瘾者的鄙称"
        )
        cls.alt_concept = Concept.objects.create(code="sample-incense", label="烧香")
        for sense, concept in (
            (cls.main_sense, cls.concept),
            (cls.legacy_sense, cls.alt_concept),
        ):
            ConceptProfile.objects.create(
                concept=concept, scope=cls.station, public=True
            )
            EntrySenseConcept.objects.create(concept=concept, sense=sense)
        relation = SenseRelation.objects.create(
            source=cls.main_sense,
            target=cls.legacy_sense,
            status="published",
            origin="dictionary",
            kind="same_meaning",
        )
        relation.evidence.add(cls.main_record, cls.legacy_record)
        edge = ConceptRelation.objects.create(
            source=cls.concept,
            target=cls.alt_concept,
            status="published",
            origin="editor",
            kind="related",
            note="来源核对 · hhs-example · tiaŋ21",
        )
        edge.evidence.add(cls.main_record)

    @classmethod
    def make_sense(cls, word, gloss, edition, original):
        entry = Entry.objects.create(
            usage_dialect=cls.station,
            summary=gloss,
            visibility=True,
            status=Entry.Status.REVIEWED,
        )
        writing = WritingForm.objects.create(text=word)
        EntryWriting.objects.create(
            entry=entry,
            writing=writing,
            status="reviewed",
            relation_type="primary",
        )
        sense = EntrySense.objects.create(
            entry=entry,
            gloss=gloss,
            status=EntrySense.Status.REVIEWED,
        )
        source = SourceRecord.objects.create(
            edition=edition,
            entry=entry,
            owns_entry=edition.source != LEGACY,
            source_key=word,
            locator="PDF 第 13 页 · 点火 · tiaŋ21",
            kind=SourceRecord.Kind.ENTRY,
            headword=word,
            raw={},
            evidence=EvidenceRecord.objects.create(
                source_type="book", original_gloss=original
            ),
        )
        return sense, source

    def get(self, path, params=None):
        response = self.client.get(path, params or {}, HTTP_X_BOX_STATION="pxm")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_archived_examples_stop_at_the_next_reviewed_heading(self):
        text = "①玩具：纸～（手工做的玩具）②车架。"
        first, record = self.make_sense("样件", "玩具", self.archive, text)
        first.entry.summary = text
        first.entry.save()
        first.examples = ["纸～（手工做的玩具）"]
        first.save()
        second = EntrySense.objects.create(
            entry=first.entry, sense_number=2, gloss="车架。", status="reviewed"
        )

        def reader(**params):
            return self.get("/lexicon/reader/", {"entry_id": first.entry_id, **params})

        page = reader()
        self.assertEqual(page["definition"]["text"], text)
        self.assertEqual(len(page["senses"]), 2)
        one, two = page["senses"]
        self.assertEqual(len(one["examples"]), 1)
        self.assertEqual(one["examples"][0]["text"], "纸样件")
        self.assertEqual(one["examples"][0]["translation"], "手工做的玩具")
        self.assertEqual(two["examples"], [])
        self.assertEqual(two["sources"][0]["source_sense_number"], 2)
        self.assertEqual(reader(sense_ids=str(first.pk))["senses"], [one])
        second.status = "draft"
        second.save()
        self.assertEqual(reader(sense_ids=str(first.pk))["senses"][0]["sources"], [])
        second.status = "reviewed"
        second.examples = ["未见于原文"]
        second.save()
        self.assertEqual(reader()["senses"][0]["sources"], [])
        self.archive.public = False
        self.archive.save()
        self.assertEqual(reader()["senses"][0]["sources"], [])
        record.refresh_from_db()
        self.assertEqual(record.evidence.original_gloss, text)

    def test_ascii_colon_archive_remains_unattached_in_the_reader(self):
        text = "①玩具:纸～②车架。"
        first, record = self.make_sense("试样", "玩具", self.archive, text)
        first.entry.summary = text
        first.entry.save()
        first.examples = ["纸～"]
        first.save()
        second = EntrySense.objects.create(
            entry=first.entry, sense_number=2, gloss="车架。", status="reviewed"
        )
        for sense in (first, second):
            page = self.get(
                "/lexicon/reader/",
                {"entry_id": first.entry_id, "sense_ids": str(sense.pk)},
            )
            self.assertEqual(page["senses"][0]["gloss"]["text"], sense.gloss)
            self.assertEqual(page["senses"][0]["sources"], [])
        # The original stays on the entry's whole source, not on either sense.
        whole = self.get("/lexicon/reader/", {"entry_id": first.entry_id})
        self.assertEqual(whole["sources"][0]["original_text"], text)
        self.assertEqual(record.evidence.original_gloss, text)

    def test_checked_archived_list_keeps_translation_with_its_own_example(self):
        for delimiter in ("△", "｜"):
            with self.subTest(delimiter=delimiter):
                word = "试件" if delimiter == "△" else "另件"
                stored = f"纸～{delimiter}木～（木制玩具）"
                text = f"①玩具：{stored}②支架。"
                first, _ = self.make_sense(word, "玩具", self.archive, text)
                first.entry.summary = text
                first.entry.save()
                first.examples = [stored]
                first.save()
                EntrySense.objects.create(
                    entry=first.entry, sense_number=2, gloss="支架。", status="reviewed"
                )
                page = self.get("/lexicon/reader/", {"entry_id": first.entry_id})
                examples = page["senses"][0]["examples"]
                self.assertEqual(
                    [(item["text"], item["translation"]) for item in examples],
                    [("纸" + word, None), ("木" + word, "木制玩具")],
                )
                self.assertTrue(
                    all(item["source_sense_number"] == 1 for item in examples)
                )
                self.assertEqual(page["senses"][1]["examples"], [])

    def test_expressions_relations_recommendations_and_default_citation_metadata(self):
        source = self.get(f"/concepts/{self.concept.pk}/expressions/")["results"][0][
            "sources"
        ][0]
        self.assertEqual(source["regional_note"], "仙游另有读音，见原文。")
        self.assertEqual(source["source"]["title"], "莆仙方言大词典")
        self.assertEqual(source["locator"], "第13页")
        expression = self.get(f"/concepts/{self.alt_concept.pk}/expressions/")[
            "results"
        ][0]
        self.assertEqual(expression["gloss"], "烧香。")
        self.assertEqual(expression["original_gloss"], self.archive_gloss)
        relations = self.get(f"/entries/{self.main_sense.entry_id}/relations/")
        self.assertEqual(relations["results"][0]["expression"]["gloss"], "烧香。")
        self.assertEqual(
            relations["results"][0]["expression"]["original_gloss"], self.archive_gloss
        )
        recommendations = self.get(f"/concepts/{self.concept.pk}/recommendations/")
        self.assertEqual(recommendations["results"][0]["note"], "")

    def test_reader_tokens_and_popover_summaries_display_sanitized_excerpt(self):
        reader = self.get("/lexicon/reader/", {"entry_id": self.legacy_sense.entry_id})
        self.assertEqual(reader["definition"]["text"], "烧香。")
        self.assertEqual(reader["senses"][0]["gloss"]["text"], "烧香。")
        self.assertEqual(reader["sources"][0]["original_text"], self.archive_gloss)

        other_sense, _ = self.make_sense(
            "引例", "可指点火。", self.dictionary, "可指点火。"
        )
        reader = self.get("/lexicon/reader/", {"entry_id": other_sense.entry_id})
        targets = [
            target
            for token in reader["senses"][0]["gloss"]["tokens"]
            for target in token["entries"]
        ]
        self.assertEqual(
            [(item["writing"], item["summary"]) for item in targets],
            [("点火", "烧香。")],
        )

    def test_human_edited_text_without_matching_book_is_preserved(self):
        edited = "本地补述：与词典原条无关，录音编号a21。"
        EntrySense.objects.filter(pk=self.legacy_sense.pk).update(gloss=edited)
        result = self.get("/lexicon/reader/", {"entry_id": self.legacy_sense.entry_id})
        self.assertEqual(result["senses"][0]["gloss"]["text"], edited)
        self.assertEqual(result["sources"][0]["original_text"], self.archive_gloss)
