"""Guide §6: public example questions and invented lexical links only."""

from unittest.mock import patch

from django.test import TestCase, TransactionTestCase
from lexicon.models import (
    ConceptAlias,
    DictionaryEdition,
    SemanticNeighbor,
    SourceRecord,
    SenseRelation,
)

from .models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
    WritingForm,
    EvidenceRecord,
    AdministrativePlace,
)
from .query_triage import QueryTriageRouter
from .reading_scheme import flat_spelling
from .search_profiles import PuxianSearchProfile


class SmartSearchTests(TestCase):
    @classmethod
    def add(cls, word, meaning, plan="", region=None):
        point = region or cls.city
        e = Entry.objects.create(
            usage_dialect=point, status="reviewed", visibility=True, summary=meaning
        )
        EntryWriting.objects.create(
            entry=e,
            writing=WritingForm.objects.create(text=word),
            status="reviewed",
            relation_type="primary",
        )
        EntrySense.objects.create(entry=e, status="reviewed", gloss=meaning)
        if plan:
            PronunciationVariant.objects.create(
                entry=e,
                dialect=point,
                status="reviewed",
                base_romanization=plan,
                plan_search=flat_spelling(plan),
                plan_romanization=plan,
            )
        return e

    @classmethod
    def setUpTestData(cls):
        cls.root = Dialect.objects.get(code="莆仙", parent__code="闽")
        cls.city = Dialect.objects.get(code="莆田", parent=cls.root)
        cls.other = Dialect.objects.get(code="仙游", parent=cls.root)
        cls.father = cls.add("郎罢", "父亲", "lorng2 ba5")
        cls.pig = cls.add("甲", "害怕", "dy1")
        cls.add("乙", "外婆", "dy1", cls.other)
        cls.add("丙", "指锅底粘住的焦块")
        cls.food = cls.add("食昼", "早饭；早餐")
        cls.add("另一义", "害怕", region=cls.other)
        cls.add("例一", "测试", "a1 da2")
        cls.add("例二", "测试", "ang1 ba2")
        cls.add("例三", "测试", "ang1 ta2")
        cls.add("例四", "测试", "ang1 ga2")
        cls.add("例五", "测试", "a1 ba2")
        cls.add("例六", "测试", "lao1 sy2")
        cls.add("例七", "测试", "a1 sau1")
        cls.add("例八", "测试", "dih6")
        cls.add("例九", "测试", "di1")
        cls.add("命中", "骂人", "diao1")
        cls.add("无关", "测试", "diao1")
        cls.edition = DictionaryEdition.objects.create(
            source="test", title="合成资料", edition="test", scope=cls.root, public=True
        )
        cls.record = SourceRecord.objects.create(
            edition=cls.edition,
            entry=cls.father,
            source_key="f",
            headword="郎罢",
            kind="entry",
            raw={},
            evidence=EvidenceRecord.objects.create(
                source_type="book", original_gloss="父亲"
            ),
        )
        cls.languages = []
        for code in ("闽南", "闽东", "粤", "吴", "客家", "地方官话", "蒙古"):
            node, _ = Dialect.objects.get_or_create(
                parent=cls.root.parent if code.startswith("闽") else None,
                code=code,
                defaults={"name": code},
            )
            cls.languages.append(node)
            for i, plan in enumerate(("dy1", "a1 da2", "a1 ba2")):
                cls.add(code + str(i), "测试", plan, node)

    def get(self, q, **params):
        r = self.client.get("/entries/", {"q": q, **params})
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_empty_page_skips_entry_loading_but_keeps_concept_definition_hit(self):
        from . import v2_views

        concept = Concept.objects.create(
            code="synthetic-meal", label="晨食", definition="天亮后的第一餐"
        )
        EntrySenseConcept.objects.create(concept=concept, sense=self.food.senses.get())
        with patch.object(
            v2_views, "entry_api_queryset", wraps=v2_views.entry_api_queryset
        ) as load:
            response = self.client.get(
                "/entries/",
                {
                    "search": "天亮后的第一餐",
                    "include_concepts": 1,
                    "include_writing_index": 1,
                    "dialect_scope": "subtree",
                    "page": 1,
                    "page_size": 20,
                },
                HTTP_X_BOX_STATION="pxm",
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["results"], [])
        self.assertEqual(data["count"], 0)
        self.assertEqual([item["id"] for item in data["concepts"]], [concept.pk])
        self.assertEqual(data["search_meta"]["match_tier"], "none")
        load.assert_not_called()

    def test_reviewed_only_index_and_legacy_examples_recheck_owned_sources(self):
        from lexicon.written_forms import indexed_search_entries

        self.record.owns_entry = True
        self.record.save(update_fields=["owns_entry"])
        cards = [{"id": self.father.pk, "display_writing": "郎罢"}]
        scope = [self.root.pk, self.city.pk]
        self.assertEqual(indexed_search_entries(scope, cards), {self.father.pk})
        self.assertFalse(indexed_search_entries([self.city.pk], cards))
        self.assertEqual(self.get("合成例句", mode="example")["count"], 0)
        self.father.senses.update(examples=[{"text": "合成例句"}])
        self.assertEqual(self.get("合成例句", mode="example")["count"], 1)
        self.edition.public = False
        self.edition.save(update_fields=["public"])
        self.assertFalse(indexed_search_entries(scope, cards))
        self.assertEqual(self.get("合成例句", mode="example")["count"], 0)

    def test_ranked_page_checks_all_written_claim_paths_without_audio(self):
        from . import v2_views
        from .models import EvidenceLink

        source = self.record.evidence
        EvidenceLink.objects.create(evidence=source, entry=self.pig)

        def count():
            data = self.get("郎罢", include_writing_index=1, include_concepts=1)
            row = data["results"][0]
            self.assertEqual(row["id"], self.father.pk)
            self.assertTrue(row["in_writing_index"])
            return row["evidence_count"]

        with patch.object(
            v2_views, "evidence_for_entry", wraps=v2_views.evidence_for_entry
        ) as check:
            self.assertEqual(count(), 0)
            check.assert_not_called()
        for target in (
            {"entry": self.father},
            {"sense": self.father.senses.get()},
            {"pronunciation_variant": self.father.pronunciation_variants.get()},
        ):
            link = EvidenceLink.objects.create(evidence=source, **target)
            self.assertEqual(count(), 1)
            link.delete()
            self.assertEqual(count(), 0)

    def test_audio_prefetch_only_for_linked_pages_and_rechecks_visibility(self):
        from . import orthography
        from .models import Recording, RecordingEntryLink

        clip = Recording.objects.create(usage_dialect=self.city, visibility=True)
        RecordingEntryLink.objects.create(recording=clip, entry=self.father)
        with patch.object(
            orthography, "recording_votes", wraps=orthography.recording_votes
        ) as votes:
            food = self.get("食昼", include_writing_index=1)["results"][0]
            self.assertEqual(food["id"], self.food.pk)
            self.assertEqual(food["recording_count"], 0)
            self.assertEqual(food["public_recordings"], [])
            votes.assert_not_called()
            linked = self.get("郎罢")["results"][0]
            self.assertEqual(linked["recording_count"], 1)
            votes.assert_called_once()
            clip.visibility = False
            clip.save()
            hidden = self.get("郎罢")["results"][0]
            self.assertEqual(hidden["recording_count"], 0)
            self.assertEqual(hidden["public_recordings"], [])

    def test_literal_hit_does_not_build_postings(self):
        from .search_profiles.bm25_index import BM25Index

        with patch.object(BM25Index, "build", wraps=BM25Index.build) as build:
            result = self.get("郎罢", include_writing_index=1, include_concepts=1)
            self.assertEqual(result["results"][0]["id"], self.father.pk)
            build.assert_not_called()
            self.assertEqual(self.get("吃早饭")["results"][0]["id"], self.food.pk)
            build.assert_called_once()

    def test_search_cards_batch_public_reading_authors(self):
        from django.contrib.auth.models import User
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from user.models import UserInfo

        writer, hidden, missing = User.objects.bulk_create(
            [
                User(username=name)
                for name in ("reader", "phone_1234_abcdef12", "no-profile")
            ]
        )
        UserInfo.objects.create(
            user=writer, nickname="方言作者", avatar="https://example.org/a.png"
        )
        UserInfo.objects.create(user=hidden, nickname="乡友1234")
        authors = (writer, writer, hidden, missing, None)
        entries = [
            self.add(f"合成署名{i}", "合成署名", "di1") for i in range(len(authors))
        ]
        for entry, author in zip(entries, authors):
            entry.pronunciation_variants.update(created_by=author)
        with CaptureQueriesContext(connection) as queries:
            rows = self.get("合成署名", ordering="id")["results"]
        self.assertEqual([row["id"] for row in rows], [e.pk for e in entries])
        people = [row["pronunciation_variants"][0]["created_by"] for row in rows]
        self.assertEqual(
            people[0],
            dict(
                id=writer.pk,
                username="reader",
                nickname="方言作者",
                avatar="https://example.org/a.png",
            ),
        )
        self.assertEqual(people[0], people[1])
        self.assertEqual(
            people[2],
            dict(id=hidden.pk, username="", nickname=f"乡友 {hidden.pk}", avatar=""),
        )
        self.assertEqual(people[3]["nickname"], "no-profile")
        self.assertIsNone(people[4])
        profiles = [
            row["sql"] for row in queries if UserInfo._meta.db_table in row["sql"]
        ]
        self.assertEqual(len(profiles), 1)
        for query in queries:
            if (
                User._meta.db_table in query["sql"]
                or UserInfo._meta.db_table in query["sql"]
            ):
                for field in ("password", "email", "telephone", "wechat", "birthday"):
                    self.assertNotIn(field, query["sql"])

    def test_page_projection_matches_full_relations_without_per_card_queries(self):
        from .v2_views import entry_api_queryset, bind_card_dialects
        from .v2_serializers import EntryCardSerializer, page_register_annotations

        unknown = self.add("未定地区", "例", "di1")
        Entry.objects.filter(pk=unknown.pk).update(usage_dialect=None)
        first = unknown.pronunciation_variants.get()
        other = PronunciationVariant.objects.create(
            entry=unknown,
            dialect=self.other,
            status="reviewed",
            plan_romanization="di1",
            plan_search="di",
            base_romanization="di1",
        )
        PronunciationVariant.objects.create(
            entry=unknown, dialect=self.city, status="rejected", base_romanization="di1"
        )
        ids = [unknown.pk, self.father.pk, self.food.pk]
        full = list(entry_api_queryset(None).filter(pk__in=ids).order_by("pk"))
        expected = EntryCardSerializer(full, many=True).data
        cards = list(entry_api_queryset(None, page_ids=ids).order_by("pk"))
        with self.assertNumQueries(1):
            bind_card_dialects(cards)
        context = {"page_register_annotations": page_register_annotations(cards)}
        with self.assertNumQueries(0):
            result = EntryCardSerializer(cards, many=True, context=context).data
        self.assertEqual(result, expected)
        self.assertIsNone(result[-1]["usage_dialect"])
        self.assertEqual(
            {r["id"] for r in result[-1]["pronunciation_variants"]},
            {first.pk, other.pk},
        )
        for scope, variant in [(self.city, first), (self.other, other)]:
            rows = self.get("di1", dialect_id=scope.pk, mode="sound")["results"]
            card = next(r for r in rows if r["id"] == unknown.pk)
            self.assertEqual(card["reading_match"]["variant_id"], variant.pk)

    def test_sparse_result_reloads_public_card_relations_on_change(self):
        from . import orthography

        with patch.object(orthography, "public_books", side_effect=AssertionError):
            card = self.get("食昼")["results"][0]
        self.assertEqual(card["concepts"], [])
        self.assertEqual(card["book_sources"], [])

        concept = Concept.objects.create(code="breakfast", label="早餐")
        EntrySenseConcept.objects.create(sense=self.food.senses.get(), concept=concept)
        self.assertEqual(
            self.get("食昼")["results"][0]["concepts"][0]["id"], concept.pk
        )
        self.assertTrue(self.get("郎罢")["results"][0]["book_sources"])
        self.edition.public = False
        self.edition.save()
        self.assertNotIn(
            self.father.pk, [row["id"] for row in self.get("郎罢")["results"]]
        )
        self.edition.public = True
        self.edition.save()
        self.assertTrue(self.get("郎罢")["results"][0]["book_sources"])

    def test_spelling_positions_keep_distinct_original_and_surface(self):
        from .search_profiles.catalog import catalog

        self.pig.pronunciation_variants.update(
            plan_search="dy",
            base_romanization="di1",
            surface_romanization="di2",
            ipa="dy",
        )
        sounds = catalog({self.city.pk}).pronunciations
        for key in ("dy", "di"):
            ids = [sounds.entry_ids[i] for i in sounds.positions(key)]
            self.assertEqual(ids.count(self.pig.pk), 1)

    def test_packed_result_ids_keep_full_count_and_page_order(self):
        from array import array

        entries = Entry.objects.bulk_create(
            [
                Entry(
                    usage_dialect=self.city,
                    status="reviewed",
                    visibility=True,
                    summary="分页连贯",
                )
                for _ in range(523)
            ]
        )
        Entry.objects.filter(pk=entries[15].pk).update(visibility=False)
        expected = [entry.pk for i, entry in enumerate(entries) if i != 15]
        for page in (1, 26, 27):
            response = self.client.get(
                "/entries/",
                {
                    "q": "分页连贯",
                    "ordering": "id",
                    "page": page,
                    "page_size": 20,
                    "dialect_id": self.city.pk,
                },
            )
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["count"], len(expected))
            self.assertEqual(
                [r["id"] for r in data["results"]],
                expected[20 * (page - 1) : 20 * page],
            )
            paginator = response.renderer_context["view"].paginator.page.paginator
            self.assertIsInstance(paginator.object_list, array)

    def test_page_registers_are_batched_without_changing_the_cards(self):
        from unittest.mock import patch
        from .pronunciation_register import reading_register_annotations

        for path, query in (("/entries/", "例"), ("/entries/suggestions/", "例")):
            with self.subTest(path=path):
                with patch(
                    "guantou.v2_serializers.reading_register_annotations",
                    wraps=reading_register_annotations,
                ) as resolve:
                    response = self.client.get(path, {"q": query})
                    self.assertEqual(response.status_code, 200)
                    data = response.json()
                    rows = data if isinstance(data, list) else data["results"]
                    self.assertGreaterEqual(len(rows), 8)
                    self.assertEqual(resolve.call_count, 1)
                # Re-run the same request through the per-entry resolver.
                with patch(
                    (
                        "guantou.v2_views.page_register_annotations"
                        if path == "/entries/"
                        else "guantou.v2_serializers.page_register_annotations"
                    ),
                    return_value=None,
                ):
                    self.assertEqual(data, self.client.get(path, {"q": query}).json())

    def test_spelling_keys_preserve_unicode_and_ascii_boundaries(self):
        for raw, expected in (
            ("LORNG2 ba5", "lorngba"),
            ("a.1-b'2", "ab"),
            ("ɡɑⁿ·Ü", "gany"),
            ("u\u0308", "y"),
            ("a" * 321, ""),
            ("a1?", ""),
            ("1di", ""),
            ("DIH6", "dih"),
        ):
            self.assertEqual(flat_spelling(raw), expected, raw)

    def test_compact_index_retains_large_ids_and_counts_after_eviction(self):
        from .search_profiles.bm25_index import BM25Index, Postings

        postings = Postings()
        postings.append("𠮷", 0, 0, 1, 1)
        for offset in range(600):
            postings.append(chr(0x4E00 + offset), 0, 1, 1, 600)
        postings.append("𠮷", 0, 2, 300, 70000)
        postings.append("𠮷", 1, 0, 1, 1)
        _, head, count = postings.find("𠮷")
        self.assertEqual(count, 2)
        self.assertEqual(
            list(postings.read(head)),
            [(1, 0, 1, 1), (0, 2, 255, 65535), (0, 0, 1, 1)],
        )
        index = BM25Index()
        index.add(2**40, None, ("𠮷", "", "同字", ""))
        self.assertIn(2**40, index.rank("𠮷"))
        self.assertNotIn(2**40, index.rank("𠮷", {self.city.pk}))

    def test_station_search_preserves_direct_and_expanded_readings(self):
        from .entry_search import EntrySearch

        def search(term, point, **extra):
            response = self.client.get(
                "/entries/",
                {
                    "search": term,
                    "dialect_id": point.pk,
                    "dialect_scope": "subtree",
                    "include_writing_index": 1,
                    "include_concepts": 1,
                    **extra,
                },
                HTTP_X_BOX_STATION="pxm",
            )
            self.assertEqual(response.status_code, 200)
            return {row["id"]: row for row in response.json()["results"]}

        # A Mandarin spelling without a direct reading must not re-rank the
        # expanded page as if its candidates were published exact matches.
        with patch.object(
            EntrySearch,
            "ranked_variants",
            autospec=True,
            side_effect=EntrySearch.ranked_variants,
        ) as rank:
            rows = search("langba", self.root, ordering="-id")
            rank.assert_not_called()
        self.assertIn(self.father.pk, rows)
        self.assertIn("match_info", rows[self.father.pk])
        self.assertNotIn("reading_match", rows[self.father.pk])
        self.assertEqual(
            search("lorngba", self.root)[self.father.pk]["reading_match"]["kind"],
            "untoned",
        )
        self.assertNotIn(self.father.pk, search("lorngba", self.other))
        self.assertEqual(
            search("郎爸", self.root)[self.father.pk]["match_info"]["kind"],
            "homophone_approx",
        )
        self.assertEqual(
            search("di", self.city)[self.pig.pk]["match_info"]["kind"], "cross_accent"
        )

    def test_sound_filter_keeps_direct_matches_past_expansion_cap(self):
        self.add("第二调", "测试", "di2")
        scope = dict(dialect_id=self.city.pk, dialect_scope="subtree", page_size=1)
        with patch("guantou.search_profiles.catalog.LIMIT", 1):
            ordinary = self.get("di", **scope)
            options = self.get("di", include_sound_options=1, **scope)
            self.assertEqual(ordinary["results"], options["results"])
            self.assertEqual(ordinary["count"], options["count"])
            forms = [row["form"] for row in options["search_meta"]["sound_options"]]
            self.assertCountEqual(forms, ["di1", "di2"])
            result = self.get(
                "di",
                include_sound_options=1,
                sound_region=self.city.pk,
                sound_tone=":2",
                **scope,
            )
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["results"][0]["display_writing"], "第二调")
            foreign = self.get(
                "di", include_sound_options=1, sound_region=self.other.pk, **scope
            )
            self.assertEqual(foreign["count"], 0)

    def test_scoped_sound_options(self):
        self.add("片段", "测试", "di1 ba1")

        def options(q, **params):
            data = self.get(q, dialect_id=self.city.pk, page_size=1, **params)
            return [
                (r["form"], r) for r in data["search_meta"].get("sound_options", [])
            ]

        self.assertFalse(options("di"))
        self.assertFalse(options("郎爸", include_sound_options=1))
        self.assertFalse(options("lorngba", include_sound_options=1))
        result = options("di", include_sound_options=1)
        self.assertEqual(sorted(k for k, _ in result), ["di1", "dy1"])
        self.assertEqual(dict(result)["dy1"]["kind"], "cross_accent")
        self.assertEqual(dict(result)["dy1"]["final"], "y")
        self.assertEqual(dict(result)["di1"]["tone"], "1")
        for q in ("di6", "dih", "diʔ", "di7"):
            checked = options(q, include_sound_options=1)
            self.assertEqual([k for k, _ in checked], ["dih6"])
            self.assertEqual(checked[0][1]["final"], "ih")
            self.assertEqual(checked[0][1]["tone"], "6")
        filters = dict(
            include_sound_options=1,
            sound_region=self.city.pk,
            sound_initial=":d",
            sound_final=":y",
            sound_tone=":1",
            page_size=1,
        )
        other = self.add("同音", "例", "dy1")
        PronunciationVariant.objects.create(
            entry=other,
            status="reviewed",
            dialect=self.city,
            plan_romanization="di2",
            plan_search="di",
            base_romanization="di2",
        )
        self.assertEqual(self.get("di", **dict(filters, sound_tone=":2"))["count"], 0)
        self.assertEqual(
            self.get("di", **dict(filters, sound_region=999999))["count"], 0
        )
        ids = []
        for page in (1, 2):
            data = self.get("di", **filters, page=page)
            self.assertEqual(data["count"], 2)
            row = data["results"][0]
            self.assertEqual(
                [r["plan_romanization"] for r in row["pronunciation_variants"]], ["dy1"]
            )
            ids.append(row["id"])
        self.assertCountEqual(ids, [self.pig.pk, other.pk])
        Entry.objects.filter(pk__in=ids).update(visibility=False)
        self.assertNotIn("dy1", dict(options("di", include_sound_options=1)))

    def test_whole_sound_before_fragments(self):
        # One whole local reading, then a labelled cross-accent suggestion.
        # The more recent partials must remain reachable across page boundaries.
        whole = Entry.objects.get(
            summary="测试",
            pronunciation_variants__plan_romanization="di1",
            usage_dialect=self.city,
        )
        fragments = [self.add(f"片段{i}", "合成", "di1 ba1") for i in range(24)]
        withdrawn = self.add("已撤回", "合成", "dy1")
        Entry.objects.filter(pk=withdrawn.pk).update(visibility=False)

        def page(number=1, **options):
            response = self.client.get(
                "/entries/",
                dict(
                    search="di",
                    dialect_id=self.city.pk,
                    dialect_scope="subtree",
                    page=number,
                    page_size=5,
                    include_concepts=1,
                    include_writing_index=1,
                    **options,
                ),
                HTTP_X_BOX_STATION="pxm",
            )
            self.assertEqual(response.status_code, 200)
            return response.json()

        first = page()
        top = first["results"]
        self.assertEqual([r["id"] for r in top[:2]], [whole.pk, self.pig.pk])
        self.assertEqual(top[1]["match_info"]["kind"], "cross_accent")
        self.assertNotIn("reading_match", top[1])
        with_options = page(include_sound_options=1)
        self.assertEqual(with_options["results"], top)
        self.assertEqual(
            [r["form"] for r in with_options["search_meta"]["sound_options"]],
            ["di1", "dy1"],
        )
        rows = list(top)
        for number in range(2, (first["count"] + 4) // 5 + 1):
            rows.extend(page(number)["results"])
        ids = [r["id"] for r in rows]
        self.assertEqual(len(set(ids)), first["count"])
        self.assertEqual(len(ids), first["count"])
        self.assertNotIn(withdrawn.pk, ids)
        self.assertTrue(all(f.pk in ids for f in fragments))
        self.assertEqual(
            [r["id"] for r in page(ordering="-id")["results"]],
            sorted(ids, reverse=True)[:5],
        )
        self.assertFalse(any(r["display_writing"] == "乙" for r in rows))
        self.assertFalse(
            any(
                r["display_writing"].startswith(tuple(d.code for d in self.languages))
                for r in rows
            )
        )
        literal = self.add("di", "合成")
        self.assertEqual(page()["results"][0]["id"], literal.pk)

    def test_whole_unplanned_and_bounded_near_sounds(self):
        native = self.add("原录本音", "合成", "fu1")
        native.pronunciation_variants.update(plan_search="", plan_romanization="")
        nearby = {self.add(f"近音{i}", "合成", "hu1").pk for i in range(5)}
        fragment = self.add("局部", "合成", "fu1 ba1")
        rows = self.get("fu", dialect_id=self.city.pk)["results"]
        selected = [r for r in rows if r["id"] in nearby | {native.pk, fragment.pk}]
        self.assertEqual(len(selected), 7)
        self.assertEqual(selected[0]["id"], native.pk)
        self.assertEqual(selected[4]["id"], fragment.pk)
        for r in selected:
            if r["id"] in nearby:
                self.assertEqual(r["match_info"]["kind"], "fuzzy_sound")

    def test_lexical_overlap_requires_one_contiguous_spelling(self):
        from .search_profiles.bm25_index import BM25Index

        index = BM25Index()
        index.add(1, 1, ("甲乙丙\0乙丙丁", "", "其他", ""))
        index.add(2, 1, ("例词", "", "甲乙丙丁", ""))
        self.assertEqual(set(index.rank("甲乙丙丁")), {2})
        self.assertNotIn(1, index.rank("甲丁"))
        self.assertIn(1, index.rank("乙丙丁"))
        self.assertIn(1, index.rank("乙丙"))

    def test_question_and_sound_slots(self):
        router = QueryTriageRouter()
        for raw, intent, core in [
            ("害怕用莆田话怎么说？", "HOW_TO_SAY", "害怕"),
            ("仙游话里外婆叫什么", "HOW_TO_SAY", "外婆"),
            ("莆田话里害怕怎么讲", "HOW_TO_SAY", "害怕"),
            ("外婆在仙游叫什么", "HOW_TO_SAY", "外婆"),
            ("怎么讲‘吃早饭’", "HOW_TO_SAY", "吃早饭"),
            ("如何表达吃早饭", "HOW_TO_SAY", "吃早饭"),
            ("‘郎罢’是什么意思？", "MEANING", "郎罢"),
            ("麦煎带底怎么读", "PRONUNCIATION", "麦煎带底"),
            ("哪里这样说郎罢", "REGION", "郎罢"),
            ("哪里把父亲叫郎罢", "REGION", "郎罢"),
            ("仙游人说的麦煎带底是什么意思", "MEANING", "麦煎带底"),
            ("请问下「刣鱼」怎么念呀", "PRONUNCIATION", "刣鱼"),
            ("阿骚侬是啥意思", "MEANING", "阿骚侬"),
            ("阿巴这个音是什么字", "ORTHOGRAPHY", "阿巴"),
            ("读起来像阿巴的是什么字", "ORTHOGRAPHY", "阿巴"),
            ("听起来像 lou ba 是啥意思", "MEANING", "lou ba"),
            ("听着像老资是什么意思", "MEANING", "老资"),
        ]:
            with self.subTest(raw=raw):
                parsed = router.parse(raw)
                self.assertEqual((parsed.intent, parsed.core), ("ASK_" + intent, core))
        for raw in ("很", "的", "了", "地", "过"):
            self.assertEqual(router.parse(raw).keywords, raw)
        self.assertEqual(router.parse(audio=True).route, "ROUTE_VOICE")
        for raw, key in [
            ("lorngba", "lorngba"),
            ("lorng2 ba5", "lorngba"),
            ("a̤u", "ieo"),
            ("chah", "cah"),
            ("aⁿ", "ang"),
            ("ɬi⁵³³", "si"),
            ("tsʰi", "ci"),
            ("tshai", "cai"),
            ("zhang", "zang"),
            ("shi", "si"),
            ("jiao", "ziao"),
            ("qiu", "ciu"),
            ("xi", "si"),
            ("fu", "hu"),
            ("san", "sang"),
        ]:
            with self.subTest(raw=raw):
                parsed = router.parse(raw)
                self.assertIn(
                    key,
                    {
                        c.key
                        for c in PuxianSearchProfile().phonetic_keys(parsed.sound_core)
                    },
                )

    def test_apostrophes_preserve_entire_phonetic_query(self):
        router = QueryTriageRouter()
        spelling = "a1'ba2'na3"
        for raw in (
            spelling,
            f"听起来像{spelling}是什么意思",
            f"'{spelling}'是什么意思",
            f"“{spelling}”是什么意思",
        ):
            with self.subTest(raw=raw):
                parsed = router.parse(raw)
                self.assertEqual(parsed.sound_core, spelling)
                self.assertEqual(parsed.route, "ROUTE_PHONETIC")
        self.assertEqual(router.parse("'郎罢'是什么意思").core, "郎罢")

        whole = self.add("合成三音", "三音节", "a1 ba2 na3")
        fragment = self.add("合成单音", "单音节", "ba2")
        for raw in (spelling, f"听起来像{spelling}是什么意思"):
            with self.subTest(raw=raw):
                rows = self.get(raw, dialect_id=self.city.pk)["results"]
                self.assertEqual(rows[0]["id"], whole.pk)
                self.assertNotEqual(rows[0]["id"], fragment.pk)

    def test_inference_override_ambiguity_and_opt_out(self):
        q = "害怕用莆田话怎么说？"
        d = self.get("害怕", raw_q=q)
        self.assertEqual(d["search_meta"]["inferred_dialect"]["id"], self.city.pk)
        self.assertEqual([v["id"] for v in d["results"]], [self.pig.pk])
        self.assertEqual(
            self.get(q, dialect_id=self.other.pk)["results"][0]["display_writing"],
            "另一义",
        )
        self.assertEqual(self.get(q, infer_dialect=0)["count"], 2)
        data = self.client.get(
            "/entries/",
            {
                "q": q,
                "dialect_id": self.root.pk,
                "dialect_scope": "subtree",
                "implicit_station_root": 1,
            },
            HTTP_X_BOX_STATION="pxm",
        ).json()
        self.assertEqual(data["search_meta"]["inferred_dialect"]["id"], self.city.pk)
        place = AdministrativePlace.objects.create(
            name="合成镇", level="town", code="test-place"
        )
        place.dialects.add(self.city, self.other)
        meta = self.get("合成镇话害怕怎么说")["search_meta"]
        self.assertEqual(meta["inferred_dialect"]["id"], self.root.pk)
        self.assertEqual(len(meta["dialect_candidates"]), 2)

    def test_fallback_and_cross_language_isolation(self):
        for q, w, kind in [
            ("吃早饭", "食昼", "bm25"),
            ("吃早飯", "食昼", "bm25"),
            ("很害怕", "甲", "bm25"),
            ("锅底焦了粘住", "丙", "bm25"),
            ("读起来像阿巴的是什么字", "例五", "homophone_approx"),
            ("听着像老资是什么意思", "例六", "homophone_approx"),
            ("郎爸", "郎罢", "homophone_approx"),
            ("阿sau", "例七", "homophone_approx"),
            ("a la", "例一", "reverse_sandhi"),
            ("ang ma", "例二", "reverse_sandhi"),
            ("ang na", "例三", "reverse_sandhi"),
            ("ang nga", "例四", "reverse_sandhi"),
            ("di", "甲", "cross_accent"),
        ]:
            with self.subTest(q=q):
                data = self.get(q)
                found = {
                    v["display_writing"]: v.get("match_info", {}).get("kind")
                    for v in data["results"]
                }
                self.assertEqual(found.get(w), kind, found)
                self.assertFalse(
                    any(
                        name.startswith(tuple(d.code for d in self.languages))
                        for name in found
                    ),
                    found,
                )
        self.assertEqual(
            self.get("骂人话 diao")["results"][0]["display_writing"], "命中"
        )
        for q in ("di6", "dih", "diʔ", "di?", "di7"):
            with self.subTest(q=q):
                names = [r["display_writing"] for r in self.get(q)["results"]]
                self.assertIn("例八", names)
                self.assertNotIn("例九", names)
        self.assertNotIn(
            "例一", [r["display_writing"] for r in self.get("ah la")["results"]]
        )

    def test_generic_profile_and_public_one_hop(self):
        language = self.languages[-1]
        a = self.add("ᠠ", "早餐", region=language)
        b = self.add("ᠡ", "合成释义", region=language)
        EntryWriting.objects.create(
            entry=a,
            writing=WritingForm.objects.create(text="别写"),
            relation_type="alternate",
            status="reviewed",
        )
        c = Concept.objects.create(code="test-a", label="早饭")
        d = Concept.objects.create(code="test-b", label="合成概念")
        ConceptAlias.objects.create(concept=c, label="早点", public=True)
        for entry, concept in ((a, c), (b, d)):
            EntrySenseConcept.objects.create(sense=entry.senses.get(), concept=concept)
        neighbor = SemanticNeighbor.objects.create(
            source=c, target=d, public=True, rank=1, score=0.5, batch="test"
        )
        for q in ("吃早餐", "别写", "早点怎么说"):
            self.assertEqual(
                self.get(q, dialect_id=language.pk)["results"][0]["id"], a.pk
            )
        result = self.get("早点", dialect_id=language.pk)["results"]
        self.assertEqual(result[1]["match_info"]["kind"], "related_concept")
        neighbor.public = False
        neighbor.save()
        self.assertEqual(self.get("早点", dialect_id=language.pk)["count"], 1)
        edge = SenseRelation.objects.create(
            source=a.senses.get(),
            target=b.senses.get(),
            kind="same_meaning",
            origin="editor",
            status="published",
        )
        self.assertEqual(self.get("早点", dialect_id=language.pk)["count"], 1)
        other_book = DictionaryEdition.objects.create(
            source="other",
            edition="other",
            scope=language,
            public=True,
            title="另一合成资料",
        )
        edge.evidence.add(
            SourceRecord.objects.create(
                edition=other_book,
                entry=a,
                source_key="other",
                headword="ᠠ",
                kind="entry",
                raw={},
                evidence=EvidenceRecord.objects.create(source_type="book"),
            )
        )
        self.assertEqual(self.get("早点", dialect_id=language.pk)["count"], 2)
        for node in self.languages:
            self.assertEqual(
                self.get("读起来像阿巴的是什么字", dialect_id=node.pk)["count"], 0
            )

    def test_literal_also_a_mimic(self):
        entry = self.add("阿巴", "同字合成", "a1 ba2")
        data = self.get("听起来像阿巴是什么字")
        self.assertIn(entry.pk, [r["id"] for r in data["results"]])
        self.assertFalse(data["search_meta"]["answer_summary"])

    def test_answers_and_suggestions(self):
        summary = self.get("郎罢是什么意思")["search_meta"]["answer_summary"][0]
        self.assertEqual(summary["glosses"], ["父亲"])
        self.assertEqual(summary["source_count"], 1)
        self.assertEqual(summary["readings"][0]["plan_romanization"], "lorng2 ba5")
        for prefix in ("langb", "lorng", "郎"):
            data = self.client.get("/entries/suggestions/", {"q": prefix}).json()
            self.assertEqual(data[0]["id"], self.father.pk)
        self.edition.public = False
        self.edition.save()
        self.assertFalse(self.get("郎罢是什么意思")["search_meta"]["answer_summary"])
        self.assertFalse(
            self.client.get("/entries/suggestions/", {"q": "langb"}).json()
        )


class SearchSnapshotTests(TransactionTestCase):
    def test_committed_changes_and_rollbacks(self):
        from django.db import transaction
        from .search_profiles.catalog import catalog

        # TransactionTestCase may run after a flush of the migration seed.
        point = None
        for code in ("闽", "莆仙", "莆田"):
            point, _ = Dialect.objects.get_or_create(
                parent=point, code=code, defaults={"name": code}
            )
        e = SmartSearchTests.add("模拟甲", "合成标签", "dy1", point)

        def results(q):
            return self.client.get("/entries/", {"q": q}).json()["count"]

        self.assertEqual(results("模拟甲"), 1)
        before = catalog(None)
        self.assertEqual(results("模拟甲"), 1)
        self.assertIs(catalog(None), before)
        self.assertEqual(results("di"), 1)
        with transaction.atomic():
            Entry.objects.filter(pk=e.pk).update(visibility=False)
            self.assertEqual(results("模拟甲"), 0)
            transaction.set_rollback(True)
        self.assertEqual(results("模拟甲"), 1)
        PronunciationVariant.objects.filter(entry=e).update(status="rejected")
        self.assertEqual(results("di"), 0)
        Entry.objects.filter(pk=e.pk).update(visibility=False)
        self.assertEqual(results("模拟甲"), 0)
        self.assertEqual(results("很合成标签"), 0)


class GraphReuseTests(TransactionTestCase):
    def setUp(self):
        self.local = Dialect.objects.create(code="graph-local", name="本地")
        self.remote = Dialect.objects.create(code="graph-remote", name="异地")
        self.a = SmartSearchTests.add("食昼", "早餐", region=self.local)
        self.b = SmartSearchTests.add("晨起", "早起", region=self.local)
        self.c = SmartSearchTests.add("他站", "早餐", region=self.remote)
        food = Concept.objects.create(code="food", label="早饭")
        morning = Concept.objects.create(code="morning", label="清晨")
        for entry, concept in ((self.a, food), (self.b, morning), (self.c, food)):
            EntrySenseConcept.objects.create(sense=entry.senses.get(), concept=concept)
        # Two distinct source spellings normalize to the same index tokens.
        ConceptAlias.objects.create(concept=food, label="早飯", public=True)
        self.alias = ConceptAlias.objects.create(
            concept=food, label="早点", public=True
        )
        ConceptAlias.objects.create(concept=food, label="保密", public=False)
        self.edge = SemanticNeighbor.objects.create(
            source=food, target=morning, public=True, rank=1, score=0.5, batch="test"
        )

    def test_worker_warmup_reuses_scoped_public_indexes_and_invalidates(self):
        from .search_profiles.catalog import catalog, warm_station
        from .search_profiles.bm25_index import BM25Index
        from .search_profiles.catalog import Sounds
        from django.db import transaction

        station = {"HTTP_X_BOX_STATION": "local"}
        params = {"search": "吃早饭", "include_writing_index": 1}
        with self.settings(BOX_STATION_ROOTS={"local": self.local.code}):
            self.assertTrue(warm_station("local:sound"))
            first = catalog({self.local.pk})
            self.assertIsNone(first._meanings)
            self.assertNotIn("local", vars(first.pronunciations))
            self.assertTrue(warm_station("local:lookup"))
            snapshot = catalog({self.local.pk})
            self.assertIn("local", vars(snapshot.pronunciations))
            self.assertIn(self.a.pk, snapshot.meanings.ids)
            self.assertNotIn(self.c.pk, snapshot.meanings.ids)
            with patch.object(
                BM25Index, "build", side_effect=AssertionError
            ), patch.object(Sounds, "__init__", side_effect=AssertionError):
                data = self.client.get("/entries/", params, **station).json()
                self.assertEqual([r["id"] for r in data["results"]], [self.a.pk])
                self.assertTrue(data["results"][0]["in_writing_index"])
                self.assertEqual(
                    self.client.get(
                        "/entries/", {"search": "di"}, **station
                    ).status_code,
                    200,
                )
            self.assertIsNone(snapshot.book_sources._result_cache)
            self.assertIsNone(snapshot.reviewed_writings._result_cache)
            with transaction.atomic():
                Entry.objects.filter(pk=self.a.pk).update(visibility=False)
                self.assertFalse(warm_station("local:lookup"))
                self.assertFalse(
                    self.client.get("/entries/", params, **station).json()["count"]
                )
                transaction.set_rollback(True)
            self.assertIs(catalog({self.local.pk}), snapshot)
            Entry.objects.filter(pk=self.a.pk).update(visibility=False)
            self.assertFalse(
                self.client.get("/entries/", params, **station).json()["count"]
            )
            self.assertIsNot(catalog({self.local.pk}), snapshot)

    def test_warm_templates_never_retain_rows_or_override_visible_scope(self):
        from .search_profiles.catalog import catalog, warm_station
        from lexicon.written_forms import indexed_search_entries
        from django.db import transaction

        local = frozenset({self.local.pk})
        rows = [
            {"id": self.a.pk, "display_writing": "食昼"},
            {"id": self.c.pk, "display_writing": "他站"},
        ]
        with self.settings(BOX_STATION_ROOTS={"local": self.local.code}):
            self.assertTrue(warm_station("local:lookup"))
        snapshot = catalog(local)
        self.assertEqual(
            indexed_search_entries(local, rows, snapshot=snapshot), {self.a.pk}
        )
        self.assertEqual(
            indexed_search_entries({self.remote.pk}, rows, snapshot=snapshot),
            {self.c.pk},
        )
        with transaction.atomic():
            Entry.objects.filter(pk=self.a.pk).update(visibility=False)
            self.assertFalse(indexed_search_entries(local, rows, snapshot=snapshot))
            transaction.set_rollback(True)
        self.assertEqual(
            indexed_search_entries(local, rows, snapshot=snapshot), {self.a.pk}
        )

    def test_station_writing_projection_reuses_only_sql(self):
        from django.db import connection, transaction
        from lexicon.written_forms import indexed_search_entries
        from siteconfig.stations import station_query_scope
        from .search_profiles.catalog import catalog

        local = frozenset({self.local.pk})
        remote = frozenset({self.remote.pk})
        first = {"id": self.a.pk, "display_writing": "食昼"}
        second = {"id": self.b.pk, "display_writing": "晨起"}
        outside = {"id": self.c.pk, "display_writing": "他站"}
        snapshot = catalog(local)
        if connection.vendor != "sqlite" or snapshot.version is None:
            self.skipTest("requires versioned SQLite station")

        def lookup(*rows):
            return indexed_search_entries(local, rows, snapshot=snapshot)

        with station_query_scope(local):
            with self.assertNumQueries(1):
                self.assertEqual(lookup(first), {self.a.pk})
            with patch(
                "lexicon.written_forms.indexed_writings", side_effect=AssertionError
            ), self.assertNumQueries(1):
                self.assertEqual(lookup(second, outside), {self.b.pk})
            self.assertEqual(lookup(dict(first, display_writing="食晝")), set())
            with transaction.atomic():
                Entry.objects.filter(pk=self.a.pk).update(visibility=False)
                self.assertFalse(lookup(first))
                transaction.set_rollback(True)
            self.assertEqual(lookup(first), {self.a.pk})
            with station_query_scope(remote):
                self.assertFalse(lookup(first, outside))
                self.assertEqual(
                    indexed_search_entries(remote, [first, outside], snapshot=snapshot),
                    {self.c.pk},
                )
            with patch.object(
                type(connection.features), "max_query_params", 1
            ), self.assertNumQueries(2):
                self.assertEqual(lookup(second), {self.b.pk})

            # Even a caller holding the old snapshot must see live source changes.
            edition = self._public_source()
            edition.public = False
            edition.save()
            self.assertFalse(lookup(first))
            edition.public = True
            edition.save()
            self.assertEqual(lookup(first), {self.a.pk})
            self.a.entry_writings.update(is_current=False)
            self.assertFalse(lookup(first))

    def test_station_writing_projection_preserves_archived_draft_rule(self):
        from lexicon.sources import LEGACY
        from lexicon.written_forms import indexed_search_entries
        from siteconfig.stations import station_query_scope
        from .search_profiles.catalog import catalog

        scope = frozenset({self.local.pk})
        rows = [{"id": self.a.pk, "display_writing": "食昼"}]
        self.a.senses.update(status=EntrySense.Status.DRAFT)
        with station_query_scope(scope):
            snapshot = catalog(scope)

            def check(expected):
                self.assertEqual(indexed_search_entries(scope, rows), expected)
                self.assertEqual(
                    indexed_search_entries(scope, rows, snapshot=snapshot), expected
                )

            check(set())
            edition = self._public_source()
            edition.source = LEGACY
            edition.save()
            record = SourceRecord.objects.get(edition=edition)
            record.owns_entry = False
            record.save()
            check(set())
            original = record.evidence.original_gloss
            Entry.objects.filter(pk=self.a.pk).update(summary=original)
            self.a.senses.update(gloss=original)
            check({self.a.pk})
            edition.public = False
            edition.save()
            check(set())

    def test_worker_does_not_publish_unversioned_or_mixed_snapshot(self):
        from .search_profiles import catalog as module

        previous = module.catalog({self.remote.pk})
        with self.settings(BOX_STATION_ROOTS={"local": self.local.code}):
            with patch.object(module, "revision", return_value=None):
                self.assertFalse(module.warm_station("local:lookup"))
            self.assertIs(module._snapshot, previous)
            build = module.Sounds

            def withdraw(cache):
                sounds = build(cache)
                Entry.objects.filter(pk=self.a.pk).update(visibility=False)
                return sounds

            with patch.object(module, "Sounds", side_effect=withdraw):
                self.assertFalse(module.warm_station("local:sound"))
            self.assertIs(module._snapshot, previous)
            self.assertNotIn(self.a.pk, module.catalog({self.local.pk}).meanings.ids)

    def test_literal_then_semantic_preserves_weights_and_neighbors(self):
        from .search_profiles.catalog import catalog
        from .search_profiles.bm25_index import BM25Index

        def lookup(term):
            result = self.client.get("/entries/", {"search": term, "page_size": 20})
            self.assertEqual(result.status_code, 200)
            return result.json()

        with patch.object(BM25Index, "graph", wraps=BM25Index.graph) as load:
            self.assertEqual(lookup("食昼")["count"], 1)
            snapshot = catalog(None)
            literal = snapshot.graph
            data = lookup("吃早饭")
            self.assertEqual(data["search_meta"]["match_tier"], "bm25")
            self.assertEqual(load.call_count, 1)
        index = snapshot.meanings
        self.assertIs(snapshot.graph, index)
        self.assertIs(index.members, literal.members)
        self.assertFalse(literal.ids)
        full = BM25Index.build(None)
        self.assertEqual(index.ids, full.ids)
        self.assertEqual(index.lengths, full.lengths)
        self.assertEqual(index.postings.rows, full.postings.rows)
        self.assertFalse(index.postings._recent)
        for term in ("吃早饭", "早飯", "早点", "保密"):
            self.assertEqual(
                list(index.rank(term).items()), list(full.rank(term).items())
            )
        self.assertFalse(index.rank("保密"))
        self.assertEqual(list(index.neighbors("早点")), [self.b.pk])

    def test_station_and_rollback_do_not_share_uncommitted_graphs(self):
        from django.db import transaction
        from .search_profiles.catalog import catalog

        scope = {self.local.pk}
        snapshot = catalog(scope)
        initial = snapshot.graph
        with transaction.atomic():
            Entry.objects.filter(pk=self.a.pk).update(visibility=False)
            self.assertFalse(snapshot.meanings.rank("早点"))
            self.assertFalse(catalog(scope).meanings.rank("早点"))
            transaction.set_rollback(True)
        self.assertIs(snapshot, catalog(scope))
        self.assertIs(snapshot.meanings.members, initial.members)
        self.assertEqual(list(snapshot.meanings.rank("早点")), [self.a.pk])
        remote = catalog({self.remote.pk})
        self.assertFalse(list(remote.graph.neighbors("早点")))
        self.assertEqual(list(remote.meanings.rank("早点")), [self.c.pk])

    def test_withdrawal_before_or_during_build_discards_old_graph(self):
        from .search_profiles.catalog import catalog
        from .search_profiles.bm25_index import BM25Index

        old = catalog(None)
        self.assertEqual(list(old.graph.neighbors("早点")), [self.b.pk])
        SemanticNeighbor.objects.filter(pk=self.edge.pk).update(public=False)
        self.assertFalse(list(old.meanings.neighbors("早点")))

        current = catalog(None)
        self.assertIn("早点", current.graph.concepts)
        labels = BM25Index._labels

        def withdraw_after_read(scope):
            yield from labels(scope)
            ConceptAlias.objects.filter(pk=self.alias.pk, public=True).update(
                public=False
            )

        with patch.object(BM25Index, "_labels", side_effect=withdraw_after_read):
            index = current.meanings
        self.assertNotIn("早点", index.concepts)
        self.assertFalse(index.rank("早点"))
        self.assertNotIn("早点", catalog(None).graph.concepts)

    def test_scoped_postings_reuse_requires_identical_public_documents(self):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.db import transaction
        from .search_profiles.catalog import Catalog
        from .search_profiles.bm25_index import Postings
        from .search_profiles.revision import revision

        if os.name != "posix" or revision() is None:
            self.skipTest("requires local SQLite and POSIX locks")

        def load(point):
            return Catalog(frozenset({point.pk}), revision()).meanings

        with TemporaryDirectory() as root, patch.dict(
            os.environ, BOX_SEARCH_POSTINGS_DIR=root
        ):
            first = load(self.local)
            self.assertEqual(list(first.rank("早点")), [self.a.pk])
            (path,) = Path(root).iterdir()
            with patch.object(Postings, "append", side_effect=AssertionError):
                second = load(self.local)
            self.assertEqual(first.rank("早点"), second.rank("早点"))
            self.assertEqual(list(second.neighbors("早点")), [self.b.pk])
            self.assertFalse(second.rank("保密"))
            original = path.read_bytes()
            # An intact slot cannot be used with a different projection, even
            # under the same revision (e.g. changed label policy).
            from .search_profiles.bm25_index import BM25Index

            with patch.object(BM25Index, "_labels", return_value=()):
                self.assertFalse(load(self.local).rank("早点"))
            with transaction.atomic():
                self.alias.delete()
                self.assertFalse(load(self.local).rank("早点"))
                transaction.set_rollback(True)
            self.assertEqual(path.read_bytes(), original)
            for broken in (original[:-1], original[:-1] + bytes([original[-1] ^ 1])):
                path.write_bytes(broken)
                self.assertEqual(first.rank("早餐"), load(self.local).rank("早餐"))
                self.assertEqual(path.read_bytes(), original)
            with patch("guantou.search_profiles.shared_postings._LIMIT", 128):
                self.assertEqual(first.rank("早点"), load(self.local).rank("早点"))
                self.assertEqual(path.stat().st_size, 0)
            self.assertEqual(list(load(self.remote).rank("早点")), [self.c.pk])
            self.assertEqual(len(list(Path(root).iterdir())), 1)
            self.assertEqual(first.rank("早点"), load(self.local).rank("早点"))
            ConceptAlias.objects.filter(label="早点").update(public=False)
            self.assertFalse(load(self.local).rank("早点"))
            ConceptAlias.objects.filter(label="早点").update(public=True)
            self.assertEqual(first.rank("早点"), load(self.local).rank("早点"))

    def test_shared_postings_reject_unsafe_directory_and_unstable_publication(self):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from .search_profiles.catalog import Catalog
        from .search_profiles.bm25_index import BM25Index
        from .search_profiles.revision import revision

        if os.name != "posix" or revision() is None:
            self.skipTest("requires local SQLite and POSIX locks")
        scope = frozenset({self.local.pk})
        with TemporaryDirectory() as root, patch.dict(
            os.environ, BOX_SEARCH_POSTINGS_DIR=root
        ):
            folder = Path(root)
            folder.chmod(0o755)
            self.assertTrue(Catalog(scope, revision()).meanings.rank("早点"))
            self.assertFalse(list(folder.iterdir()))
            folder.chmod(0o700)
            self.assertTrue(Catalog(scope).meanings.rank("早点"))
            self.assertFalse(list(folder.iterdir()))
            labels = BM25Index._labels

            def withdraw(scope):
                yield from labels(scope)
                ConceptAlias.objects.filter(pk=self.alias.pk, public=True).update(
                    public=False
                )

            with patch.object(BM25Index, "_labels", side_effect=withdraw):
                self.assertFalse(Catalog(scope, revision()).meanings.rank("早点"))
            self.assertFalse(any(f.stat().st_size for f in folder.iterdir()))

    def test_withdrawal_during_first_build_without_a_literal_graph(self):
        from .search_profiles.catalog import catalog
        from .search_profiles.bm25_index import BM25Index

        labels = BM25Index._labels

        def withdraw(scope):
            yield from labels(scope)
            ConceptAlias.objects.filter(pk=self.alias.pk, public=True).update(
                public=False
            )

        snapshot = catalog({self.local.pk})
        with patch.object(BM25Index, "_labels", side_effect=withdraw):
            self.assertFalse(snapshot.meanings.rank("早点"))

    def test_cold_homophone_miss_skips_postings_until_a_possible_match(self):
        from .search_profiles.catalog import catalog
        from .search_profiles.bm25_index import BM25Index

        scope = {self.local.pk}
        snapshot = catalog(scope)
        with patch.object(BM25Index, "build", side_effect=AssertionError):
            self.assertFalse(snapshot.rank_short("甲乙", scope))
            self.assertFalse(snapshot.rank_short("朝甲", scope))
            self.assertEqual(list(snapshot.graph.neighbors("早点")), [self.b.pk])
        self.assertIsNone(snapshot._meanings)
        expected = BM25Index.build(scope)
        for term in ("早餐", "早飯", "早点", "食昼", "晨早", "早早"):
            self.assertEqual(
                snapshot.rank_short(term, scope), expected.rank(term, scope)
            )
        self.assertIsNotNone(snapshot._meanings)

    def test_short_lookup_sees_new_notes_after_negative_and_rollback(self):
        from django.db import transaction
        from .search_profiles.catalog import catalog

        scope = {self.local.pk}
        cold = catalog(scope)
        self.assertFalse(cold.rank_short("甲乙", scope))
        with transaction.atomic():
            self.a.senses.update(usage_note="甲乙")
            self.assertIn(self.a.pk, catalog(scope).rank_short("甲乙", scope))
            transaction.set_rollback(True)
        self.assertFalse(cold.rank_short("甲乙", scope))
        self.a.senses.update(usage_note="甲和乙")
        self.assertIn(self.a.pk, catalog(scope).rank_short("甲乙", scope))
        self.a.senses.update(usage_note="")
        self.assertFalse(catalog(scope).rank_short("甲乙", scope))

    def test_short_coverage_never_hides_whole_writings_repeated_chars_or_aliases(self):
        from .search_profiles.bm25_index import BM25Index, ShortCoverage

        SmartSearchTests.add("晨飯", "哈哈", region=self.local)
        self.a.senses.update(usage_note="甲和乙")
        scope = {self.local.pk}
        full = BM25Index.build(scope)
        coverage = ShortCoverage()
        self.assertTrue(coverage.excludes(scope, full, "绝无"))
        for term in ("晨饭", "哈哈", "甲乙", "早点", "早餐", "早飯"):
            self.assertTrue(full.rank(term, scope), term)
            self.assertTrue(coverage.possible(term), term)

    def test_short_coverage_invalidated_during_scan_and_after_source_withdrawal(self):
        from .search_profiles.bm25_index import BM25Index
        from .search_profiles.catalog import catalog

        scope = {self.local.pk}
        docs = BM25Index.documents

        def publish(scope, extra):
            yield from docs(scope, extra)
            self.a.senses.update(usage_note="甲和乙")

        with patch.object(BM25Index, "documents", side_effect=publish):
            self.assertIn(self.a.pk, catalog(scope).rank_short("甲乙", scope))
        edition = self._public_source()
        for public in (True, False, True):
            DictionaryEdition.objects.filter(pk=edition.pk).update(public=public)
            scope_cache = catalog(scope)
            self.assertEqual(self.a.pk in scope_cache.rank_short("丙丁", scope), public)
            self.assertFalse(
                catalog({self.remote.pk}).rank_short("丙丁", {self.remote.pk})
            )

    def _public_source(self):
        edition = DictionaryEdition.objects.create(
            source="test",
            title="合成材料",
            edition="test",
            scope=self.local,
            public=True,
        )
        SourceRecord.objects.create(
            edition=edition,
            entry=self.a,
            source_key="a",
            headword="食昼",
            owns_entry=True,
            kind="entry",
            raw={},
            evidence=EvidenceRecord.objects.create(
                source_type="book", original_gloss="丙和丁"
            ),
        )
        return edition

    def test_offline_postings_match_live_station_and_follow_publication(self):
        import os
        from io import StringIO
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.core.management import call_command, CommandError
        from django.db import transaction
        from .search_profiles.bm25_index import Postings
        from .search_profiles.catalog import Catalog
        from .search_profiles.revision import revision

        if os.name != "posix" or revision() is None:
            self.skipTest("requires local SQLite and POSIX locks")

        def prepare():
            output = StringIO()
            call_command("prepare_search_postings", station="local", stdout=output)
            return output.getvalue()

        scope = frozenset({self.local.pk})
        edition = self._public_source()
        version = revision()
        expected = Catalog(scope, version).meanings
        with TemporaryDirectory() as root, patch.dict(
            os.environ, BOX_SEARCH_POSTINGS_DIR=root
        ), self.settings(BOX_STATION_ROOTS={"local": self.local.code}):
            message = prepare()
            self.assertEqual(revision(), version)
            path = Path(root) / "postings.v1"
            self.assertIn(str(path.stat().st_size), message)
            self.assertNotIn("早点", message)
            original = path.read_bytes()
            with transaction.atomic():
                self.a.senses.update(usage_note="临时修改")
                with self.assertRaises(CommandError):
                    prepare()
                transaction.set_rollback(True)
            self.assertEqual(path.read_bytes(), original)
            with patch.object(Postings, "append", side_effect=AssertionError):
                fresh = Catalog(scope, revision()).meanings
                for word in ("早餐", "早点", "早飯", "晨起", "保密"):
                    self.assertEqual(fresh.rank(word), expected.rank(word))
                self.assertNotIn(self.c.pk, fresh.ids)
                data = self.client.get(
                    "/entries/", {"search": "吃早饭"}, HTTP_X_BOX_STATION="local"
                ).json()
                self.assertEqual([r["id"] for r in data["results"]], [self.a.pk])
            self.assertEqual(
                list(Catalog({self.remote.pk}, revision()).meanings.rank("早点")),
                [self.c.pk],
            )
            for public in (False, True):
                DictionaryEdition.objects.filter(pk=edition.pk).update(public=public)
                path.write_bytes(original)
                data = self.client.get(
                    "/entries/", {"search": "吃早饭"}, HTTP_X_BOX_STATION="local"
                ).json()
                self.assertEqual(
                    [r["id"] for r in data["results"]], [self.a.pk] if public else []
                )
                self.assertEqual(
                    bool(Catalog(scope, revision()).meanings.rank("丙丁")), public
                )
            self.alias.public = False
            self.alias.save()
            path.write_bytes(original)
            self.assertFalse(Catalog(scope, revision()).meanings.rank("早点"))
            self.alias.public = True
            self.alias.save()
            self.assertEqual(
                list(Catalog(scope, revision()).meanings.rank("早点")), [self.a.pk]
            )

    def test_offline_postings_require_a_verified_current_slot(self):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.core.management import call_command, CommandError
        from .search_profiles import shared_postings as shared
        from .search_profiles.revision import revision

        if os.name != "posix" or revision() is None:
            self.skipTest("requires local SQLite and POSIX locks")

        def reject(station="local"):
            with self.assertRaises(CommandError):
                call_command("prepare_search_postings", station=station)

        with TemporaryDirectory() as root, patch.dict(
            os.environ, BOX_SEARCH_POSTINGS_DIR=""
        ), self.settings(BOX_STATION_ROOTS={"local": self.local.code}):
            reject()
            os.environ["BOX_SEARCH_POSTINGS_DIR"] = root
            reject("general")
            reject("unconfigured")
            folder = Path(root)
            folder.chmod(0o755)
            reject()
            self.assertFalse(list(folder.iterdir()))
            folder.chmod(0o700)
            for name, value in (("_lock", False), ("_read", None), ("revision", None)):
                with patch.object(shared, name, return_value=value):
                    reject()
            with patch.object(shared, "_LIMIT", 128):
                reject()
            write = shared._write

            def withdraw(*args):
                result = write(*args)
                self.a.senses.update(usage_note="更正")
                return result

            with patch.object(shared, "_write", side_effect=withdraw):
                reject()
            self.assertFalse(any(p.stat().st_size for p in folder.iterdir()))
