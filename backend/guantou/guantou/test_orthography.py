"""Exercise the public routes with labelled synthetic books and clips only."""

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import RequestFactory, override_settings
from rest_framework.test import APITestCase

from lexicon.credits import ANONYMOUS
from lexicon.models import BookDisplay, DictionaryEdition, SourceRecord
from lexicon.sources import DICTIONARY, SOURCES

from .admin import EntryWritingInline
from .models import (
    AdministrativePlace,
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
from .orthography import shared_form


class OrthographyTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.point = Dialect.objects.get(code="莆田", parent__code="莆仙")
        cls.entry = Entry.objects.create(status="reviewed", usage_dialect=cls.point)
        cls.sense = EntrySense.objects.create(
            entry=cls.entry, gloss="处理鱼。", status="reviewed"
        )
        cls.concept = Concept.objects.create(code="ortho-example", label="处理鱼")
        EntrySenseConcept.objects.create(sense=cls.sense, concept=cls.concept)
        PronunciationVariant.objects.create(
            entry=cls.entry, dialect=cls.point, ipa="tai21 hi21", status="reviewed"
        )
        cls.path = f"/entries/{cls.entry.pk}/"

    def form(self, text, **overrides):
        return EntryWriting.objects.create(
            entry=self.entry,
            writing=shared_form(text),
            **{"status": "reviewed", **overrides},
        )

    def book(self, text, work, *, public=True, scope=None, title=None):
        edition = DictionaryEdition.objects.create(
            source=work,
            title=title or f"样书{work}",
            scope=scope or self.point,
            public=public,
            edition=str(DictionaryEdition.objects.count()),
        )
        proof = EvidenceRecord.objects.create(
            source_type="book",
            original_writing=text,
            original_gloss=self.sense.gloss,
        )
        EvidenceLink.objects.create(
            sense=self.sense, evidence=proof, relation_type="supports"
        )
        SourceRecord.objects.create(
            entry=self.entry,
            evidence=proof,
            edition=edition,
            source_key="1",
            headword=text,
            kind="entry",
            raw={"secret": "仅审校"},
            locator="第1页",
        )
        return proof

    def rows(self):
        response = self.client.get(self.path)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["display_writings"]

    def results(self, **params):
        response = self.client.get("/entries/", params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["results"]

    def test_five_whole_spellings_match_once_without_generating_products(self):
        forms = ["□鱼", "台鱼", "刣鱼", "杀𩵼", "杀鱼"]
        for index, text in enumerate(forms):
            self.form(
                text,
                relation_type="primary" if index == 0 else "alternate",
                status=(
                    "draft" if index == 0 else ("disputed" if index < 3 else "reviewed")
                ),
            )
            self.book(text, f"work-{index}")
        proof = self.book("刣鱼", "extra")
        # A repeated edition of the same work is one vote.
        self.book("刣鱼", "extra")
        for i in range(3):
            self.book("□鱼", f"missing-{i}")
        self.book("台鱼", "hidden", public=False)
        self.form("淘汰字", status="rejected")
        self.form("旧字", is_current=False)
        EntryWriting.objects.create(
            entry=self.entry,
            writing=WritingForm.objects.create(
                text="杀鱼", form_type="orthographic", metadata={"legacy": 1}
            ),
            status="reviewed",
        )
        old = Entry.objects.create(status="redirected", canonical_entry=self.entry)
        EntryWriting.objects.create(
            entry=old, writing=shared_form("杀𩵼"), relation_type="primary"
        )
        detail = self.client.get(self.path).data
        rows = detail["display_writings"]
        self.assertEqual(detail["display_writing"], "刣鱼")
        self.assertEqual(
            [r["text"] for r in rows], ["刣鱼", "台鱼", "杀鱼", "杀𩵼", "□鱼"]
        )
        self.assertEqual([r["source_count"] for r in rows], [2, 1, 1, 1, 4])
        self.assertTrue(all(not r["is_verified_type"] for r in rows))
        self.assertEqual(
            [r["form_type"] for r in rows], ["unclassified"] * 4 + ["missing_glyph"]
        )
        self.assertNotIn("仅审校", str(detail))
        self.assertNotIn("淘汰字", str(detail))
        self.assertNotIn("样书hidden", str(detail))
        sources = detail["senses"][0]["evidence_summary"]["supports"]
        self.assertEqual([row["original_writing"] for row in sources][:5], forms)
        self.assertEqual(
            next(r for r in sources if r["id"] == proof.pk)["original_writing"], "刣鱼"
        )
        for params in (
            {"q": "杀𩵼"},
            {"search": "杀𩵼", "mode": "literal"},
            {"writing": "杀𩵼"},
        ):
            with self.subTest(params=params):
                (hit,) = self.results(**params)
                self.assertEqual(hit["id"], self.entry.pk)
                self.assertEqual(
                    hit["matched_writing"],
                    {
                        "text": "杀𩵼",
                        "form_type": "unclassified",
                        "is_verified_type": False,
                    },
                )
        self.assertIsNone(self.results(q="刣鱼")[0]["matched_writing"])
        self.assertEqual(self.results(q="台𩵼"), [])
        self.assertEqual(self.results(writing="淘汰字"), [])
        self.assertEqual(self.results(writing="旧字"), [])
        self.assertEqual(self.results(writing_type="orthographic"), [])
        self.assertEqual(len(self.results(writing_type="missing_glyph")), 1)
        self.assertEqual(
            self.client.get("/writing-forms/", {"search": "淘汰字"}).data["count"], 0
        )

        place = AdministrativePlace.objects.create(
            code="ortho-map",
            name="合成点",
            full_name="合成点",
            level="town",
            longitude=0.8,
            latitude=0.1,
            coverage=self.point.parent,
        )
        place.dialects.set([self.point])
        expressions = self.client.get(
            f"/concepts/{self.concept.pk}/expressions/"
        ).json()["results"]
        atlas = self.client.get("/lexicon/atlas/", {"concept": self.concept.pk}).json()
        mapped = [e for p in atlas["points"] for e in p["expressions"]]
        for collection in (expressions, mapped):
            (item,) = collection
            self.assertEqual(item["writing"], "刣鱼")
            self.assertEqual(set(item["writings"]), set(forms))
            self.assertEqual(item["entry_id"], self.entry.pk)

    def test_type_filter_resolves_reviewed_links_per_entry_and_literal_text(self):
        def historical_link(entry, kind, note, **kwargs):
            return EntryWriting.objects.create(
                entry=entry,
                writing=WritingForm.objects.create(text="同", metadata={"book": note}),
                status="reviewed",
                verified_form_type=kind,
                type_note=note,
                **kwargs,
            )

        historical_link(self.entry, "orthographic", "甲书", relation_type="primary")
        other = historical_link(self.entry, "loan", "乙书")
        # Another entry using the same text has its own, unanimous decision.
        homograph = Entry.objects.create(status="reviewed", usage_dialect=self.point)
        historical_link(homograph, "loan", "丙书", relation_type="primary")
        historical_link(homograph, "loan", "丁书")

        def check(expected):
            (display,) = self.rows()
            self.assertEqual(display["form_type"], expected)
            self.assertEqual(display["is_verified_type"], expected != "unclassified")
            for kind in ("unclassified", "uncertain", "orthographic", "loan"):
                wanted = {homograph.pk} if kind == "loan" else set()
                if expected == ("unclassified" if kind == "uncertain" else kind):
                    wanted.add(self.entry.pk)
                for extra in ({}, {"writing": "同"}):
                    with self.subTest(kind=kind, expected=expected, **extra):
                        hits = self.results(writing_type=kind, **extra)
                        self.assertCountEqual([row["id"] for row in hits], wanted)

        check("unclassified")
        other.verified_form_type = "orthographic"
        other.save()
        check("orthographic")
        other.verified_form_type, other.type_note = "loan", " \t　"
        other.save()
        check("orthographic")
        # A second spelling on the same entry must not change the first.
        self.form("另", verified_form_type="loan", type_note="另一写法")
        self.assertEqual(self.results(writing="另", writing_type="orthographic"), [])
        self.assertEqual(
            self.results(writing="另", writing_type="loan")[0]["id"], self.entry.pk
        )

    def test_verified_type_is_local_even_when_form_is_shared(self):
        form = self.form("〇", relation_type="primary")
        self.form("□")
        self.assertEqual(self.rows()[0]["form_type"], "unclassified")
        form.verified_form_type = "missing_glyph"
        with self.assertRaises(ValidationError):
            form.full_clean()
        form.type_note = "本条原书明确用圈代缺字"
        form.full_clean()
        form.save()
        self.assertTrue(self.rows()[0]["is_verified_type"])
        self.assertEqual(self.rows()[0]["form_type"], "missing_glyph")
        self.assertEqual(form.writing.form_type, "unclassified")
        other = Entry.objects.create(status="reviewed", usage_dialect=self.point)
        EntryWriting.objects.create(
            entry=other, writing=form.writing, status="reviewed"
        )
        self.assertEqual(
            self.client.get(f"/entries/{other.pk}/").data["display_writings"][0][
                "form_type"
            ],
            "unclassified",
        )
        link = self.form("正", verified_form_type="semantic_loan", type_note="合成引文")
        (hit,) = self.results(writing="正", writing_type="semantic_loan")
        self.assertEqual(
            hit["matched_writing"],
            {"text": "正", "form_type": "semantic_loan", "is_verified_type": True},
        )
        link.status = "disputed"
        link.save()
        self.assertEqual(self.results(writing_type="semantic_loan"), [])
        self.assertFalse(
            self.results(writing="正")[0]["matched_writing"]["is_verified_type"]
        )
        for char in ("甲", "乙"):
            self.form(char, verified_form_type="proposed", type_note=f"{char}书一说")
        self.assertEqual(
            {r["type_note"] for r in self.rows() if r["form_type"] == "proposed"},
            {"甲书一说", "乙书一说"},
        )

    def test_unicode_distinctions_pin_and_anonymous_credit(self):
        forms = ["□", "𨑨", "神", "神", "神\U000e0100"]
        for i, text in enumerate(forms):
            self.form(
                text,
                status="draft" if i == 0 else "reviewed",
                relation_type="primary" if not i else "alternate",
            )
            self.book(
                text,
                DICTIONARY if i == 2 else f"fixture-{i}",
                title=SOURCES[DICTIONARY] if i == 2 else None,
            )
        BookDisplay.objects.create(scope=self.point, source=DICTIONARY, anonymous=True)
        self.assertEqual(self.rows()[0]["text"], "神")
        self.assertEqual(self.rows()[0]["sample_sources"], [ANONYMOUS])
        for text in forms[1:]:
            (result,) = self.results(q=text, mode="literal")
            self.assertEqual(
                (result["matched_writing"] or {"text": result["display_writing"]})[
                    "text"
                ],
                text,
            )
        with override_settings(ORTHOGRAPHY_SOURCE_PRIORITY=["fixture-1"]):
            self.assertEqual(self.rows()[0]["text"], "𨑨")
        self.entry.entry_writings.update(status="reviewed")
        self.assertEqual(self.rows()[0]["text"], "□")

    def test_only_explicit_public_recording_evidence_votes(self):
        self.form("甲", relation_type="primary", status="draft")
        self.form("乙")
        for index in range(5):
            clip = Recording.objects.create(
                usage_dialect=self.point,
                recording_type="word",
                visibility=index != 1,
                publication_consent="" if index == 3 else "public-display-v1",
                audio_url="https://example.test/voice.wav",
                status="published",
            )
            link = RecordingEntryLink.objects.create(
                entry=self.entry,
                recording=clip,
                status="suggested" if index == 2 else "accepted",
                role="primary",
            )
            if index == 4:
                continue
            for _ in range(2):
                evidence = EvidenceRecord.objects.create(
                    source_type="user_statement", original_writing="乙"
                )
                EvidenceLink.objects.create(
                    recording_entry_link=link,
                    evidence=evidence,
                    relation_type="submitted",
                )
        first, second = self.rows()
        self.assertEqual(
            (first["text"], first["source_count"], first["recording_count"]),
            ("乙", 1, 1),
        )
        self.assertEqual(second["source_count"], 0)
        Recording.objects.update(status="withdrawn")
        self.assertEqual(self.rows()[0]["text"], "甲")

    def test_private_signals_and_public_submission_do_not_certify_etymology(self):
        editor = User.objects.create_superuser("lexical-editor")
        request = RequestFactory().get("/")
        request.user = editor
        inline = EntryWritingInline(Entry, admin.site)
        self.assertIn(
            "verified_form_type",
            inline.get_formset(request, self.entry).form.base_fields,
        )
        request.station_scope_ids = {self.point.pk}
        self.assertNotIn(
            "verified_form_type",
            inline.get_formset(request, self.entry).form.base_fields,
        )
        self.assertNotIn("curation_signals", inline.get_fields(request, self.entry))
        self.client.force_authenticate(User.objects.create_user("writer"))
        for _ in range(2):
            result = self.client.post(
                "/entries/",
                {
                    "initial_writing": "台",
                    "writing_type": "semantic_loan",
                    "summary": "合成词义",
                },
                format="json",
            )
            self.assertEqual(result.status_code, 201, result.data)
            self.assertEqual(
                result.data["display_writings"][0]["form_type"], "unclassified"
            )
            self.assertNotIn("curation_signals", str(result.data))
        self.assertEqual(WritingForm.objects.filter(text="台").count(), 1)
        self.assertEqual(len(self.results(writing="台")), 2)
