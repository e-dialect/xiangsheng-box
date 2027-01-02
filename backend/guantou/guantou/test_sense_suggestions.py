from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from lexicon.anchors import address
from lexicon.example_index import example_text, source_digest
from lexicon.models import (
    DictionaryEdition,
    SourceRecord,
    SourceSenseAnchor,
    SourceExample,
)
from lexicon.sources import LEGACY
from siteconfig.stations import root_for
from .legacy_import import build_review_candidates
from .models import (
    CurationAction,
    CuratorGrant,
    Dialect,
    Entry,
    EntryBookmark,
    EntrySense,
    EntryWriting,
    EvidenceRecord,
    EvidenceLink,
    LegacyReviewCandidate,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    WritingForm,
)


class SenseSuggestionTests(APITestCase):
    host = "api.pxm.example.invalid"
    text = "①模拟甲：测试～。②模拟乙。"

    def setUp(self):
        self.root = root_for("pxm")
        self.outside = Dialect.objects.create(name="外地", code="outside")
        self.user = User.objects.create_user("editor")
        self.grant = CuratorGrant.objects.create(
            user=self.user,
            role="lexical_curator",
            granted_by=User.objects.create_superuser("grantor"),
            reason="合成验收",
        )
        self.client.force_authenticate(self.user)
        self.entry = Entry.objects.create(summary=self.text, usage_dialect=self.root)
        self.sense = EntrySense.objects.create(entry=self.entry, gloss=self.text)
        EntryWriting.objects.create(
            entry=self.entry,
            writing=WritingForm.objects.create(text="样字"),
            relation_type="primary",
        )
        self.reading = PronunciationVariant.objects.create(
            entry=self.entry, dialect=self.root, ipa="a"
        )
        self.candidate = self.propose(1)
        self.edition = DictionaryEdition.objects.create(
            source=LEGACY, scope=self.root, public=True, title="测试甲书", edition="v1"
        )
        evidence = EvidenceRecord.objects.create(
            source_type="legacy", original_gloss=self.text
        )
        self.link = EvidenceLink.objects.create(
            sense=self.sense, evidence=evidence, relation_type="submitted"
        )
        self.record = SourceRecord.objects.create(
            edition=self.edition,
            evidence=evidence,
            entry=self.entry,
            kind="entry",
            headword="样字",
            owns_entry=False,
            raw={"private": "内部来源"},
        )
        for i, gloss in enumerate(["模拟甲", "模拟乙。"], 1):
            SourceSenseAnchor.objects.create(
                record=self.record,
                number=i,
                gloss=gloss,
                code=address(self.record, i, gloss),
            )
        example = example_text("测试～。", "样字", "usage")
        example.save()
        self.example = SourceExample.objects.create(
            record=self.record,
            source_sense_number=1,
            position=1,
            fragment="测试～。",
            example=example,
            parser_version=1,
            input_digest=source_digest(self.record),
            review_flags=["unaligned"],
        )

    def propose(self, n):
        payload = build_review_candidates(
            [dict(id=n, word="样字", definition=self.text)], []
        )[0]["payload"]
        row = LegacyReviewCandidate.objects.create(
            source_system="fixture",
            candidate_type="sense_segmentation",
            candidate_key=f"word:{n}",
            primary_entry=self.entry,
            payload=payload,
        )
        row.entries.add(self.entry)
        return row

    def tasks(self, **options):
        return self.client.get(
            "/curation/tasks/",
            dict(kind="legacy_candidate", **options),
            HTTP_HOST=self.host,
        ).data

    def card(self):
        return self.tasks()["results"][0]["suggestion"]

    def decide(self, version, status="accepted", **updates):
        return self.client.post(
            "/curation/actions/",
            {
                "action_type": "resolve_legacy",
                "target_type": "legacy_candidate",
                "target_id": self.candidate.pk,
                "changes": dict(status=status, suggestion_version=version, **updates),
                "reason": "按编号核对分义",
            },
            format="json",
            HTTP_HOST=self.host,
        )

    def test_apply_numbered_senses_keeps_entry_evidence_and_audio(self):
        clip = RecordingEntryLink.objects.create(
            recording=Recording.objects.create(usage_dialect=self.root),
            entry=self.entry,
        )
        mark = EntryBookmark.objects.create(user=self.user, entry=self.entry)
        row = self.tasks()["results"][0]
        card = row["suggestion"]
        self.assertEqual(row["title"], "样字 · 建议分义")
        self.assertEqual(card["original_gloss"], self.text)
        self.assertEqual(card["sources"], ["测试甲书"])
        self.assertEqual(card["proposed_senses"], ["模拟甲", "模拟乙。"])
        self.assertEqual(card["examples"], ["义项 1 · 测试～"])
        self.assertIn("/a/", card["readings"][0])
        self.assertNotIn("内部来源", str(row))
        self.assertNotIn("word:1", str(row))
        self.assertTrue(card["reviewable"], card)
        result = self.decide(card["version"])
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.decide(card["version"]).status_code, 409)
        self.assertEqual(self.tasks()["results"], [])
        self.assertEqual(CurationAction.objects.get().grant_id, self.grant.pk)
        self.assertEqual(
            result.data["before_snapshot"]["senses"][0]["gloss"], self.text
        )
        self.assertEqual(len(result.data["after_snapshot"]["senses"]), 2)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.summary, self.text)
        self.assertEqual(self.entry.status, "draft")
        self.assertEqual(
            list(self.entry.senses.values_list("gloss", flat=True)),
            card["proposed_senses"],
        )
        self.assertEqual(self.entry.senses.first().pk, self.sense.pk)
        for obj in [self.link, mark, clip, self.example]:
            obj.refresh_from_db()
        self.assertEqual(self.example.sense_id, self.sense.pk)
        self.assertEqual(self.link.sense_id, self.sense.pk)
        self.assertEqual(clip.entry_id, self.entry.pk)
        self.assertEqual(mark.entry_id, self.entry.pk)
        self.assertEqual(
            self.record.sense_anchors.filter(sense__isnull=False).count(), 2
        )
        self.client.force_authenticate(None)
        detail = self.client.get(f"/entries/{self.entry.pk}/", HTTP_HOST=self.host)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(
            [s["gloss"] for s in detail.data["senses"]], card["proposed_senses"]
        )

    def test_revision_does_not_claim_exact_book_alignment(self):
        version = self.card()["version"]
        for invalid in (["甲", "甲"], ["甲"], [None, "乙"]):
            self.assertEqual(
                self.decide(version, proposed_senses=invalid).status_code, 400
            )
        self.assertFalse(CurationAction.objects.exists())
        self.assertEqual(
            self.decide(version, proposed_senses=["甲修订", "模拟乙。"]).status_code,
            201,
        )
        self.assertEqual(self.entry.senses.first().gloss, "甲修订")
        self.assertIsNone(self.record.sense_anchors.get(number=1).sense_id)
        self.assertIsNotNone(self.record.sense_anchors.get(number=2).sense_id)

    def test_reject_records_reason_without_touching_entry(self):
        res = self.decide(self.card()["version"], "rejected")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(self.entry.senses.get().gloss, self.text)
        self.assertEqual(self.tasks()["results"], [])
        self.assertEqual(CurationAction.objects.get().reason, "按编号核对分义")

    def test_material_change_or_withdrawal_refuses_stale_decision(self):
        version = self.card()["version"]
        PronunciationVariant.objects.filter(pk=self.reading.pk).update(ipa="b")
        self.assertEqual(self.decide(version).status_code, 409)
        version = self.card()["version"]
        DictionaryEdition.objects.update(public=False)
        self.assertEqual(self.tasks()["results"], [])
        self.assertEqual(self.decide(version).status_code, 409)
        DictionaryEdition.objects.update(public=True)
        Entry.objects.filter(pk=self.entry.pk).update(visibility=False)
        self.assertEqual(self.tasks()["results"], [])
        self.assertEqual(self.decide(version).status_code, 409)
        self.assertFalse(CurationAction.objects.exists())

    def test_incomplete_changed_or_pinned_cannot_be_accepted(self):
        version = self.card()["version"]
        self.candidate.payload.pop("segments")
        self.candidate.save()
        row = self.tasks()["results"][0]
        self.assertEqual(row["actions"], [])
        self.assertTrue(row["suggestion"]["incomplete_reason"])
        self.assertEqual(self.decide(version).status_code, 409)
        second = self.propose(2)
        self.candidate = second
        version = self.card()["version"]
        RecordingEntryLink.objects.create(
            recording=Recording.objects.create(usage_dialect=self.root),
            entry=self.entry,
            sense=self.sense,
        )
        self.assertFalse(self.card()["reviewable"])
        self.assertEqual(self.decide(version).status_code, 409)
        self.assertFalse(CurationAction.objects.exists())

    def test_scope_mixed_sources_and_role_rechecked(self):
        version = self.card()["version"]
        outsider = Entry.objects.create(usage_dialect=self.outside)
        self.candidate.entries.add(outsider)
        self.assertEqual(self.tasks()["results"], [])
        self.assertEqual(self.decide(version).status_code, 409)
        self.candidate.entries.remove(outsider)
        self.grant.delete()
        self.assertEqual(self.decide(version).status_code, 403)
        self.assertFalse(CurationAction.objects.exists())

    def test_local_filter_keeps_authorized_located_proposals_only(self):
        local = Dialect.objects.create(parent=self.root, name="甲地", code="a")
        sibling = Dialect.objects.create(parent=self.root, name="乙地", code="b")
        self.entry.usage_dialect = local
        self.entry.save(update_fields=["usage_dialect"])
        ambiguous = LegacyReviewCandidate.objects.create(
            source_system="fixture",
            candidate_type="sense_segmentation",
            candidate_key="unlocated",
        )
        other_entry = Entry.objects.create(usage_dialect=sibling)
        other = LegacyReviewCandidate.objects.create(
            source_system="fixture",
            candidate_type="sense_segmentation",
            candidate_key="other",
            primary_entry=other_entry,
        )
        other.entries.add(other_entry)
        self.assertEqual(
            [
                t["id"]
                for t in self.tasks(dialect_prefix=local.qualified_code)["results"]
            ],
            [self.candidate.pk],
        )
        self.assertEqual(
            [
                t["id"]
                for t in self.tasks(dialect_prefix=sibling.qualified_code)["results"]
            ],
            [other.pk],
        )
        # The same site-wide authorization still excludes unlocated
        # candidates; the general site can show them under all regions.
        self.assertNotIn(ambiguous.pk, [t["id"] for t in self.tasks()["results"]])
        general = self.client.get("/curation/tasks/", {"kind": "legacy_candidate"})
        self.assertIn(ambiguous.pk, [t["id"] for t in general.data["results"]])
        general_local = self.client.get(
            "/curation/tasks/",
            {"kind": "legacy_candidate", "dialect_prefix": local.qualified_code},
        )
        self.assertEqual(
            [t["id"] for t in general_local.data["results"]], [self.candidate.pk]
        )
        outsider = Entry.objects.create(usage_dialect=self.outside)
        self.candidate.entries.add(outsider)
        self.assertEqual(self.tasks(dialect_prefix=local.qualified_code)["results"], [])

    def test_page_bounded_before_hydration(self):
        ids = [self.candidate.pk] + [self.propose(n).pk for n in range(2, 15)]
        with CaptureQueriesContext(connection) as one:
            self.tasks(limit=1)
        with CaptureQueriesContext(connection) as twelve:
            first = self.tasks(limit=12)
        self.assertEqual(len(one), len(twelve))
        second = self.tasks(limit=12, cursor=first["next_cursor"])
        self.assertEqual(
            [t["id"] for t in first["results"] + second["results"]], ids[::-1]
        )
        self.assertEqual(
            self.tasks(dialect_prefix=self.outside.qualified_code)["results"], []
        )

    def test_failed_audit_rolls_back_whole_decision(self):
        from unittest.mock import patch

        version = self.card()["version"]
        with patch.object(
            CurationAction.objects, "create", side_effect=RuntimeError("fixture")
        ):
            from .v2_governance import perform_curation_action

            with self.assertRaisesRegex(RuntimeError, "fixture"):
                perform_curation_action(
                    self.user,
                    {
                        "action_type": "resolve_legacy",
                        "target_type": "legacy_candidate",
                        "target_id": self.candidate.pk,
                        "reason": "按编号核对分义",
                        "changes": {
                            "status": "accepted",
                            "suggestion_version": version,
                        },
                    },
                    station_scope=self.root.descendant_ids(),
                )
        self.assertEqual(self.card()["version"], version)
        self.assertEqual(self.entry.senses.get().gloss, self.text)
        self.assertFalse(self.record.sense_anchors.filter(sense__isnull=False).exists())
        self.example.refresh_from_db()
        self.assertIsNone(self.example.sense_id)
        self.assertEqual(self.example.review_flags, ["unaligned"])

    def test_admin_workbench_uses_same_projection_and_decision(self):
        from django.urls import reverse

        version = self.card()["version"]
        self.client.force_login(self.grant.granted_by)
        url = reverse("admin:guantou_curation_workbench") + "?kind=legacy_candidate"
        response = self.client.get(url, HTTP_HOST=self.host)
        self.assertContains(response, version)
        self.assertContains(response, "样字 · 建议分义")
        self.assertNotContains(response, "word:1")
        result = self.client.post(
            url,
            {
                "target_id": self.candidate.pk,
                "status": "accepted",
                "revision": version,
                "reason": "核实编号分义",
            },
            HTTP_HOST=self.host,
        )
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.entry.senses.count(), 2)

    def test_hidden_extra_reading_does_not_cross_station(self):
        PronunciationVariant.objects.create(
            entry=self.entry, dialect=self.outside, ipa="away"
        )
        card = self.card()
        self.assertNotIn("away", str(card))
        self.assertEqual(self.decide(card["version"]).status_code, 201)
        self.entry.usage_dialect = self.outside
        self.entry.save()
        action_id = CurationAction.objects.get().pk
        self.assertEqual(
            self.client.get(
                f"/curation/actions/{action_id}/", HTTP_HOST=self.host
            ).status_code,
            404,
        )
