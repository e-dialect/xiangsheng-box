from datetime import timedelta
from urllib.parse import urlsplit

from files.recording_media import media_url
from audit.models import ObjectChangeLog

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from user.models import UserInfo

from .models import (
    Concept,
    CuratorGrant,
    Dialect,
    DialectCircle,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    LegacyReviewCandidate,
    PronunciationVariant,
    Recording,
    RecordingMedia,
    RecordingEntryLink,
    UsageAttestation,
    WritingForm,
)


class EntryFirstApiTests(TestCase):
    def setUp(self):
        DialectCircle.objects.all().delete()
        Dialect.objects.all().delete()
        self.owner = User.objects.create_user(username="owner", password="pw")
        self.other = User.objects.create_user(username="other", password="pw")
        self.root = Dialect.objects.create(name="闽语", code="闽")
        self.group = Dialect.objects.create(
            name="莆仙方言", code="莆仙", parent=self.root
        )
        self.city = Dialect.objects.create(name="城里", code="城里", parent=self.group)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def make_entry(self, summary, writing, *, dialect=None, owner=None):
        entry = Entry.objects.create(
            summary=summary,
            identity_note=summary,
            usage_dialect=dialect or self.group,
            created_by=owner or self.owner,
        )
        sense = EntrySense.objects.create(
            entry=entry,
            gloss=summary,
            created_by=owner or self.owner,
        )
        form = WritingForm.objects.create(
            text=writing,
            normalized_text=writing,
            form_type=WritingForm.FormType.ORTHOGRAPHIC,
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=form,
            relation_type=EntryWriting.RelationType.PRIMARY,
            created_by=owner or self.owner,
        )
        return entry, sense

    @override_settings(BOX_STATION_ROOTS={"pxm": "闽.莆仙"})
    def test_scoped_corrections_check_source_and_destination(self):
        local, _ = self.make_entry("资料甲", "甲")
        # Use a free sense number on the destination so uniqueness cannot mask a scope error.
        sense = EntrySense.objects.create(
            entry=local, sense_number=2, gloss="资料甲二", created_by=self.owner
        )
        other, _ = self.make_entry("他人资料", "乙", owner=self.other)
        outside = Dialect.objects.create(name="外区", code="外区")
        foreign, _ = self.make_entry("资料丙", "丙", dialect=outside)
        reading = PronunciationVariant.objects.create(
            entry=local,
            dialect=self.city,
            ipa="a",
            status="draft",
            created_by=self.owner,
        )
        reading_path = f"/pronunciation-variants/{reading.pk}/"
        sense_path = f"/entry-senses/{sense.pk}/"

        def patch(path, **data):
            return self.client.patch(
                path, data, format="json", HTTP_X_BOX_STATION="pxm"
            )

        for path in (sense_path, reading_path):
            with self.subTest(path=path):
                self.assertEqual(patch(path, entry_id=foreign.pk).status_code, 403)
                self.assertEqual(patch(path, entry_id=other.pk).status_code, 403)
        self.assertEqual(patch(reading_path, dialect_id=outside.pk).status_code, 403)
        sense.refresh_from_db()
        reading.refresh_from_db()
        self.assertEqual(sense.entry_id, local.pk)
        self.assertEqual(
            (reading.entry_id, reading.dialect_id), (local.pk, self.city.pk)
        )

        # A partial update without IDs still has the entry and reading's original scope.
        self.assertEqual(patch(sense_path, gloss="修订").status_code, 200)
        self.assertEqual(patch(reading_path, ipa="b").status_code, 200)
        self.assertEqual(patch(reading_path, dialect_id=self.group.pk).status_code, 200)
        reading.refresh_from_db()
        self.assertEqual((reading.dialect_id, reading.ipa), (self.group.pk, "b"))

    def test_search_keeps_homographs_separate_and_supports_advanced_filters(self):
        walking, walking_sense = self.make_entry("行走的行", "行")
        banking, _ = self.make_entry("银行的行", "行")
        walk = Concept.objects.create(code="WALK", label="步行")
        EntrySenseConcept.objects.create(
            sense=walking_sense,
            concept=walk,
            created_by=self.owner,
        )
        PronunciationVariant.objects.create(
            entry=walking,
            dialect=self.city,
            ipa="hiŋ2",
            surface_romanization="hing2",
            created_by=self.owner,
        )
        recording = Recording.objects.create(
            audio_url="https://example.test/walk.mp3",
            usage_dialect=self.city,
            recorder=self.owner,
            original_gloss="行走",
            visibility=True,
        )
        RecordingEntryLink.objects.create(
            recording=recording,
            entry=walking,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            created_by=self.owner,
        )
        evidence = EvidenceRecord.objects.create(
            source_type=EvidenceRecord.SourceType.BOOK,
            original_writing="行",
            citation="方言词典",
            contributor=self.owner,
        )
        EvidenceLink.objects.create(evidence=evidence, entry=banking)

        response = self.client.get("/entries/", {"search": "行"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(
            {item["summary"] for item in response.data["results"]},
            {"行走的行", "银行的行"},
        )
        self.assertEqual(
            {item["id"] for item in response.data["results"]},
            {walking.id, banking.id},
        )
        walk_result = next(
            item for item in response.data["results"] if item["id"] == walking.id
        )
        bank_result = next(
            item for item in response.data["results"] if item["id"] == banking.id
        )
        self.assertFalse(walk_result["needs_audio"])
        self.assertTrue(bank_result["needs_audio"])

        cases = (
            ({"concept": "WALK"}, {walking.id}),
            ({"ipa": "hiŋ"}, {walking.id}),
            ({"romanization": "hing"}, {walking.id}),
            ({"source_type": "book"}, {banking.id}),
            ({"source": "方言词典"}, {banking.id}),
            ({"has_recording": "false"}, {banking.id}),
            (
                {"dialect_id": self.city.id, "dialect_scope": "exact"},
                {walking.id},
            ),
            (
                {"dialect_id": self.group.id, "dialect_scope": "exact"},
                {walking.id, banking.id},
            ),
            (
                {"dialect_id": self.group.id, "dialect_scope": "subtree"},
                {walking.id, banking.id},
            ),
        )
        for params, expected in cases:
            with self.subTest(params=params):
                filtered = self.client.get("/entries/", params)
                self.assertEqual(filtered.status_code, 200)
                self.assertEqual(
                    {item["id"] for item in filtered.data["results"]}, expected
                )

    def test_blank_pronunciation_filters_do_not_require_a_variant(self):
        entry, _ = self.make_entry("尚未标注读音", "行", dialect=self.city)
        response = self.client.get(
            "/entries/",
            {
                "ipa": "   ",
                "romanization": "   ",
                "dialect_id": self.city.id,
                "dialect_scope": "exact",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data["results"]], [entry.id])

    def test_pronunciation_filters_match_one_variant_not_two_readings(self):
        split, _ = self.make_entry("不同读法不能拼接", "甲")
        matching, _ = self.make_entry("同一读法同时符合", "乙")
        for entry, ipa, base, surface in (
            (split, "hiŋ2", "other", ""),
            (split, "other", "hing2", ""),
            (matching, "hiŋ2", "", "hing2"),
        ):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=self.city,
                ipa=ipa,
                base_romanization=base,
                surface_romanization=surface,
                created_by=self.owner,
            )
        response = self.client.get("/entries/", {"ipa": "hiŋ", "romanization": "hing"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.data["results"]], [matching.id]
        )
        for params in ({"ipa": "hiŋ"}, {"romanization": "hing"}):
            with self.subTest(params=params):
                response = self.client.get("/entries/", params)
                self.assertEqual(
                    {item["id"] for item in response.data["results"]},
                    {split.id, matching.id},
                )

    def test_pronunciation_filter_stays_in_selected_dialect_scope(self):
        entry, _ = self.make_entry("有多个地区读音", "行", dialect=self.city)
        elsewhere = Dialect.objects.create(name="另一区", code="另区", parent=self.root)
        PronunciationVariant.objects.create(
            entry=entry,
            dialect=elsewhere,
            ipa="hiŋ2",
            base_romanization="hing2",
            created_by=self.owner,
        )
        for params in (
            {"ipa": "hiŋ"},
            {"romanization": "hing"},
            {"ipa": "hiŋ", "romanization": "hing"},
        ):
            with self.subTest(params=params):
                for scope in ("exact", "subtree"):
                    response = self.client.get(
                        "/entries/",
                        {
                            **params,
                            "dialect_id": self.city.id,
                            "dialect_scope": scope,
                        },
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data["count"], 0)
                response = self.client.get(
                    "/entries/",
                    {
                        **params,
                        "dialect_id": elsewhere.id,
                        "dialect_scope": "exact",
                    },
                )
                self.assertEqual(
                    [item["id"] for item in response.data["results"]], [entry.id]
                )
        # A region-only search must keep its broader entry/recording/attestation semantics.
        response = self.client.get(
            "/entries/", {"dialect_id": self.city.id, "dialect_scope": "exact"}
        )
        self.assertEqual([item["id"] for item in response.data["results"]], [entry.id])

    def test_pronunciation_scope_includes_descendants_and_deduplicates(self):
        entry, _ = self.make_entry("下级地区的多种读法", "行")
        for base, surface in (("hing2", ""), ("", "hing3")):
            PronunciationVariant.objects.create(
                entry=entry,
                dialect=self.city,
                ipa="hiŋ2",
                base_romanization=base,
                surface_romanization=surface,
                created_by=self.owner,
            )
        params = {"dialect_id": self.group.id, "ipa": " hiŋ ", "romanization": " hing "}
        response = self.client.get("/entries/", {**params, "dialect_scope": "subtree"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual([item["id"] for item in response.data["results"]], [entry.id])
        response = self.client.get("/entries/", {**params, "dialect_scope": "exact"})
        self.assertEqual(response.data["count"], 0)

    def test_concepts_find_related_entries_without_merging_them(self):
        walking, walking_sense = self.make_entry("步行", "行")
        running, running_sense = self.make_entry("奔跑", "走")
        walk = Concept.objects.create(code="WALK", label="步行")
        run = Concept.objects.create(code="RUN", label="奔跑")
        EntrySenseConcept.objects.create(sense=walking_sense, concept=walk)
        EntrySenseConcept.objects.create(sense=running_sense, concept=run)

        walk_response = self.client.get("/entries/", {"concept": "WALK"})
        run_response = self.client.get("/entries/", {"concept": "RUN"})

        self.assertEqual(walk_response.data["results"][0]["id"], walking.id)
        self.assertEqual(run_response.data["results"][0]["id"], running.id)
        self.assertNotEqual(walking.id, running.id)

    def test_progressive_entry_and_pronunciation_submission_keep_identity(self):
        first = self.client.post(
            "/entries/",
            {
                "summary": " 行走的行 ",
                "initial_writing": " 行 ",
                "usage_dialect_id": self.group.id,
            },
            format="json",
        )
        second = self.client.post(
            "/entries/",
            {
                "summary": "银行的行",
                "initial_writing": "行",
                "usage_dialect_id": self.group.id,
            },
            format="json",
        )

        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertNotEqual(first.data["id"], second.data["id"])
        self.assertEqual(first.data["summary"], "行走的行")
        self.assertEqual(first.data["evidence_count"], 1)
        self.assertTrue(first.data["needs_audio"])
        walk = Concept.objects.create(code="WALK", label="步行")
        sense = self.client.post(
            "/entry-senses/",
            {
                "entry_id": first.data["id"],
                "sense_number": 2,
                "gloss": "可以通往",
                "concept_ids": [walk.id],
            },
            format="json",
        )
        pronunciation = self.client.post(
            "/pronunciation-variants/",
            {
                "entry_id": first.data["id"],
                "dialect_id": self.city.id,
                "ipa": "hiŋ2",
                "surface_romanization": "hing2",
            },
            format="json",
        )

        self.assertEqual(sense.status_code, 201, sense.data)
        self.assertEqual(sense.data["concepts"][0]["code"], "WALK")
        self.assertEqual(pronunciation.status_code, 201, pronunciation.data)
        self.assertEqual(pronunciation.data["entry"]["id"], first.data["id"])
        self.assertEqual(
            Entry.objects.filter(entry_writings__writing__text="行").count(), 2
        )

    def test_recording_minimum_submission_creates_draft_entry_link_and_evidence(self):
        response = self.client.post(
            "/recordings/",
            {
                "audio_url": media_url(
                    RecordingMedia.objects.create(
                        owner=self.owner, content=b"sound", duration_ms=800
                    ).pk
                ),
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
                "usage_dialect_id": self.group.id,
                "original_gloss": " 表示害怕的意思 ",
                "original_writing": " 惊 ",
                "original_pronunciation": " kiaⁿ2 ",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["evidence_count"], 1)
        recording = Recording.objects.get(pk=response.data["id"])
        link = recording.entry_links.get()
        entry = link.entry
        self.assertEqual(recording.original_gloss, "表示害怕的意思")
        self.assertEqual(entry.summary, "表示害怕的意思")
        self.assertEqual(entry.entry_writings.get().writing.text, "惊")
        self.assertEqual(link.role, RecordingEntryLink.Role.PRIMARY)
        self.assertEqual(link.status, RecordingEntryLink.Status.ACCEPTED)
        evidence = EvidenceRecord.objects.get(contributor=self.owner)
        self.assertEqual(evidence.original_gloss, " 表示害怕的意思 ")
        self.assertEqual(evidence.original_writing, " 惊 ")
        self.assertEqual(evidence.original_pronunciation, " kiaⁿ2 ")
        self.assertNotIn("location", recording.metadata)
        self.assertNotIn("device_location", recording.metadata)

    def test_submission_review_revision_publication_takedown_and_withdrawal(self):
        anonymous, other, reviewer = APIClient(), APIClient(), APIClient()
        other.force_authenticate(self.other)
        curator = User.objects.create_user(username="reviewer")
        now = timezone.now()
        CuratorGrant.objects.create(
            user=curator,
            role="regional_curator",
            dialect=self.group,
            valid_from=now - timedelta(hours=1),
            valid_until=now + timedelta(days=1),
        )
        reviewer.force_authenticate(curator)
        asset = RecordingMedia.objects.create(
            owner=self.owner, content=b"sample", duration_ms=300
        )
        url = media_url(asset.id)
        path = urlsplit(url).path
        payload = {
            "audio_url": url,
            "usage_dialect_id": self.city.id,
            "original_gloss": "sample caption",
            "citation": "海边访谈",
        }
        self.assertEqual(self.client.get(path).content, b"sample")
        self.assertEqual(anonymous.get(path).status_code, 404)
        self.assertEqual(reviewer.get(path).status_code, 404)
        self.assertEqual(self.client.post("/recordings/", payload).status_code, 400)
        payload.update(publication_consent="public-display-v1", visibility=True)
        self.assertEqual(self.client.post("/recordings/", payload).status_code, 400)
        payload.update(speaker_consent_source="speaker_oral", speaker_label="家中长辈")
        self.assertEqual(other.post("/recordings/", payload).status_code, 400)
        self.assertEqual(
            self.client.post(
                "/recordings/",
                {**payload, "audio_url": "https://example.org/public.mp3"},
            ).status_code,
            400,
        )
        submission = self.client.post("/recordings/", payload)
        self.assertEqual(submission.status_code, 201, submission.data)
        self.assertFalse(submission.data["visibility"])
        self.assertEqual(submission.data["recorder"]["id"], self.owner.id)
        self.assertEqual(submission.data["speaker_role"], "other")
        self.assertNotIn("speaker_label", submission.data)
        self.assertEqual(self.client.post("/recordings/", payload).status_code, 400)
        recording_id = submission.data["id"]
        detail = f"/recordings/{recording_id}/"
        entry_id = submission.data["entry_links"][0]["entry"]["id"]
        entry_url = f"/entries/{entry_id}/"
        source_filters = {"source": "海边访谈", "source_type": "user_statement"}
        self.assertIn(
            recording_id,
            [
                row["id"]
                for row in reviewer.get("/curation/tasks/", {"kind": "recording"}).data[
                    "results"
                ]
            ],
        )
        self.assertEqual(reviewer.get(path).content, b"sample")
        for viewer in (reviewer, self.client):
            self.assertEqual(viewer.get(detail).data["speaker_label"], "家中长辈")
            self.assertEqual(
                viewer.get(detail).data["speaker_consent_source"], "speaker_oral"
            )

        self.assertEqual(self.client.get("/recordings/").data["count"], 0)
        self.assertEqual(
            self.client.get("/recordings/", {"mine": True}).data["results"][0]["id"],
            recording_id,
        )
        self.assertEqual(other.get("/recordings/", {"mine": True}).data["count"], 0)

        def assert_hidden(audio_path, expected_content):
            for client in (anonymous, other):
                self.assertEqual(client.head(audio_path).status_code, 404)
                for route in (audio_path, detail, entry_url):
                    self.assertEqual(client.get(route).status_code, 404, route)
                self.assertEqual(
                    client.get("/recordings/", {"entry_id": entry_id}).data["count"], 0
                )
                self.assertEqual(
                    client.get(
                        "/evidence-records/", {"recording_id": recording_id}
                    ).data["count"],
                    0,
                )
                self.assertEqual(
                    client.get("/entries/", source_filters).data["count"], 0
                )
            self.assertEqual(self.client.get(audio_path).content, expected_content)

        def review(new_status, revision=None):
            return reviewer.post(
                "/curation/actions/",
                {
                    "action_type": "review",
                    "target_type": "recording",
                    "target_id": recording_id,
                    "reason": "核实录制者的说明",
                    "changes": {
                        "status": new_status,
                        "revision": revision or reviewer.get(detail).data["updated_at"],
                    },
                },
                format="json",
            )

        assert_hidden(path, b"sample")
        self.assertEqual(other.post(detail + "withdraw/").status_code, 404)
        self.assertEqual(
            self.client.patch(detail, {"visibility": True}).status_code, 400
        )
        receipt = self.client.get(detail)
        self.assertEqual(
            receipt.data["publication_consent_version"], "public-display-v1"
        )
        self.assertIn("no-store", receipt["Cache-Control"])
        self.assertNotIn("publication_consent", receipt.data)
        self.assertNotIn("publication_consent_version", reviewer.get(detail).data)
        initial_revision = reviewer.get(detail).data["updated_at"]
        self.assertEqual(review("rejected").status_code, 201)
        self.assertEqual(
            self.client.get(detail).data["review_reason"], "核实录制者的说明"
        )
        assert_hidden(path, b"sample")
        replacement = RecordingMedia.objects.create(
            owner=self.owner, content=b"revised", duration_ms=400
        )
        revised_url = media_url(replacement.pk)
        revision = {
            "original_gloss": "revised caption",
            "audio_url": revised_url,
            "publication_consent": "public-display-v1",
            "speaker_consent_source": "self",
        }
        self.assertEqual(
            self.client.post(
                detail + "resubmit/", {**revision, "speaker_consent_source": ""}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                detail + "resubmit/", {**revision, "speaker_label": "第三人"}
            ).status_code,
            400,
        )
        revision.update(speaker_consent_source="speaker_written", speaker_label="长辈")
        self.assertEqual(other.post(detail + "resubmit/", revision).status_code, 404)
        self.assertEqual(
            self.client.post(detail + "resubmit/", revision).status_code, 200
        )
        self.assertEqual(
            self.client.post(detail + "resubmit/", revision).status_code, 400
        )
        revised_path = urlsplit(revised_url).path
        assert_hidden(revised_path, b"revised")
        self.assertEqual(reviewer.get(revised_path).content, b"revised")
        self.assertEqual(review("published", initial_revision).status_code, 400)
        self.assertEqual(review("published").status_code, 201)
        public_detail = anonymous.get(detail).data
        self.assertTrue(public_detail["visibility"])
        self.assertEqual(public_detail["speaker_role"], "other")
        self.assertNotIn("speaker_consent_source", public_detail)
        self.assertNotIn("speaker_label", public_detail)
        for viewer in (anonymous, other, reviewer):
            self.assertNotIn("publication_consent_version", viewer.get(detail).data)
        self.assertNotIn(
            "publication_consent_version",
            self.client.get("/recordings/", {"mine": True}).data["results"][0],
        )
        self.assertEqual(
            reviewer.get(detail).data["speaker_consent_source"], "speaker_written"
        )
        self.assertEqual(anonymous.get(entry_url).data["summary"], "revised caption")
        matching = anonymous.get("/entries/", source_filters).data["results"]
        self.assertEqual(
            [(row["id"], row["evidence_count"]) for row in matching], [(entry_id, 1)]
        )
        self.assertEqual(
            anonymous.get("/evidence-records/", {"entry_id": entry_id}).data["count"], 1
        )
        public_audio = anonymous.get(revised_path)
        self.assertEqual(public_audio.content, b"revised")
        self.assertIn("no-store", public_audio["Cache-Control"])
        for viewer in (anonymous, other, reviewer):
            self.assertEqual(viewer.get(path).status_code, 404)
            self.assertEqual(viewer.head(path).status_code, 404)
            head = viewer.head(revised_path)
            self.assertEqual(head.status_code, 200)
            self.assertIn("no-store", head["Cache-Control"])
        self.assertEqual(review("rejected").status_code, 201)
        assert_hidden(revised_path, b"revised")
        self.assertEqual(
            self.client.post(
                detail + "resubmit/", {**revision, "audio_url": ""}
            ).status_code,
            200,
        )
        self.assertEqual(review("published").status_code, 201)
        self.assertEqual(self.client.post(detail + "withdraw/").status_code, 200)
        self.assertEqual(self.client.post(detail + "withdraw/").status_code, 200)
        self.assertEqual(review("published").status_code, 400)
        withdrawn = self.client.get(detail).data
        self.assertEqual(withdrawn["status"], "withdrawn")
        self.assertEqual(withdrawn["publication_consent_version"], "public-display-v1")
        self.assertFalse(withdrawn["can_withdraw"])
        self.assertEqual(withdrawn["review_reason"], "投稿人已撤回")
        assert_hidden(revised_path, b"revised")
        self.assertEqual(
            ObjectChangeLog.objects.filter(
                content_type__model="recording",
                object_id=str(recording_id),
                after__status="withdrawn",
            ).count(),
            1,
        )

    def test_legacy_recording_has_no_assumed_consent_version(self):
        recording = Recording.objects.create(
            audio_url="https://example.org/fixture.wav",
            usage_dialect=self.city,
            recorder=self.owner,
            status="published",
            visibility=True,
        )
        url = f"/recordings/{recording.pk}/"
        self.assertIsNone(self.client.get(url).data["publication_consent_version"])
        self.assertNotIn("publication_consent_version", APIClient().get(url).data)
        recording.recorder = None
        recording.save(update_fields=["recorder"])
        self.assertNotIn("publication_consent_version", APIClient().get(url).data)

    def test_existing_unattributed_submission_is_not_silently_treated_as_self(self):
        asset = RecordingMedia.objects.create(
            owner=self.owner, content=b"old", duration_ms=600
        )
        recording = Recording.objects.create(
            media=asset,
            audio_url=media_url(asset.pk),
            publication_consent="public-display-v1",
            usage_dialect=self.city,
            recorder=self.owner,
            original_gloss="old submission",
        )
        curator = User.objects.create_user(
            username="duty", is_staff=True, is_superuser=True
        )
        reviewer = APIClient()
        reviewer.force_authenticate(curator)
        detail = reviewer.get(f"/recordings/{recording.pk}/").data
        self.assertEqual(detail["speaker_role"], "unknown")
        self.assertEqual(detail["speaker_consent_source"], "")
        review = reviewer.post(
            "/curation/actions/",
            {
                "action_type": "review",
                "target_type": "recording",
                "target_id": recording.pk,
                "reason": "核对已有记录",
                "changes": {"status": "published", "revision": detail["updated_at"]},
            },
            format="json",
        )
        self.assertEqual(review.status_code, 400)
        recording.refresh_from_db()
        self.assertFalse(recording.visibility)

    def test_submission_to_existing_public_entry_does_not_expose_evidence(self):
        entry, sense = self.make_entry("public", "词")
        asset = RecordingMedia.objects.create(
            owner=self.owner, content=b"sample", duration_ms=1
        )
        response = self.client.post(
            "/recordings/",
            {
                "audio_url": media_url(asset.pk),
                "publication_consent": "public-display-v1",
                "speaker_consent_source": "self",
                "usage_dialect_id": self.city.pk,
                "original_gloss": "private caption",
                "citation": "private interview",
                "primary_entry_id": entry.pk,
                "primary_sense_id": sense.pk,
            },
        )
        self.assertEqual(response.status_code, 201, response.data)
        viewer = APIClient()
        self.assertEqual(
            viewer.get("/evidence-records/", {"entry_id": entry.pk}).data["count"], 0
        )
        self.assertNotIn(
            b"private caption", viewer.get(f"/entries/{entry.pk}/").content
        )
        self.assertEqual(
            viewer.get("/entries/", {"q": "private caption"}).data["count"], 0
        )
        source_filters = {
            "source": "private interview",
            "source_type": "user_statement",
        }
        self.assertEqual(viewer.get("/entries/", source_filters).data["count"], 0)
        self.assertEqual(viewer.get(f"/entries/{entry.pk}/").data["evidence_count"], 0)
        self.assertEqual(self.client.get("/entries/", source_filters).data["count"], 1)
        for visible in (False, True):
            legacy = Recording.objects.create(
                audio_url="https://example.test/legacy.mp3",
                usage_dialect=self.city,
                recorder=self.owner,
                visibility=visible,
            )
            self.assertEqual(
                viewer.get(f"/recordings/{legacy.pk}/").status_code,
                200 if visible else 404,
            )

    def test_recording_can_link_mentions_and_competing_entries(self):
        primary, _ = self.make_entry("走", "行")
        mentioned, _ = self.make_entry("回家", "归")
        competing, _ = self.make_entry("跑", "走")
        recording = Recording.objects.create(
            audio_url="https://example.test/go-home.mp3",
            usage_dialect=self.city,
            recorder=self.owner,
            original_gloss="走回家",
            visibility=True,
        )
        RecordingEntryLink.objects.create(
            recording=recording,
            entry=primary,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            created_by=self.owner,
        )

        mention = self.client.post(
            "/recording-entry-links/",
            {
                "recording_id": recording.id,
                "entry_id": mentioned.id,
                "role": "mention",
            },
            format="json",
        )
        competing_response = self.client.post(
            "/recording-entry-links/",
            {
                "recording_id": recording.id,
                "entry_id": competing.id,
                "role": "competing",
            },
            format="json",
        )
        second_primary = self.client.post(
            "/recording-entry-links/",
            {
                "recording_id": recording.id,
                "entry_id": competing.id,
                "role": "primary",
            },
            format="json",
        )

        self.assertEqual(mention.status_code, 201, mention.data)
        self.assertEqual(competing_response.status_code, 201, competing_response.data)
        self.assertEqual(second_primary.status_code, 400)
        self.assertEqual(
            set(recording.entry_links.values_list("role", flat=True)),
            {"primary", "mention", "competing"},
        )

    def test_attestation_keeps_selected_parent_scope_and_soft_deactivates(self):
        entry, _ = self.make_entry("害怕", "惊", dialect=None)
        counts = Entry.objects.count(), PronunciationVariant.objects.count()
        created = self.client.post(
            "/usage-attestations/",
            {"entry_id": entry.id, "dialect_id": self.group.id},
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        attestation = UsageAttestation.objects.get()
        self.assertEqual(attestation.dialect, self.group)
        self.assertNotEqual(attestation.dialect, self.city)

        deleted = self.client.delete(f"/usage-attestations/{attestation.id}/")

        self.assertEqual(deleted.status_code, 204)
        attestation.refresh_from_db()
        self.assertFalse(attestation.active)
        self.assertEqual(
            counts, (Entry.objects.count(), PronunciationVariant.objects.count())
        )

    def test_private_objects_are_visible_only_to_owner_or_curator(self):
        private, _ = self.make_entry("私有词", "隐", owner=self.owner)
        private.visibility = False
        private.save(update_fields=["visibility"])

        anonymous = APIClient()
        public_result = anonymous.get("/entries/", {"search": "私有"})
        owner_result = self.client.get("/entries/", {"search": "私有"})
        self.assertEqual(public_result.data["count"], 0)
        self.assertEqual(owner_result.data["count"], 1)

        other_client = APIClient()
        other_client.force_authenticate(self.other)
        denied = other_client.patch(
            f"/entries/{private.id}/", {"summary": "越权修改"}, format="json"
        )
        self.assertEqual(denied.status_code, 404)

        CuratorGrant.objects.create(
            user=self.other,
            role=CuratorGrant.Role.LEXICAL,
            valid_until=timezone.now() + timedelta(days=30),
            granted_by=self.owner,
            reason="测试整理权限",
        )
        allowed = other_client.patch(
            f"/entries/{private.id}/", {"summary": "整理员修订"}, format="json"
        )
        self.assertEqual(allowed.status_code, 200, allowed.data)

    def test_curation_summary_and_legacy_candidates_require_active_grant(self):
        entry, _ = self.make_entry("待整理", "候")
        candidate = LegacyReviewCandidate.objects.create(
            source_system="legacy",
            candidate_key="word:1",
            candidate_type=LegacyReviewCandidate.CandidateType.SENSE_SEGMENTATION,
            primary_entry=entry,
            source_ids=[1],
            payload={"original_definition": "①一。②二。"},
            fingerprint="abc",
        )
        candidate.entries.add(entry)

        denied = self.client.get("/curation/")
        self.assertEqual(denied.status_code, 403)

        CuratorGrant.objects.create(
            user=self.owner,
            role=CuratorGrant.Role.LEXICAL,
            valid_until=timezone.now() + timedelta(days=30),
            granted_by=self.other,
            reason="测试整理权限",
        )
        summary = self.client.get("/curation/")
        candidates = self.client.get("/curation/legacy-candidates/")

        self.assertEqual(summary.status_code, 200, summary.data)
        self.assertEqual(summary.data["pending"]["legacy_candidates"], 1)
        self.assertEqual(candidates.status_code, 200, candidates.data)
        self.assertEqual(candidates.data["results"][0]["id"], candidate.id)

    def test_regional_curator_sees_only_private_records_in_granted_subtree(self):
        sibling = Dialect.objects.create(name="枫亭", code="枫亭", parent=self.group)
        city_entry, _ = self.make_entry("城里争议词", "城")
        sibling_entry, _ = self.make_entry("枫亭争议词", "枫", dialect=sibling)
        city_entry.status = Entry.Status.DISPUTED
        city_entry.visibility = False
        city_entry.save(update_fields=["status", "visibility"])
        sibling_entry.status = Entry.Status.DISPUTED
        sibling_entry.visibility = False
        sibling_entry.save(update_fields=["status", "visibility"])
        city_recording = Recording.objects.create(
            audio_url="https://example.test/city-private.mp3",
            usage_dialect=self.city,
            recorder=self.owner,
            original_gloss="城里",
            status=Recording.Status.DISPUTED,
            visibility=False,
        )
        sibling_recording = Recording.objects.create(
            audio_url="https://example.test/sibling-private.mp3",
            usage_dialect=sibling,
            recorder=self.owner,
            original_gloss="枫亭",
            status=Recording.Status.DISPUTED,
            visibility=False,
        )
        RecordingEntryLink.objects.create(
            recording=city_recording,
            entry=city_entry,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.DISPUTED,
        )
        RecordingEntryLink.objects.create(
            recording=sibling_recording,
            entry=sibling_entry,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.DISPUTED,
        )
        CuratorGrant.objects.create(
            user=self.other,
            role=CuratorGrant.Role.REGIONAL,
            dialect=self.city,
            valid_until=timezone.now() + timedelta(days=30),
            granted_by=self.owner,
            reason="只整理城里",
        )
        regional = APIClient()
        regional.force_authenticate(self.other)

        recordings = regional.get("/recordings/")
        curation = regional.get("/curation/")
        legacy_candidates = regional.get("/curation/legacy-candidates/")

        self.assertEqual(recordings.status_code, 200, recordings.data)
        self.assertEqual(
            {item["id"] for item in recordings.data["results"]},
            {city_recording.id},
        )
        self.assertEqual(curation.data["pending"]["disputed_entries"], 1)
        self.assertEqual(curation.data["pending"]["disputed_recordings"], 1)
        self.assertEqual(curation.data["pending"]["disputed_recording_links"], 1)
        self.assertEqual(curation.data["pending"]["legacy_candidates"], 0)
        self.assertEqual(legacy_candidates.status_code, 403)

    def test_anonymous_cannot_submit_recording(self):
        client = APIClient()
        response = client.post(
            "/recordings/",
            {
                "audio_url": "https://example.test/nope.mp3",
                "usage_dialect_id": self.group.id,
                "original_gloss": "不能匿名提交",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_entry_bookmarks_are_private_idempotent_and_do_not_rank_entries(self):
        first, _ = self.make_entry("步行", "行")
        second, _ = self.make_entry("奔跑", "走")

        saved = self.client.put(f"/entries/{first.id}/bookmark/")
        repeated = self.client.put(f"/entries/{first.id}/bookmark/")
        bookmarks = self.client.get("/entries/bookmarks/")

        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.data["changed"])
        self.assertFalse(repeated.data["changed"])
        self.assertEqual(bookmarks.data["count"], 1)
        self.assertEqual(bookmarks.data["results"][0]["id"], first.id)
        self.assertTrue(bookmarks.data["results"][0]["is_bookmarked"])

        anonymous = APIClient()
        anonymous_list = anonymous.get("/entries/")
        self.assertEqual(anonymous_list.status_code, 200)
        self.assertEqual(
            {item["id"] for item in anonymous_list.data["results"]},
            {first.id, second.id},
        )
        self.assertTrue(
            all(not item["is_bookmarked"] for item in anonymous_list.data["results"])
        )

        removed = self.client.delete(f"/entries/{first.id}/bookmark/")
        self.assertTrue(removed.data["changed"])
        self.assertEqual(self.client.get("/entries/bookmarks/").data["count"], 0)

    def test_v2_circle_lists_recordings_and_legacy_public_routes_are_retired(self):
        entry, _ = self.make_entry("步行", "行", dialect=self.city)
        recording = Recording.objects.create(
            audio_url="https://example.test/circle.mp3",
            usage_dialect=self.city,
            recorder=self.owner,
            original_gloss="走路",
            visibility=True,
        )
        RecordingEntryLink.objects.create(
            recording=recording,
            entry=entry,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        circle = DialectCircle.objects.create(name="莆仙方言圈", dialect=self.group)

        response = self.client.get(f"/circles/{circle.id}/recordings/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], recording.id)

        retired = (
            "/cans/",
            "/nameplates/",
            "/flavors/",
            "/packages/",
            "/pronunciations/",
            "/posts/",
            "/comments/",
            "/shelves/",
            "/search/",
            "/discovery/",
            f"/circles/{circle.id}/cans/",
        )
        for path in retired:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_listen_scope_uses_public_usage_dialect_without_membership(self):
        putian = Dialect.objects.create(name="莆田", code="莆田", parent=self.group)
        jiangkou = Dialect.objects.create(name="江口", code="江口", parent=putian)
        sibling = Dialect.objects.create(name="仙游", code="仙游", parent=self.group)
        outside = Dialect.objects.create(name="其他方言", code="其他")
        circle = DialectCircle.objects.create(name="莆仙话圈", dialect=self.group)
        UserInfo.objects.create(user=self.owner, primary_dialect=jiangkou)
        records = [
            Recording.objects.create(
                usage_dialect=node,
                recorder=self.owner,
                visibility=public,
                audio_url="https://example.test/voice.mp3",
            )
            for node, public in [
                (jiangkou, True),
                (sibling, True),
                (outside, True),
                (jiangkou, False),
            ]
        ]
        for client in (self.client, APIClient()):
            headers = {"HTTP_X_BOX_STATION": "pxm"}
            result = client.get("/circles/", {"station_root": "true"}, **headers)
            self.assertEqual([row["id"] for row in result.data["results"]], [circle.pk])
            self.assertFalse(result.data["results"][0]["is_member"])
            for route, params in [
                ("/recordings/", {"public": "true"}),
                (f"/circles/{circle.pk}/recordings/", {}),
            ]:
                response = client.get(route, params, **headers)
                self.assertEqual(
                    {row["id"] for row in response.data["results"]},
                    {records[0].pk, records[1].pk},
                )
            params = {"dialect_id": sibling.pk, "dialect_scope": "subtree"}
            narrowed = client.get(
                "/recordings/", {**params, "public": "true"}, **headers
            )
            self.assertEqual(
                [row["id"] for row in narrowed.data["results"]], [records[1].pk]
            )
            for kind in ("daily", "random"):
                route = f"/recordings/{kind}/"
                self.assertEqual(
                    client.get(route, params, **headers).data["id"], records[1].pk
                )
                self.assertEqual(
                    client.get(
                        route, {"dialect_id": outside.pk}, **headers
                    ).status_code,
                    204,
                )
            general = client.get("/recordings/", {"public": "true"})
            self.assertEqual(
                {r["id"] for r in general.data["results"]}, {r.id for r in records[:3]}
            )
        self.owner.user_info.refresh_from_db()
        self.assertEqual(self.owner.user_info.primary_dialect_id, jiangkou.pk)
        self.assertFalse(circle.members.exists())

    def test_invalid_scope_and_boolean_use_standard_error_contract(self):
        response = self.client.get(
            "/entries/",
            {"dialect_id": self.group.id, "dialect_scope": "ancestors"},
        )
        boolean = self.client.get("/entries/", {"has_recording": "perhaps"})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], 400)
        self.assertEqual(boolean.status_code, 400)
        self.assertEqual(boolean.json()["code"], 400)

    def test_writing_type_uses_current_relationships_only(self):
        current, _ = self.make_entry("当前罗马字", "行")
        retired, _ = self.make_entry("历史罗马字", "走")
        form = WritingForm.objects.create(text="hing", form_type="romanization")
        for entry, is_current in ((current, True), (retired, False)):
            EntryWriting.objects.create(
                entry=entry, writing=form, is_current=is_current, status="reviewed"
            )
        for params in (
            {"writing_type": "romanization"},
            {"writing_type": "romanization", "search": "罗马字"},
            {"writing_type": "romanization", "writing": "hing"},
        ):
            with self.subTest(params=params):
                response = self.client.get("/entries/", params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    [item["id"] for item in response.data["results"]], [current.id]
                )

    def test_exact_writing_and_type_match_same_current_relationship(self):
        entry, _ = self.make_entry("移动含义", "行")
        entry.entry_writings.update(
            status="reviewed",
            verified_form_type="orthographic",
            type_note="合成已核引文",
        )
        for text in ("hing", "HING"):
            EntryWriting.objects.create(
                entry=entry,
                writing=WritingForm.objects.create(text=text, form_type="romanization"),
            )
        cases = (
            ({"writing": "行", "writing_type": "romanization"}, []),
            ({"writing": "行", "writing_type": "orthographic"}, [entry.id]),
            ({"writing": " hing ", "writing_type": "romanization"}, [entry.id]),
            ({"writing": " hing "}, [entry.id]),
            ({"writing": "missing"}, []),
            ({"writing_type": "romanization"}, [entry.id]),
            # Keyword search spans meanings and other writings, not just the type.
            ({"search": "行", "writing_type": "romanization"}, [entry.id]),
        )
        for params, expected in cases:
            with self.subTest(params=params):
                response = self.client.get("/entries/", params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    [item["id"] for item in response.data["results"]], expected
                )

    def test_writing_filters_preserve_status_and_visibility_rules(self):
        entries = []
        for state in EntryWriting.Status.values:
            entry, _ = self.make_entry(f"状态 {state}", state)
            EntryWriting.objects.create(
                entry=entry,
                writing=WritingForm.objects.create(
                    text="hing", form_type="romanization"
                ),
                status=state,
            )
            if state != EntryWriting.Status.REJECTED:
                entries.append(entry)
        private, _ = self.make_entry("私有", "私")
        private.visibility = False
        private.save(update_fields=["visibility"])
        EntryWriting.objects.create(
            entry=private,
            writing=WritingForm.objects.create(text="hing", form_type="romanization"),
        )
        self.client.force_authenticate(user=None)
        for params in (
            {"writing_type": "romanization"},
            {"writing": "hing", "writing_type": "romanization"},
        ):
            with self.subTest(params=params):
                response = self.client.get("/entries/", params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    {item["id"] for item in response.data["results"]},
                    {entry.id for entry in entries},
                )
