from django.test import TestCase

from lexicon.models import ConceptAlias, ConceptProfile, DictionaryEdition, SourceRecord
from lexicon.sources import LEGACY

from .models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    WritingForm,
)


class EntrySearchModesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pxm = Dialect.objects.get(code="莆仙")
        cls.putian = Dialect.objects.get(code="莆田", parent=cls.pxm)
        cls.xianyou = Dialect.objects.get(code="仙游", parent=cls.pxm)
        cls.foreign = Dialect.objects.create(
            code="search-mode-foreign", name="异地方言"
        )
        cls.exact = cls.add_entry("忽", "轻轻一下", cls.putian)
        cls.partial = cls.add_entry("忽忽", "很快", cls.putian)
        cls.meaning = cls.add_entry("一下", "忽然", cls.xianyou)
        cls.hidden = cls.add_entry("忽", "隐藏词义", cls.putian, visible=False)
        cls.outside = cls.add_entry("忽", "异地用法", cls.foreign)
        cls.private_topic = cls.add_entry("专区", "少见写法", cls.putian)

        cls.label = Concept.objects.create(code="search-short-time", label="迅速")
        ConceptProfile.objects.create(concept=cls.label, scope=cls.pxm, public=True)
        ConceptAlias.objects.create(concept=cls.label, label="刹那", public=True)
        ConceptAlias.objects.create(
            concept=cls.label, label="尚未公布别名", public=False
        )
        for entry in (cls.partial, cls.meaning):
            EntrySenseConcept.objects.create(
                concept=cls.label, sense=entry.senses.get()
            )
        withheld = Concept.objects.create(code="search-withheld", label="隐私概念")
        ConceptProfile.objects.create(concept=withheld, scope=cls.pxm, public=False)
        EntrySenseConcept.objects.create(
            concept=withheld, sense=cls.private_topic.senses.get()
        )

    @classmethod
    def add_entry(cls, writing, gloss, scope, *, visible=True):
        entry = Entry.objects.create(
            visibility=visible,
            usage_dialect=scope,
            status=Entry.Status.REVIEWED,
            summary=gloss,
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text=writing),
            relation_type=EntryWriting.RelationType.PRIMARY,
        )
        EntrySense.objects.create(
            entry=entry, gloss=gloss, status=EntrySense.Status.REVIEWED
        )
        return entry

    def search(self, text, **params):
        response = self.client.get(
            "/entries/", {"q": text, **params}, HTTP_X_BOX_STATION="pxm"
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_literal_exact_precedes_recent_partial_and_does_not_match_gloss(self):
        data = self.search("忽", mode="literal")
        self.assertEqual(
            [item["id"] for item in data["results"]], [self.exact.pk, self.partial.pk]
        )
        data = self.search("忽")
        self.assertEqual(data["results"][0]["id"], self.exact.pk)
        self.assertEqual(
            {item["id"] for item in data["results"]},
            {self.exact.pk, self.partial.pk, self.meaning.pk},
        )
        newest = self.search("忽", mode="literal", ordering="-id")
        self.assertEqual(newest["results"][0]["id"], self.partial.pk)

    def test_writing_index_flag_matches_public_forms_for_each_search_hit(self):
        draft = self.add_entry("忽", "待整理但可查", self.putian)
        draft.senses.update(status=EntrySense.Status.DRAFT)
        archived = self.add_entry("忽", "旧站原释义", self.xianyou)
        archived.senses.update(status=EntrySense.Status.DRAFT)
        edition = DictionaryEdition.objects.create(
            source=LEGACY,
            title="旧站快照",
            edition="index-test",
            scope=self.pxm,
            public=True,
        )
        SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            kind=SourceRecord.Kind.ENTRY,
            headword="忽",
            raw={},
            entry=archived,
            evidence=EvidenceRecord.objects.create(
                source_type="book",
                original_gloss=archived.summary,
            ),
            owns_entry=False,
        )
        results = self.search("忽", mode="literal", include_writing_index=1)["results"]
        self.assertEqual(
            {row["id"]: row["in_writing_index"] for row in results},
            {
                self.exact.pk: True,
                self.partial.pk: True,
                draft.pk: False,
                archived.pk: True,
            },
        )
        forms = self.client.get(
            "/lexicon/forms/", {"writing": "忽"}, HTTP_X_BOX_STATION="pxm"
        )
        self.assertEqual(forms.status_code, 200)
        self.assertEqual(
            {row["entry_id"] for row in forms.json()["results"]},
            {self.exact.pk, archived.pk},
        )

        def indexed_detail(entry):
            return self.client.get(
                f"/entries/{entry.pk}/",
                {"include_writing_index": 1},
                HTTP_X_BOX_STATION="pxm",
            ).json()["in_writing_index"]

        self.assertTrue(indexed_detail(archived))
        self.assertFalse(indexed_detail(draft))
        self.assertNotIn(
            "in_writing_index", self.client.get(f"/entries/{archived.pk}/").json()
        )
        edition.public = False
        edition.save(update_fields=["public"])
        self.assertFalse(indexed_detail(archived))
        results = self.search("忽", mode="literal", include_writing_index=1)["results"]
        self.assertFalse(
            next(row for row in results if row["id"] == archived.pk)["in_writing_index"]
        )
        self.assertNotIn(
            "in_writing_index", self.search("忽", mode="literal")["results"][0]
        )

    def test_unit_suggestion_preserves_hits_scope_and_public_aliases(self):
        unit = Concept.objects.create(
            code="duration", label="天（时长）", external_refs={"quantity_unit": "天"}
        )
        ConceptProfile.objects.create(concept=unit, scope=self.pxm, public=True)
        alias = ConceptAlias.objects.create(concept=unit, label="天", public=True)
        EntrySenseConcept.objects.create(concept=unit, sense=self.exact.senses.get())
        ConceptAlias.objects.create(concept=self.label, label="天", public=True)

        # A general search may already have fuzzy matches. Unit suggestions
        # must not change that set or its order, even for ambiguous numbers.
        def hints(text, *, expected=None, **filters):
            baseline = self.search(text, **filters)
            data = self.search(text, include_concepts=1, **filters)
            self.assertEqual(data["count"], baseline["count"])
            self.assertEqual(
                [row["id"] for row in data["results"]],
                [row["id"] for row in baseline["results"]],
            )
            if expected is not None:
                self.assertEqual(data["count"], expected)
            return [row["id"] for row in data["concepts"]]

        for term in ("四天", "五天", "六天", "七天"):
            self.assertEqual(hints(term, expected=0), [unit.id])
        for term in ("7 天", "二十一天"):
            self.assertEqual(hints(term), [unit.id])
        for term in ("一两天", "星期天", "第七天", "半天", "七月七日", "七天内"):
            self.assertEqual(hints(term), [])
        self.assertEqual(hints("六天", dialect_id=self.xianyou.pk), [])
        self.assertEqual(hints("六天", has_recording="true"), [])
        ConceptAlias.objects.create(concept=self.label, label="七天", public=True)
        self.assertEqual(hints("七天", expected=2), [self.label.pk, unit.pk])
        alias.public = False
        alias.save(update_fields=["public"])
        self.assertEqual(hints("六天"), [])

    def test_quantity_unit_respects_full_page_and_deduplicates_dual_matches(self):
        def candidate(code, label, **fields):
            concept = Concept.objects.create(code=code, label=label, **fields)
            ConceptProfile.objects.create(concept=concept, scope=self.pxm, public=True)
            EntrySenseConcept.objects.create(
                concept=concept, sense=self.exact.senses.get()
            )
            return concept

        unit = candidate("early-unit", "A单位", external_refs={"quantity_unit": "天"})
        ConceptAlias.objects.create(concept=unit, label="天", public=True)
        # All six full-query hits sort after the unit by label. Without the
        # complete-phrase priority, the six-result hint list loses the last.
        full = []
        for i in range(6):
            concept = candidate(f"full-duration-{i}", f"B时长{i}")
            ConceptAlias.objects.create(concept=concept, label="七天", public=True)
            full.append(concept.pk)

        def page(number):
            result = self.client.get(
                "/lexicon/concepts/",
                {"q": "七天", "page_size": 6, "page": number},
                HTTP_X_BOX_STATION="pxm",
            )
            self.assertEqual(result.status_code, 200)
            return result.json()

        def first_hints():
            return [
                row["id"] for row in self.search("七天", include_concepts=1)["concepts"]
            ]

        first, second = page(1), page(2)
        self.assertEqual(first["count"], 7)
        self.assertEqual([row["id"] for row in first["results"]], full)
        self.assertEqual([row["id"] for row in second["results"]], [unit.pk])
        self.assertEqual(first_hints(), full)

        # One candidate now matches both the full phrase and the unit alias.
        # It occupies its full-match rank exactly once across both pages.
        ConceptAlias.objects.create(concept=unit, label="七天", public=True)
        first, second = page(1), page(2)
        self.assertEqual(first["count"], 7)
        combined = [row["id"] for row in first["results"] + second["results"]]
        self.assertEqual(combined, [unit.pk] + full)
        self.assertEqual(first_hints(), combined[:6])

    def test_concepts_match_public_aliases_and_follow_requested_dialect(self):
        data = self.search(
            "刹那", mode="concept", include_concepts=1, dialect_id=self.putian.pk
        )
        self.assertEqual([item["id"] for item in data["results"]], [self.partial.pk])
        self.assertEqual([item["id"] for item in data["concepts"]], [self.label.pk])
        self.assertEqual(self.search("尚未公布别名", mode="concept")["count"], 0)
        self.assertEqual(self.search("隐私概念", mode="concept")["count"], 0)
        empty = self.search(
            "刹那", mode="concept", include_concepts=1, dialect_id=self.foreign.pk
        )
        self.assertEqual(empty["concepts"], [])
        no_current_form = self.search(
            "刹那", mode="concept", include_concepts=1, writing="未载词形"
        )
        self.assertEqual(no_current_form["concepts"], [])
        no_recording = self.search(
            "刹那", mode="concept", include_concepts=1, has_recording="true"
        )
        self.assertEqual(no_recording["concepts"], [])

        Entry.objects.filter(pk__in=[self.partial.pk, self.meaning.pk]).update(
            visibility=False
        )
        hidden = self.search("刹那", mode="concept", include_concepts=1)
        self.assertEqual(hidden["count"], 0)
        self.assertEqual(hidden["concepts"], [])

    def test_sound_search_keeps_keyword_and_advanced_constraints_on_one_reading(self):
        PronunciationVariant.objects.create(
            entry=self.exact,
            dialect=self.putian,
            ipa="xu21",
            base_romanization="hu2",
            surface_romanization="hu5",
        )
        PronunciationVariant.objects.create(
            entry=self.partial,
            dialect=self.putian,
            ipa="xu21",
            base_romanization="hu1",
        )
        PronunciationVariant.objects.create(
            entry=self.partial,
            dialect=self.xianyou,
            ipa="xoi21",
            base_romanization="hu2",
            surface_romanization="hu5",
        )
        PronunciationVariant.objects.create(
            entry=self.meaning,
            dialect=self.putian,
            ipa="xu21",
            base_romanization="hu2",
            status=PronunciationVariant.Status.REJECTED,
        )
        data = self.search(
            "hu5", mode="sound", ipa="xu", romanization="hu", dialect_id=self.putian.pk
        )
        self.assertEqual([item["id"] for item in data["results"]], [self.exact.pk])
        data = self.search("hu2", mode="sound", dialect_id=self.xianyou.pk)
        self.assertEqual([item["id"] for item in data["results"]], [self.partial.pk])
        data = self.search("xu", mode="sound", dialect_id=self.putian.pk)
        self.assertEqual(
            {item["id"] for item in data["results"]}, {self.exact.pk, self.partial.pk}
        )

    def test_examples_search_chinese_strings_and_structured_translation(self):
        sense = self.exact.senses.get()
        sense.examples = [
            "着灯望月",
            {"text": "眠起来", "translation": "天亮的时候"},
            {"type": "不该被当作释义"},
        ]
        sense.save(update_fields=["examples"])
        for text in ("灯望", "天亮", "眠起来"):
            with self.subTest(text=text):
                self.assertEqual(
                    [
                        item["id"]
                        for item in self.search(text, mode="example")["results"]
                    ],
                    [self.exact.pk],
                )
        self.assertEqual(self.search("当作释义", mode="example")["count"], 0)
        self.assertEqual(self.search("忽然", mode="example")["count"], 0)
        self.assertEqual(self.search("%", mode="example")["count"], 0)

    def test_private_source_does_not_add_a_match(self):
        edition = DictionaryEdition.objects.create(
            source="private-test",
            title="待审来源",
            edition="private",
            scope=self.pxm,
        )
        evidence = EvidenceRecord.objects.create(
            source_type="book", original_gloss="隐藏证据提及"
        )
        SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            locator="第 1 页",
            kind=SourceRecord.Kind.ENTRY,
            headword="忽",
            raw={},
            entry=self.exact,
            evidence=evidence,
            owns_entry=False,
        )
        EvidenceLink.objects.create(evidence=evidence, entry=self.exact)
        self.assertEqual(self.search("隐藏证据提及")["count"], 0)
        self.assertEqual(
            self.client.get("/entries/", {"mode": "missing"}).status_code, 400
        )

    def test_foreign_source_text_cannot_match_a_local_entry(self):
        edition = DictionaryEdition.objects.create(
            source="away",
            title="外地方志",
            edition="away",
            scope=self.foreign,
            public=True,
        )
        evidence = EvidenceRecord.objects.create(
            source_type="book", original_gloss="外地方志内容"
        )
        SourceRecord.objects.create(
            edition=edition,
            source_key="1",
            locator="页码 1",
            kind=SourceRecord.Kind.ENTRY,
            headword="忽",
            raw={},
            entry=self.outside,
            evidence=evidence,
        )
        EvidenceLink.objects.create(entry=self.exact, evidence=evidence)
        self.assertEqual(self.search("外地方志内容")["count"], 0)
        self.assertEqual(
            self.client.get("/entries/", {"q": "外地方志内容"}).json()["count"], 1
        )

    def test_evidence_keyword_follows_live_recording_visibility_and_station(self):
        recording = Recording.objects.create(
            usage_dialect=self.putian,
            visibility=True,
            status=Recording.Status.PUBLISHED,
        )
        RecordingEntryLink.objects.create(
            entry=self.exact,
            recording=recording,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        evidence = EvidenceRecord.objects.create(
            source_type="book", original_gloss="录音书证的专用例词"
        )
        EvidenceLink.objects.create(evidence=evidence, entry=self.exact)
        EvidenceLink.objects.create(evidence=evidence, recording=recording)

        self.assertEqual(self.search("专用例词")["count"], 1)
        Recording.objects.filter(pk=recording.pk).update(visibility=False)
        self.assertEqual(self.search("专用例词")["count"], 0)
        Recording.objects.filter(pk=recording.pk).update(
            visibility=True, usage_dialect=self.foreign
        )
        self.assertEqual(self.search("专用例词")["count"], 0)
        Recording.objects.filter(pk=recording.pk).update(usage_dialect=self.putian)
        self.assertEqual(self.search("专用例词")["count"], 1)

    def test_original_scheme_and_cross_accent_matches_are_distinct_and_ranked(self):
        original = self.add_entry("原录", "原读例词", self.putian)
        agreement = self.add_entry("方案", "方案例词", self.putian)
        untoned = self.add_entry("无调", "另一声调", self.putian)
        other_accent = self.add_entry("异腔", "另一口音", self.putian)
        partial = self.add_entry("不同串", "字串边界", self.putian)
        examples = [
            (original, "bue5", "bue5", "bue", "buai"),
            (agreement, "po5", "bue5", "bue", "buai"),
            (untoned, "be2", "bue2", "bue", "buai"),
            (other_accent, "buai5", "buai5", "buai", "be|bue|bə"),
            (partial, "bɑi5", "bai5", "bai", "abue|bueh|be"),
        ]
        expected_variants = {}
        for entry, source, planned, flat, alternates in examples:
            variant = PronunciationVariant.objects.create(
                entry=entry,
                dialect=self.putian,
                base_romanization=source,
                plan_romanization=planned,
                plan_search=flat,
                plan_alternates=alternates,
            )
            expected_variants[entry.pk] = variant.pk
        for mode in ("all", "sound"):
            results = self.search("bue5", mode=mode)["results"]
            self.assertEqual(
                [(row["id"], row["reading_match"]["kind"]) for row in results],
                [
                    (original.pk, "original"),
                    (agreement.pk, "plan"),
                    (untoned.pk, "untoned"),
                    (other_accent.pk, "cross_accent"),
                ],
            )
            self.assertEqual(
                [row["reading_match"]["variant_id"] for row in results],
                [expected_variants[row["id"]] for row in results],
            )
            self.assertEqual(results[-1]["reading_match"]["base_romanization"], "buai5")
            self.assertEqual(results[1]["reading_match"]["base_romanization"], "po5")
            self.assertEqual(results[1]["reading_match"]["plan_romanization"], "bue5")
        reverse = self.search("buai5", mode="sound")["results"]
        self.assertEqual(reverse[0]["id"], other_accent.pk)
        self.assertEqual(reverse[0]["reading_match"]["kind"], "original")
        self.assertEqual(
            next(
                row["reading_match"]["kind"]
                for row in reverse
                if row["id"] == original.pk
            ),
            "cross_accent",
        )
        self.assertEqual(self.search("bue?", mode="sound")["count"], 0)

    def test_a_more_precise_match_supersedes_accent_fallback_only_in_scope(self):
        original = PronunciationVariant.objects.create(
            entry=self.exact,
            dialect=self.xianyou,
            base_romanization="bue5",
            plan_romanization="bue5",
            plan_search="bue",
        )
        cross = PronunciationVariant.objects.create(
            entry=self.exact,
            dialect=self.putian,
            ipa="pua5",
            base_romanization="buai5",
            plan_romanization="buai5",
            plan_search="buai",
            plan_alternates="bue",
        )
        rejected = PronunciationVariant.objects.create(
            entry=self.exact,
            dialect=self.putian,
            base_romanization="bue5",
            status=PronunciationVariant.Status.REJECTED,
        )
        qualified = self.search("bue", mode="sound")["results"][0]["reading_match"]
        self.assertEqual(
            (qualified["kind"], qualified["variant_id"]), ("original", original.pk)
        )
        region = self.search("bue", mode="sound", dialect_id=self.putian.pk)["results"][
            0
        ]
        self.assertEqual(region["reading_match"]["kind"], "cross_accent")
        self.assertEqual(region["reading_match"]["variant_id"], cross.pk)
        self.assertNotEqual(region["reading_match"]["variant_id"], rejected.pk)
        self.assertEqual(
            self.search("bue", mode="sound", dialect_id=self.foreign.pk)["count"], 0
        )
        self.assertEqual(
            self.search("", ipa="pua", romanization="bue", dialect_id=self.putian.pk)[
                "results"
            ][0]["reading_match"]["variant_id"],
            cross.pk,
        )
        self.assertEqual(
            self.search("", ipa="pua", romanization="bue", dialect_id=self.xianyou.pk)[
                "count"
            ],
            0,
        )
        self.assertEqual(
            self.search("bue", mode="sound", sound_scope="cross_accent")["count"], 0
        )
        matched = self.search(
            "bue", mode="sound", sound_scope="cross_accent", dialect_id=self.putian.pk
        )["results"]
        self.assertEqual(
            [row["reading_match"]["variant_id"] for row in matched], [cross.pk]
        )
        self.assertEqual(
            self.search(
                "bue",
                mode="sound",
                sound_scope="cross_accent",
                dialect_id=self.foreign.pk,
            )["count"],
            0,
        )

    def test_cross_accent_scope_brings_later_results_to_the_first_page(self):
        original = self.add_entry("本音", "直查", self.putian)
        alternate = self.add_entry("口音", "另查", self.putian)
        direct_plan = self.add_entry("按方案", "同音", self.putian)
        PronunciationVariant.objects.create(
            entry=original, dialect=self.putian, base_romanization="buai5"
        )
        PronunciationVariant.objects.create(
            entry=direct_plan,
            dialect=self.putian,
            base_romanization="pua5",
            plan_romanization="buai5",
            plan_search="buai",
            plan_alternates="bue|buai",  # An exact scheme match wins even if indexed as an alternate.
        )
        candidates = {}
        for entry, dialect in (
            (alternate, self.putian),
            (self.hidden, self.putian),
            (self.outside, self.foreign),
        ):
            candidates[entry.pk] = PronunciationVariant.objects.create(
                entry=entry,
                dialect=dialect,
                ipa="pue21",
                base_romanization="bue5",
                plan_romanization="bue5",
                plan_search="bue",
                plan_alternates="buai|buoi",
            )
        default = self.search("buai", mode="sound", page_size=1)
        self.assertEqual(default["count"], 3)
        self.assertEqual([row["id"] for row in default["results"]], [original.pk])
        cross = self.search(
            "buai", mode="sound", sound_scope="cross_accent", page_size=1
        )
        self.assertEqual(cross["count"], 1)
        self.assertIsNone(cross["next"])
        self.assertEqual([row["id"] for row in cross["results"]], [alternate.pk])
        match = cross["results"][0]["reading_match"]
        self.assertEqual(match["kind"], "cross_accent")
        self.assertEqual(match["variant_id"], candidates[alternate.pk].pk)
        self.assertEqual(match["plan_romanization"], "bue5")
        self.assertEqual(
            self.search("buai", mode="sound", sound_scope="all"),
            self.search("buai", mode="sound"),
        )
        for params in (
            {"mode": "literal", "sound_scope": "cross_accent"},
            {"mode": "sound", "sound_scope": "unknown"},
        ):
            with self.subTest(params=params):
                response = self.client.get("/entries/", {"q": "buai", **params})
                self.assertEqual(response.status_code, 400)

    def test_exact_written_spelling_has_no_cross_accent_label(self):
        word = self.add_entry("bue", "拼音表记", self.putian)
        PronunciationVariant.objects.create(
            entry=word,
            dialect=self.putian,
            base_romanization="buai5",
            plan_romanization="buai5",
            plan_search="buai",
            plan_alternates="bue",
        )
        self.assertNotIn("reading_match", self.search("bue", mode="all")["results"][0])
        self.assertEqual(
            self.search("bue", mode="sound")["results"][0]["reading_match"]["kind"],
            "cross_accent",
        )

    def test_toned_plan_accepts_joined_and_spaced_spelling(self):
        variant = PronunciationVariant.objects.create(
            entry=self.exact,
            dialect=self.putian,
            base_romanization="pua5 lie2",
            plan_romanization="bue5 lai2",
            plan_search="buelai",
        )
        for query in ("bue5 lai2", "BUE5LAI2"):
            with self.subTest(query=query):
                match = self.search(query, mode="sound")["results"][0]["reading_match"]
                self.assertEqual(
                    (match["variant_id"], match["kind"]), (variant.pk, "plan")
                )
                self.assertEqual(match["plan_romanization"], "bue5 lai2")

    def test_versioned_reading_never_exposes_raw_spelling_as_public_match(self):
        variant = PronunciationVariant.objects.create(
            entry=self.exact,
            dialect=self.putian,
            ipa="pua533",
            base_romanization="buai533",
            surface_romanization="buai21",
            plan_romanization="bue5",
            plan_search="bue",
            plan_version="test-plan-v1",
        )
        payload = self.search("buai533", mode="sound")["results"][0]["reading_match"]
        self.assertEqual(payload["kind"], "original")
        self.assertEqual(payload["plan_version"], "test-plan-v1")
        self.assertEqual(payload["plan_romanization"], "bue5")
        self.assertEqual(payload["ipa"], "pua533")
        self.assertNotIn("base_romanization", payload)
        self.assertNotIn("surface_romanization", payload)
        for invalid in ("a533", ""):
            PronunciationVariant.objects.filter(pk=variant.pk).update(
                plan_romanization=invalid
            )
            payload = self.search("buai533", mode="sound")["results"][0][
                "reading_match"
            ]
            self.assertEqual(payload["plan_romanization"], "")
            self.assertEqual(payload["plan_version"], "test-plan-v1")

    def test_direct_meaning_precedes_mentions_across_pages_and_respects_ordering(self):
        recent = self.add_entry("别的写法", "指迅速出现后立即消失。", self.putian)
        direct = self.add_entry("同样意思", "迅速。△实际例句", self.xianyou)
        mention = self.add_entry("新记录", "来得很迅速。", self.putian)
        result = self.search("迅速", page_size=3)
        self.assertEqual(result["count"], 5)
        self.assertSetEqual(
            {item["id"] for item in result["results"]},
            {self.partial.pk, self.meaning.pk, direct.pk},
        )
        second = self.search("迅速", page_size=3, page=2)
        self.assertSetEqual(
            {item["id"] for item in second["results"]},
            {recent.pk, mention.pk},
        )
        newest = self.search("迅速", page_size=1, ordering="-id")
        self.assertEqual(newest["results"][0]["id"], mention.pk)
        exact = self.add_entry("迅速", "手脚快", self.xianyou)
        self.assertEqual(self.search("迅速", page_size=1)["results"][0]["id"], exact.pk)
