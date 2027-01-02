from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from lexicon.models import (
    BookDisplay,
    DictionaryEdition,
    LiteraryRevision,
    SourceRecord,
)
from lexicon.sources import LITERARY
from siteconfig.stations import root_for
from .models import (
    CurationAction,
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    WritingForm,
)


class CurationQueueTests(APITestCase):
    def setUp(self):
        self.root = root_for("pxm")
        self.local = Dialect.objects.create(
            parent=self.root, name="甲地", code="region"
        )
        self.child = Dialect.objects.create(
            parent=self.local, name="甲点", code="point"
        )
        self.other = Dialect.objects.create(name="乙地", code="elsewhere")
        self.client.force_authenticate(
            User.objects.create_superuser("fixture-reviewer")
        )

    def tasks(self, **params):
        return self.client.get(
            "/curation/tasks/", params, HTTP_HOST="api.pxm.example.invalid"
        )

    def test_station_link_requires_both_visible_endpoints_and_current_status(self):
        local = Entry.objects.create(usage_dialect=self.local)
        other = Entry.objects.create(usage_dialect=self.other)

        def link(entry, place, state="suggested", current=True):
            return RecordingEntryLink.objects.create(
                entry=entry,
                recording=Recording.objects.create(usage_dialect=place),
                status=state,
                is_current=current,
            )

        own = link(local, self.child)
        disputed = link(local, self.local, "disputed")
        link(other, self.local)
        link(local, self.other)
        link(local, self.local, current=False)
        link(local, self.local, "accepted")
        pending = self.client.get(
            "/curation/", HTTP_HOST="api.pxm.example.invalid"
        ).data["pending"]
        self.assertEqual(pending["recording_links"], 2)
        self.assertEqual(pending["disputed_recording_links"], 1)
        params = dict(kind="recording_link", dialect_prefix=self.local.qualified_code)
        for state, ids in (
            ("", [disputed.pk, own.pk]),
            ("draft", [own.pk]),
            ("disputed", [disputed.pk]),
        ):
            rows = self.tasks(**params, status=state).data["results"]
            self.assertEqual([row["id"] for row in rows], ids)

    def test_region_before_pagination_cursor_scope_and_query_bound(self):
        entry = Entry.objects.create(usage_dialect=self.root)
        variants = [
            PronunciationVariant(
                entry=entry, dialect=self.child, ipa="a", status="disputed"
            )
            for _ in range(29)
        ]
        PronunciationVariant.objects.bulk_create(variants)
        for dialect in (self.root, self.other, self.local):
            PronunciationVariant.objects.create(entry=entry, dialect=dialect, ipa="a")
        params = dict(
            kind="pronunciation",
            dialect_prefix=self.local.qualified_code,
            status="disputed",
        )
        with CaptureQueriesContext(connection) as one:
            self.tasks(**params, limit=1)
        with CaptureQueriesContext(connection) as twelve:
            first = self.tasks(**params, limit=12).data
        self.assertEqual(len(one), len(twelve))
        self.assertEqual(len(first["results"]), 12)
        self.assertEqual(
            first["results"][0]["dialect"]["qualified_code"], self.child.qualified_code
        )
        cursor = first["next_cursor"]
        for values in (
            {"status": "draft"},
            {"dialect_prefix": self.root.qualified_code},
        ):
            self.assertEqual(
                self.tasks(**{**params, **values}, cursor=cursor).status_code, 400
            )
        ids = [row["id"] for row in first["results"]]
        while cursor:
            page = self.tasks(**params, limit=12, cursor=cursor).data
            ids.extend(row["id"] for row in page["results"])
            cursor = page["next_cursor"]
        self.assertEqual(ids, [v.pk for v in reversed(variants)])
        self.assertEqual(self.tasks(status="reviewed").status_code, 400)
        self.assertEqual(
            self.tasks(dialect_prefix=self.other.qualified_code).data["results"], []
        )
        self.client.force_authenticate(None)
        self.assertIn(self.tasks().status_code, (401, 403))

    def test_unspecified_accent_follows_the_configured_station_root(self):
        entry = Entry.objects.create(usage_dialect=self.local)
        regional = PronunciationVariant.objects.create(
            entry=entry, dialect=self.local, ipa="a"
        )
        specific = PronunciationVariant.objects.create(
            entry=entry, dialect=self.child, ipa="b"
        )
        with self.settings(BOX_STATION_ROOTS={"pxm": self.local.qualified_code}):
            rows = self.tasks(kind="pronunciation").data["results"]
        labels = {row["id"]: row["summary"] for row in rows}
        self.assertIn("未细分口音", labels[regional.pk])
        self.assertNotIn("未细分口音", labels[specific.pk])

    def test_public_credit_and_labels_only_for_matching_reading(self):
        entry = Entry.objects.create(usage_dialect=self.root, status="reviewed")
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text="于"),
            relation_type="primary",
            status="reviewed",
        )
        EntrySense.objects.create(
            entry=entry, sense_number=1, gloss="示例", status="reviewed"
        )
        evidence = EvidenceRecord.objects.create(
            original_gloss="示例", source_type="fieldwork"
        )
        edition = DictionaryEdition.objects.create(
            source=LITERARY,
            scope=self.root,
            public=True,
            title="合成样书",
            edition="fixture",
        )
        record = SourceRecord.objects.create(
            edition=edition,
            entry=entry,
            evidence=evidence,
            kind="reading",
            headword="于",
            raw={"example": "未公开原文"},
        )
        LiteraryRevision.objects.create(
            record=record,
            corrected_form="于",
            flags=["丁"],
            questionable=True,
            inferred="未公开推导",
        )
        variant = PronunciationVariant.objects.create(
            entry=entry,
            dialect=self.root,
            reading_type="literary",
            surface_romanization="yü5",
            plan_romanization="y5",
            plan_version="fixture",
            status="disputed",
        )
        EvidenceLink.objects.create(evidence=evidence, pronunciation_variant=variant)

        def task():
            return self.tasks(kind="pronunciation").data["results"][0]

        result = task()
        self.assertEqual(result["title"], "于 · 文读 · 方案转写 y5")
        for label in (
            "合成样书",
            "原书注音待核",
            "原标音 yü5",
            "未标 IPA",
            "未细分口音",
        ):
            self.assertIn(label, result["summary"])
        self.assertNotIn("未公开", str(result))
        LiteraryRevision.objects.filter(record=record).update(flags=[])
        revised = task()
        self.assertNotIn("原书注音待核", revised["review"]["reasons"])
        self.assertNotEqual(result["revision"], revised["revision"])
        outdated = self.client.post(
            "/curation/actions/",
            {
                "target_type": "pronunciation",
                "target_id": variant.pk,
                "action_type": "review",
                "reason": "合成书证核对",
                "changes": {"status": "reviewed", "revision": result["revision"]},
            },
            format="json",
            HTTP_HOST="api.pxm.example.invalid",
        )
        self.assertEqual(outdated.status_code, 409)
        variant.refresh_from_db()
        self.assertEqual(variant.status, "disputed")
        self.assertFalse(CurationAction.objects.exists())
        BookDisplay.objects.create(scope=self.root, source=LITERARY, anonymous=True)
        self.assertNotIn("合成样书", str(task()))
        DictionaryEdition.objects.filter(pk=edition.pk).update(public=False)
        hidden = task()["summary"]
        self.assertNotIn("来源", hidden)
        self.assertNotIn("原书注音待核", hidden)

    def reading_fixture(self):
        entry = Entry.objects.create(
            usage_dialect=self.local, status="reviewed", summary="帮忙"
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text="央"),
            relation_type="primary",
            status="reviewed",
        )
        return PronunciationVariant.objects.create(
            entry=entry,
            dialect=self.child,
            base_romanization="oeng1",
            ipa="œŋ533",
            ipa_context="connected",
        )

    def test_direct_credit_is_distinct_from_entry_credit_and_same_spelling_different_tone(
        self,
    ):
        item = self.reading_fixture()
        entry = item.entry
        edition = DictionaryEdition.objects.create(
            source="fixture",
            scope=self.root,
            public=True,
            title="合成词条辞书",
            edition="fixture",
        )
        SourceRecord.objects.create(
            edition=edition,
            entry=entry,
            kind="reading",
            headword="央",
            raw={"private": "不应显示"},
            evidence=EvidenceRecord.objects.create(source_type="fieldwork"),
        )
        EntrySense.objects.create(
            entry=entry,
            gloss="示例",
            status="reviewed",
            examples=["合成用例", {"raw": "不应显示"}],
        )
        PronunciationVariant.objects.create(
            entry=entry, dialect=self.child, base_romanization="oeng1", ipa="œŋ13"
        )
        PronunciationVariant.objects.create(
            entry=entry, dialect=self.local, ipa="别处读音"
        )
        PronunciationVariant.objects.create(
            entry=entry, dialect=self.child, ipa="退回标音", status="rejected"
        )
        task = next(
            row
            for row in self.tasks(kind="pronunciation").data["results"]
            if row["id"] == item.pk
        )
        self.assertNotIn("通用", task["title"])
        review = task["review"]
        self.assertNotIn("不应显示", str(task))
        self.assertEqual(review["writing"], "央")
        self.assertEqual(review["gloss"], "帮忙")
        self.assertEqual(review["status"], "draft")
        self.assertEqual(review["plan"], "")
        self.assertEqual(review["original"], "oeng1")
        self.assertEqual(review["ipa"], "œŋ533")
        self.assertEqual(review["examples"], ["合成用例"])
        self.assertEqual(review["sources"], [])
        self.assertEqual(review["entry_sources"], ["合成词条辞书"])
        self.assertEqual(len(review["alternatives"]), 1)
        self.assertIn("IPA œŋ13", review["alternatives"][0])
        edition.public = False
        edition.save()
        self.assertNotIn("合成词条辞书", str(self.tasks(kind="pronunciation").data))

    def test_public_reference_needs_a_single_reading_and_current_word_link(self):
        item = self.reading_fixture()

        def clip(place, **kwargs):
            audio = Recording.objects.create(
                usage_dialect=place,
                status="published",
                visibility=True,
                audio_url="https://example.invalid/fixture.wav",
                **kwargs,
            )
            RecordingEntryLink.objects.create(
                entry=item.entry, recording=audio, status="accepted"
            )
            return audio

        def audio_id():
            rows = self.tasks(kind="pronunciation").data["results"]
            self.assertNotIn("fixture.wav", str(rows))
            return next(t["review"]["recording_id"] for t in rows if t["id"] == item.pk)

        consent = {"publication_consent": "public-display-v1"}
        clip(self.local, **consent)
        clip(self.child)
        clip(self.child, recording_type="example", **consent)
        self.assertIsNone(audio_id())
        audio = clip(self.child, **consent)
        self.assertEqual(audio_id(), audio.pk)
        Recording.objects.filter(pk=audio.pk).update(visibility=False)
        self.assertIsNone(audio_id())
        Recording.objects.filter(pk=audio.pk).update(
            visibility=True, status="withdrawn"
        )
        self.assertIsNone(audio_id())
        Recording.objects.filter(pk=audio.pk).update(status="published")
        PronunciationVariant.objects.create(
            entry=item.entry, dialect=self.child, ipa="œŋ13"
        )
        self.assertIsNone(audio_id())

    def test_reading_decision_rejects_changed_target_and_retains_original_fields(self):
        item = self.reading_fixture()

        def decide(task):
            return self.client.post(
                "/curation/actions/",
                {
                    "target_type": "pronunciation",
                    "target_id": item.pk,
                    "action_type": "review",
                    "reason": "合成资料核对",
                    "changes": {"status": "reviewed", "revision": task["revision"]},
                },
                format="json",
                HTTP_HOST="api.pxm.example.invalid",
            )

        stale = self.tasks(kind="pronunciation").data["results"][0]
        item.status = "disputed"
        item.save()
        self.assertEqual(decide(stale).status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.status, "disputed")
        fresh = self.tasks(kind="pronunciation").data["results"][0]
        result = decide(fresh)
        self.assertEqual(result.status_code, 201, result.data)
        item.refresh_from_db()
        self.assertEqual(
            (item.status, item.base_romanization, item.ipa),
            ("reviewed", "oeng1", "œŋ533"),
        )
        self.assertEqual(self.tasks(kind="pronunciation").data["results"], [])

    def test_incomplete_readings_carry_no_decisions(self):
        entry = Entry.objects.create(usage_dialect=self.local)
        PronunciationVariant.objects.create(entry=entry, dialect=self.local, ipa="a")
        self.assertEqual(
            self.tasks(kind="pronunciation").data["results"][0]["actions"], []
        )

    def test_changed_reading_evidence_blocks_old_decisions_before_audit(self):
        target = self.reading_fixture()
        audio = Recording.objects.create(
            usage_dialect=self.child,
            status="published",
            visibility=True,
            publication_consent="public-display-v1",
            audio_url="https://example.invalid/one.wav",
        )
        link = RecordingEntryLink.objects.create(
            entry=target.entry, recording=audio, status="accepted"
        )

        def card():
            return next(
                row
                for row in self.tasks(kind="pronunciation").data["results"]
                if row["id"] == target.pk
            )

        def decide(row):
            return self.client.post(
                "/curation/actions/",
                {
                    "target_type": "pronunciation",
                    "target_id": target.pk,
                    "action_type": "review",
                    "reason": "合成资料核对",
                    "changes": {"status": "reviewed", "revision": row["revision"]},
                },
                format="json",
                HTTP_HOST="api.pxm.example.invalid",
            )

        def stale(previous):
            self.assertEqual(decide(previous).status_code, 409)
            target.refresh_from_db()
            self.assertEqual(target.status, "draft")
            self.assertFalse(CurationAction.objects.exists())
            current = card()
            self.assertNotEqual(current["revision"], previous["revision"])
            return current

        first = card()
        self.assertEqual(first["review"]["recording_id"], audio.pk)
        second = PronunciationVariant.objects.create(
            entry=target.entry, dialect=self.child, ipa="œŋ13"
        )
        self.assertIsNone(card()["review"]["recording_id"])
        ambiguous = stale(first)

        # A competitor's pronunciation can change without touching the target.
        PronunciationVariant.objects.filter(pk=second.pk).update(ipa="œŋ14")
        changed = stale(ambiguous)
        PronunciationVariant.objects.filter(pk=second.pk).update(status="rejected")
        unique = stale(changed)
        self.assertEqual(unique["review"]["recording_id"], audio.pk)
        Recording.objects.filter(pk=audio.pk).update(
            audio_url="https://example.invalid/two.wav"
        )
        updated = stale(unique)
        self.assertNotIn("two.wav", str(updated))
        Recording.objects.filter(pk=audio.pk).update(visibility=False)
        hidden = stale(updated)
        self.assertIsNone(hidden["review"]["recording_id"])
        Recording.objects.filter(pk=audio.pk).update(visibility=True)
        restored = stale(hidden)
        RecordingEntryLink.objects.filter(pk=link.pk).update(is_current=False)
        unlinked = stale(restored)
        self.assertIsNone(unlinked["review"]["recording_id"])
        PronunciationVariant.objects.create(
            entry=target.entry, dialect=self.local, ipa="a"
        )
        self.assertEqual(card()["revision"], unlinked["revision"])
        self.assertEqual(decide(unlinked).status_code, 201)
        self.assertEqual(CurationAction.objects.count(), 1)

    def test_direct_source_withdrawals_are_part_of_revision(self):
        target = self.reading_fixture()

        def card():
            return self.tasks(kind="pronunciation").data["results"][0]

        def decide(row):
            return self.client.post(
                "/curation/actions/",
                {
                    "target_type": "pronunciation",
                    "target_id": target.pk,
                    "action_type": "review",
                    "reason": "合成书证核对",
                    "changes": {"status": "reviewed", "revision": row["revision"]},
                },
                format="json",
                HTTP_HOST="api.pxm.example.invalid",
            )

        # Two different editions show the same title. Losing one particular
        # source is evidence loss even if the visible byline is unchanged.
        editions = []
        for number in range(2):
            edition = DictionaryEdition.objects.create(
                source="fixture",
                edition=str(number),
                scope=self.root,
                title="同名合成书",
                public=True,
            )
            evidence = EvidenceRecord.objects.create(source_type="fieldwork")
            SourceRecord.objects.create(
                edition=edition,
                entry=target.entry,
                evidence=evidence,
                kind="reading",
                headword="央",
                raw={},
            )
            EvidenceLink.objects.create(evidence=evidence, pronunciation_variant=target)
            editions.append(edition)

        # An entry-only source is not the direct reading proof.
        unrelated = DictionaryEdition.objects.create(
            source="fixture",
            edition="entry-only",
            scope=self.root,
            title="词条资料",
            public=True,
        )
        SourceRecord.objects.create(
            edition=unrelated,
            entry=target.entry,
            evidence=EvidenceRecord.objects.create(source_type="fieldwork"),
            kind="entry",
            headword="央",
            raw={},
        )
        first = card()
        self.assertEqual(first["review"]["sources"], ["同名合成书"])
        DictionaryEdition.objects.filter(pk=unrelated.pk).update(public=False)
        self.assertEqual(first["revision"], card()["revision"])

        def stale(previous):
            self.assertEqual(decide(previous).status_code, 409)
            target.refresh_from_db()
            self.assertEqual(target.status, "draft")
            self.assertFalse(CurationAction.objects.exists())
            current = card()
            self.assertNotEqual(current["revision"], previous["revision"])
            return current

        DictionaryEdition.objects.filter(pk=editions[0].pk).update(public=False)
        second = stale(first)
        self.assertEqual(second["review"]["sources"], first["review"]["sources"])
        DictionaryEdition.objects.filter(pk=editions[1].pk).update(public=False)
        third = stale(second)
        self.assertEqual(third["review"]["sources"], [])
        self.assertEqual(decide(third).status_code, 201)
        self.assertEqual(CurationAction.objects.count(), 1)

    def test_revision_includes_unshown_peers_without_per_row_queries(self):
        target = self.reading_fixture()
        peers = [
            PronunciationVariant.objects.create(
                entry=target.entry, dialect=self.child, ipa=f"a{i}"
            )
            for i in range(12)
        ]

        def get_target():
            return next(
                row
                for row in self.tasks(kind="pronunciation").data["results"]
                if row["id"] == target.pk
            )

        previous = get_target()
        self.assertEqual(len(previous["review"]["alternatives"]), 5)
        PronunciationVariant.objects.filter(pk=peers[-1].pk).update(ipa="b")
        fresh = get_target()
        self.assertEqual(previous["review"], fresh["review"])
        self.assertNotEqual(previous["revision"], fresh["revision"])
