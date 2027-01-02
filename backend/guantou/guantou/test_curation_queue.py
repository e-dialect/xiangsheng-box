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
        BookDisplay.objects.create(scope=self.root, source=LITERARY, anonymous=True)
        self.assertNotIn("合成样书", task()["summary"])
        DictionaryEdition.objects.filter(pk=edition.pk).update(public=False)
        hidden = task()["summary"]
        self.assertNotIn("来源", hidden)
        self.assertNotIn("原书注音待核", hidden)
