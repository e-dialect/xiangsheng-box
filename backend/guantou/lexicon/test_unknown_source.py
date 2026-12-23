from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from guantou.v2_serializers import EvidenceRecordSerializer
from .models import BookDisplay, SourceRecord, SourceSenseAnchor
from .reader import ReaderPage
from .testing import add_test_localities
from .views import citation


class UnknownSourceTests(TestCase):
    def test_unknown_definition_stays_whole_in_public_entry_and_anchor(self):
        add_test_localities()
        path = Path(self.enterContext(TemporaryDirectory())) / "input.csv"
        gloss = "①第一义。②第二义。●补充资料◆原文‖备注"
        path.write_text(f"id,词条,释义\n1,甲,{gloss}\n")
        for _ in range(2):
            call_command(
                "import_hinghwa_lexicon",
                unknown=path,
                edition="synthetic",
                apply=True,
                publish=True,
                stdout=StringIO(),
            )
        row = SourceRecord.objects.get(edition__source="unknown")
        sense = row.entry.senses.get()
        self.assertEqual(sense.gloss, gloss)
        with self.subTest("public"):
            response = self.client.get(f"/entries/{row.entry_id}/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["summary"], gloss)
            self.assertEqual(response.json()["senses"][0]["gloss"], gloss)
        with self.subTest("reader"):
            page = ReaderPage(None, "entry", row.entry_id, 1, 20, None)
            fields, passage, examples = page.sense_data(
                sense, [row], row.headword, set()
            )
            self.assertEqual(passage.text, gloss)
            self.assertEqual(
                fields["sources"], [{"source_sense_number": 1, **citation(row)}]
            )
            self.assertEqual(examples, [])
        with self.subTest("anchor"):
            anchor = SourceSenseAnchor.objects.get(record=row)
            self.assertEqual(anchor.gloss, gloss)
            self.assertEqual(anchor.sense_id, sense.pk)

    def test_explicit_unknown_batch(self):
        add_test_localities()
        path = Path(self.enterContext(TemporaryDirectory())) / "input.csv"

        def run(**options):
            call_command(
                "import_hinghwa_lexicon",
                unknown=path,
                edition="internal-batch",
                stdout=StringIO(),
                **options,
            )

        path.write_text("id,词条,释义,作者\n1,甲,例,乙\n")
        with self.assertRaises(CommandError):
            run(apply=True)
        path.write_text("id,词条,释义\n1,甲,合成例\n")
        run()
        self.assertFalse(
            SourceRecord.objects.filter(edition__source="unknown").exists()
        )
        run(apply=True)
        run(apply=True)
        row = SourceRecord.objects.get(edition__source="unknown")
        self.assertFalse(row.entry.visibility)
        self.assertFalse(BookDisplay.objects.filter(source="unknown").exists())
        self.assertEqual(citation(row)["source"]["title"], "来源不详")
        self.assertEqual(citation(row)["source"]["edition"], "")
        data = EvidenceRecordSerializer(row.evidence).data
        self.assertEqual(data["citation"], "来源不详")
        self.assertEqual(data["source_type"], "archive")
        self.assertIsNone(data["contributor"])
        run(apply=True, publish=True)
        response = self.client.get("/evidence-records/", {"entry_id": row.entry_id})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["citation"], "来源不详")
        self.assertNotIn("internal-batch", response.content.decode())

    def test_hidden_book_and_personal_statement_are_distinct(self):
        from django.contrib.auth.models import User
        from guantou.models import Entry, EvidenceRecord, EvidenceLink
        from .sources import DICTIONARY, SOURCES
        from .credits import ANONYMOUS

        add_test_localities()
        from .management.commands.import_hinghwa_lexicon import dialects

        root = dialects()["莆仙"]
        BookDisplay.objects.create(scope=root, source=DICTIONARY, anonymous=True)
        person = User.objects.create_user("fixture-author")
        entry = Entry.objects.create(summary="合成词", usage_dialect=root)
        for kind, label, meta in [
            (
                "book",
                SOURCES[DICTIONARY] + " · 第9页",
                {"dictionary_source": DICTIONARY},
            ),
            ("user_statement", "个人投稿", {}),
        ]:
            proof = EvidenceRecord.objects.create(
                source_type=kind,
                citation=label,
                contributor=person,
                source_metadata=meta,
            )
            EvidenceLink.objects.create(evidence=proof, entry=entry)
        response = self.client.get("/evidence-records/", {"entry_id": entry.pk})
        self.assertEqual(response.status_code, 200)
        records = {x["source_type"]: x for x in response.json()["results"]}
        self.assertEqual(records["book"]["citation"], ANONYMOUS)
        self.assertEqual(records["book"]["source_metadata"], {})
        self.assertIsNone(records["book"]["contributor"])
        self.assertEqual(records["user_statement"]["contributor"]["id"], person.pk)
        self.assertEqual(records["user_statement"]["citation"], "个人投稿")
        self.assertIn(
            SOURCES[DICTIONARY],
            EvidenceRecord.objects.get(source_type="book", contributor=person).citation,
        )
