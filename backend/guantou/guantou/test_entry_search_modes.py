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
        untoned_peer = self.add_entry("同音异调", "对比排序", self.putian)
        PronunciationVariant.objects.create(
            entry=untoned_peer,
            dialect=self.putian,
            base_romanization="pua1 lie2",
            plan_romanization="bue1 lai2",
            plan_search="buelai",
        )
        for query in (
            "bue5 lai2",
            "BUE5LAI2",
            "bue5-lai2",
            "BUE5-LAI2",
            "bue5'lai2",
            "bue5’lai2",
            "bue5·lai2",
            "bue5.lai2",
        ):
            with self.subTest(query=query):
                results = self.search(query, mode="sound")["results"]
                self.assertEqual(
                    [(row["id"], row["reading_match"]["kind"]) for row in results],
                    [(self.exact.pk, "plan"), (untoned_peer.pk, "untoned")],
                )
                match = results[0]["reading_match"]
                self.assertEqual(match["variant_id"], variant.pk)
                self.assertEqual(match["plan_romanization"], "bue5 lai2")

    def test_plain_plan_still_matches_unnumbered_and_tone_fallback(self):
        for entry, point, plan, flat in (
            (self.exact, self.putian, "LORNG·BA", ""),
            (self.partial, self.putian, "lorng2 ba5", "lorngba"),
            (self.outside, self.foreign, "lorng2 ba5", "lorngba"),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=point,
                base_romanization="fixture",
                plan_romanization=plan,
                plan_search=flat,
                status="reviewed",
            )
        for value in ("lorngba", "lorng ba", "LORNG-BA"):
            with self.subTest(value=value):
                rows = self.search(value, mode="sound")["results"]
                self.assertEqual(
                    [(row["id"], row["reading_match"]["kind"]) for row in rows],
                    [(self.exact.pk, "plan"), (self.partial.pk, "untoned")],
                )
        rows = self.search("lorng2 ba5", mode="sound")["results"]
        self.assertEqual([row["id"] for row in rows], [self.partial.pk, self.exact.pk])
        self.assertEqual(rows[0]["reading_match"]["kind"], "plan")
        self.assertNotIn("reading_match", rows[1])
        self.assertEqual(rows[1]["match_info"]["kind"], "untoned_fallback")

    def test_buc_alternates_match_only_whole_puxian_keys(self):
        for entry, point, keys in (
            (self.exact, self.putian, "dyoooo"),
            (self.partial, self.putian, "dyouououou|test"),
            (self.meaning, self.xianyou, "aa|dyoouoou|bb"),
            (self.private_topic, self.putian, "test|dyoooo"),
            (self.outside, self.foreign, "dyoooo"),
            (
                self.add_entry("片段", "非整键", self.putian),
                self.putian,
                "xdyoooo|dyoooox",
            ),
            (self.add_entry("无键", "未登记", self.putian), self.putian, ""),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=point,
                base_romanization="fixture",
                plan_romanization="ba5",
                plan_search="ba",
                plan_alternates=keys,
                status="reviewed",
            )
        response = self.client.get(
            "/entries/", {"search": "dṳ̂ o o o o", "mode": "sound"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {
                row["id"]: row["reading_match"]["kind"]
                for row in response.json()["results"]
            },
            {
                entry.pk: "cross_accent"
                for entry in (
                    self.exact,
                    self.partial,
                    self.meaning,
                    self.private_topic,
                )
            },
        )

    def test_buc_many_toned_alternatives_preserve_rank_and_scope(self):
        from .reading_scheme import flat_spelling

        for entry, point, spelling in (
            (self.exact, self.putian, "dy3-o1 o1·o1.o1"),
            (self.partial, self.putian, "dy3 ou1 ou1 ou1 ou1"),
            (self.meaning, self.xianyou, "dy3 ou1 ou1 ou1 ou3"),
            (self.outside, self.foreign, "dy3 ou1 ou1 ou1 ou1"),
            (self.private_topic, self.putian, "ou1 o1 ou1 o1"),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=point,
                base_romanization="fixture",
                plan_romanization=spelling,
                plan_search=flat_spelling(spelling),
                status="reviewed",
            )

        # First and last of 16 explicit candidates outrank a wrong tone.
        response = self.client.get(
            "/entries/", {"search": "dṳ̂ o o o o", "mode": "sound"}
        )
        self.assertEqual(response.status_code, 200)
        rows = response.json()["results"]
        self.assertEqual(
            {row["id"] for row in rows[:2]}, {self.exact.pk, self.partial.pk}
        )
        self.assertEqual(
            [row["reading_match"]["kind"] for row in rows], ["plan", "plan", "untoned"]
        )
        self.assertEqual(rows[2]["id"], self.meaning.pk)
        secondary = self.search("o o o o", mode="sound")["results"]
        self.assertEqual(secondary[0]["id"], self.private_topic.pk)
        self.assertEqual(secondary[0]["reading_match"]["kind"], "plan")

    def test_marked_native_romanization_survives_outside_puxian(self):
        for entry, point, plan, alternate in (
            (self.exact, self.putian, "zing3", ""),
            (self.outside, self.foreign, "cing2", "ma"),
            (self.meaning, self.foreign, "ma1", ""),
            (self.partial, self.foreign, "zing3", ""),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=point,
                plan_romanization=plan,
                plan_search=plan[:-1],
                plan_alternates=alternate,
                base_romanization="local",
                status="reviewed",
            )

        def ids(term, **params):
            response = self.client.get("/entries/", {"romanization": term, **params})
            self.assertEqual(response.status_code, 200)
            return {row["id"] for row in response.json()["results"]}

        self.assertEqual(ids("cîng"), {self.exact.pk, self.outside.pk})
        self.assertEqual(
            ids("ci\u0302ng", dialect_id=self.foreign.pk), {self.outside.pk}
        )
        self.assertEqual(
            ids("mā", dialect_id=self.foreign.pk), {self.meaning.pk, self.outside.pk}
        )
        self.assertEqual(ids("cîng", dialect_id=self.putian.pk), {self.exact.pk})

    def test_buc_projection_does_not_apply_to_sibling_readings(self):
        for entry, point in ((self.exact, self.putian), (self.outside, self.foreign)):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=point,
                plan_romanization="dy3",
                plan_search="dy",
                base_romanization="ty453",
                status="reviewed",
            )

        def ids(query):
            response = self.client.get("/entries/", {"q": query, "mode": "sound"})
            self.assertEqual(response.status_code, 200)
            return {r["id"] for r in response.json()["results"]}

        self.assertEqual(ids("dṳ̂"), {self.exact.pk})
        self.assertEqual(ids("dy3"), {self.exact.pk, self.outside.pk})

    def test_buc_explicit_and_ascii_spellings_expand_deterministically_without_mutating_plan_search(
        self,
    ):
        dy_entry = self.add_entry("猪例", "显式下两点与调号", self.putian)
        du_entry = self.add_entry("都例", "不应被下两点误命中", self.putian)
        phrase_entry = self.add_entry("多音节平话字", "鼻化与入声", self.putian)
        native_cing = self.add_entry("原生清母", "拼音优先", self.putian)
        buc_zing1 = self.add_entry("平话精母阴平", "平话字音节", self.putian)
        buc_zing3 = self.add_entry("平话精母上声", "平话字无调回退", self.putian)
        ho_entry = self.add_entry("好例", "平话字heo韵", self.putian)
        bao_entry = self.add_entry("包例", "平话字au韵", self.putian)
        cou_entry = self.add_entry("厝例", "平话字cho音", self.putian)
        ng_entry = self.add_entry("黄例", "成音节鼻音", self.putian)

        for entry, source, plan, flat, alternates in (
            (dy_entry, "ty453", "dy3", "dy", ""),
            (du_entry, "tu453", "du3", "du", ""),
            (
                phrase_entry,
                "kio453 pua42 me4",
                "gyoⁿ3 buaⁿ4 meih7",
                "gyonbuanmeih",
                "",
            ),
            (native_cing, "tshing13", "cing2", "cing", ""),
            (buc_zing1, "tsing533", "zing1", "zing", ""),
            (buc_zing3, "tsing453", "zing3", "zing", ""),
            (ho_entry, "ho453", "ho3", "ho", ""),
            (bao_entry, "pau533", "bao1", "bao", ""),
            (cou_entry, "tshou533", "cou1", "cou", "co"),
            (ng_entry, "ŋ13", "ng2", "ng", ""),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=self.putian,
                base_romanization=source,
                plan_romanization=plan,
                plan_search=flat,
                plan_alternates=alternates,
                plan_version="pxm-plan-test",
            )

        # Explicit BUC (precomposed ṳ and decomposed u + \u0324) hits dy3 as plan and never leaks du3.
        for buc_dy in ("dṳ̂", "du\u0324\u0302", "DṲ̂"):
            with self.subTest(buc_dy=buc_dy):
                rows = self.search(buc_dy, mode="all")["results"]
                self.assertEqual(
                    [(r["id"], r["reading_match"]["kind"]) for r in rows],
                    [(dy_entry.pk, "plan")],
                )
                self.assertNotIn("base_romanization", rows[0]["reading_match"])

        unmarked_buc = self.search("dṳ", mode="sound")["results"]
        self.assertEqual(
            [(r["id"], r["reading_match"]["kind"]) for r in unmarked_buc],
            [(dy_entry.pk, "untoned")],
        )

        # Multi-syllable BUC with nasalization ⁿ/ᴺ, diaeresis below \u0324, and checked \u030d.
        for phrase_q in (
            "giô̤ⁿ bua̍ⁿ ma̤̍h",
            "giô̤ⁿ-bua̍ⁿ-ma̤̍h",
            "GIÔ̤ᴺ-BUA̍ᴺ-MA̤̍H",
        ):
            with self.subTest(phrase_q=phrase_q):
                rows = self.search(phrase_q, mode="sound")["results"]
                self.assertEqual(
                    [(r["id"], r["reading_match"]["kind"]) for r in rows],
                    [(phrase_entry.pk, "plan")],
                )

        # Syllabic ng with single-storey ɡ or ASCII g.
        for ng_q in ("ńɡ", "ńg"):
            with self.subTest(ng_q=ng_q):
                rows = self.search(ng_q, mode="sound")["results"]
                self.assertEqual(
                    [(r["id"], r["reading_match"]["kind"]) for r in rows],
                    [(ng_entry.pk, "plan")],
                )

        # Pure ASCII BUC-distinctive spellings.
        self.assertEqual(
            [
                (r["id"], r["reading_match"]["kind"])
                for r in self.search("ching", mode="sound")["results"]
            ],
            [(native_cing.pk, "untoned")],
        )
        self.assertEqual(
            [
                (r["id"], r["reading_match"]["kind"])
                for r in self.search("heo", mode="sound")["results"]
            ],
            [(ho_entry.pk, "untoned")],
        )
        self.assertEqual(
            [
                (r["id"], r["reading_match"]["kind"])
                for r in self.search("heô", mode="sound")["results"]
            ],
            [(ho_entry.pk, "plan")],
        )
        self.assertEqual(
            [
                (r["id"], r["reading_match"]["kind"])
                for r in self.search("bau", mode="sound")["results"]
            ],
            [(bao_entry.pk, "plan")],
        )
        self.assertEqual(
            [
                (r["id"], r["reading_match"]["kind"])
                for r in self.search("cho", mode="sound")["results"]
            ],
            [(cou_entry.pk, "plan")],
        )

        # Ambiguous ASCII "cing": native Pinyin hit MUST rank ahead of BUC zing1/zing3 hits.
        ambiguous = self.search("cing", mode="sound")["results"]
        self.assertEqual(
            [(r["id"], r["reading_match"]["kind"]) for r in ambiguous],
            [
                (native_cing.pk, "untoned"),
                (buc_zing1.pk, "plan"),
                (buc_zing3.pk, "untoned"),
            ],
        )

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
