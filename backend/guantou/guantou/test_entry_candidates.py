from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from lexicon.models import DictionaryEdition, SourceRecord

from .models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceRecord,
    PronunciationVariant,
    WritingForm,
)


@override_settings(BOX_STATION_ROOTS={"example": "甲域"})
class CandidateTests(TestCase):
    path = "/entries/dedup-candidates/"

    def setUp(self):
        self.owner = User.objects.create(
            username="synthetic", is_staff=True, is_superuser=True
        )
        self.client.force_login(self.owner)
        self.region = Dialect.objects.create(name="甲域", code="甲域")
        self.other = Dialect.objects.create(name="乙域", code="乙域")

    def entry(self, region=None, text="圆灯", *, status="reviewed", visibility=True):
        entry = Entry.objects.create(
            usage_dialect=region or self.region,
            created_by=self.owner,
            summary="不应外传的备注",
            status=status,
            visibility=visibility,
        )
        EntryWriting.objects.create(
            entry=entry,
            relation_type="primary",
            status="reviewed",
            writing=WritingForm.objects.create(text=text),
        )
        return entry

    def page(self, text="圆灯", dialect="all", **params):
        response = self.client.get(
            self.path,
            {"writing": text, "dialect": dialect, **params},
            HTTP_X_BOX_STATION="example",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def find(self, text="圆灯", dialect="all"):
        return self.page(text, dialect)["results"]

    def test_cursor_recalls_later_public_homographs(self):
        earlier = [self.entry() for _ in range(12)]
        self.entry(visibility=False)
        self.entry(self.other)
        final = self.entry()
        PronunciationVariant.objects.create(
            entry=final,
            dialect=self.region,
            status="reviewed",
            base_romanization="lám2 deng1",
        )
        first = self.page()
        self.assertEqual(
            [row["id"] for row in first["results"]], [row.pk for row in earlier]
        )
        self.assertEqual(first["next_cursor"], str(earlier[-1].pk))
        second = self.page(after=first["next_cursor"])
        self.assertEqual([row["id"] for row in second["results"]], [final.pk])
        self.assertEqual(second["results"][0]["sounds"], ["lamdeng"])
        self.assertIsNone(second["next_cursor"])
        for cursor in ["-1", "not-a-cursor", "9223372036854775808"]:
            self.assertEqual(
                self.client.get(
                    self.path, {"writing": "圆灯", "after": cursor}
                ).status_code,
                400,
            )

    def test_alternate_form_only_returns_reviewed_keys_and_exact_concepts(self):
        entry = self.entry()
        alias = EntryWriting.objects.create(
            entry=entry,
            status="reviewed",
            relation_type="alternate",
            writing=WritingForm.objects.create(text="圓燈", normalized_text="圆灯甲"),
        )
        for region, status, spelling in [
            (self.region, "reviewed", "lám2 deng1"),
            (self.region, "draft", "not2"),
            (self.other, "reviewed", "external7"),
        ]:
            PronunciationVariant.objects.create(
                entry=entry, dialect=region, status=status, base_romanization=spelling
            )
        for n, (status, relation) in enumerate(
            [("reviewed", "exact"), ("draft", "exact"), ("reviewed", "related")], 1
        ):
            sense = EntrySense.objects.create(
                entry=entry, status=status, gloss="未处理", sense_number=n
            )
            EntrySenseConcept.objects.create(
                sense=sense,
                relation_type=relation,
                concept=Concept.objects.create(code=f"demo{n}", label=f"概念{n}"),
            )
        result = self.find("圓燈")
        self.assertEqual(self.find("圆灯甲"), result)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["writing"], "圆灯")
        self.assertEqual(result[0]["sounds"], ["lamdeng"])
        self.assertEqual(result[0]["concepts"], ["概念1"])
        self.assertNotIn("备注", str(result))
        alias.is_current = False
        alias.save()
        self.assertEqual(self.find("圓燈"), [])
        self.assertEqual(Entry.objects.count(), 1)

    def test_no_privileged_results_hidden_source_or_scope_expansion(self):
        self.entry(visibility=False)
        self.entry(status="draft")
        self.entry(self.other)
        hidden = self.entry()
        source = DictionaryEdition.objects.create(
            scope=self.region,
            source="sample",
            title="隐藏",
            edition="example",
            checksum="x",
            public=False,
        )
        SourceRecord.objects.create(
            entry=hidden,
            edition=source,
            source_key="sample",
            kind="entry",
            raw={},
            evidence=EvidenceRecord.objects.create(source_type="book"),
        )
        self.assertEqual(self.find(), [])
        public = self.entry()
        other = self.entry()
        self.assertEqual([row["id"] for row in self.find()], [public.pk, other.pk])
        self.assertEqual(self.find(dialect="乙域"), [])
        self.assertEqual(self.find(dialect="missing"), [])
        self.assertEqual(self.find("圆"), [])
        self.assertEqual(self.client.get(self.path).status_code, 400)
        self.assertEqual(
            self.client.get(self.path, {"writing": "字" * 161}).status_code, 400
        )
