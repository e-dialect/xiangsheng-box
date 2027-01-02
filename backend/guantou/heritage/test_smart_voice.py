"""Synthetic CTC posteriors only: no recordings, ASR, or private evaluation data."""

from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
import numpy as np
from rest_framework.test import APITestCase

from guantou.models import (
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
from lexicon.testing import add_test_localities
from lexicon.models import DictionaryEdition, SourceRecord
from lexicon.sources import DICTIONARY
from . import phone_search as audio
from .models import Reading
from .smart_voice import _compiled


def synthetic_model():
    # Four frames, blank / t / a / blank. Real CTC marginalization is retained.
    probs = np.eye(127)[[0, 1, 2, 0]]
    return SimpleNamespace(
        symbols={"t": 1, "a": 2},
        labels={1: "t", 2: "a"},
        infer=lambda pcm: (probs, "ta"),
    )


def add_variant(point, text, tone=1):
    entry = Entry.objects.create(
        usage_dialect=point, status="reviewed", summary="合成释义"
    )
    EntryWriting.objects.create(
        entry=entry,
        writing=WritingForm.objects.create(text=text),
        relation_type="primary",
        status="reviewed",
    )
    variant = PronunciationVariant.objects.create(
        entry=entry, dialect=point, ipa="ta53", status="reviewed"
    )
    PronunciationVariant.objects.filter(pk=variant.pk).update(
        plan_romanization=f"da{tone}"
    )
    return variant


class SmartVoiceTests(APITestCase):
    url = "/heritage/translate/?lookup=1"

    def setUp(self):
        add_test_localities()
        self.city = Dialect.objects.get(code="城里", parent__code="莆田")
        self.county = Dialect.objects.get(code="城关", parent__code="仙游")
        self.first = add_variant(self.city, "甲")
        self.second = add_variant(self.county, "乙", 2)
        self.client.credentials(HTTP_X_BOX_STATION="pxm")
        self.runtime = self.enterContext(
            patch.object(audio, "local_runtime", return_value=("mock", "mock"))
        )
        self.decode = self.enterContext(
            patch.object(audio, "decode", return_value=b"pcm")
        )
        self.enterContext(patch.object(audio, "engine", return_value=synthetic_model()))
        cache.clear()
        _compiled.cache_clear()
        self.addCleanup(cache.clear)
        self.addCleanup(_compiled.cache_clear)

    def post(self, query="", **fields):
        return self.client.post(
            self.url + query,
            {
                "file": SimpleUploadedFile("test.wav", b"test", "audio/wav"),
                **fields,
            },
            format="multipart",
        )

    def items(self, response):
        self.assertEqual(response.status_code, 200, response.content[:300])
        group = response.json()["candidates"][0]
        self.assertEqual(group["phones"], "ta")
        return group["items"]

    def test_multi_anchor_prefers_selected_and_revalidates_cached_ids(self):
        self.assertTrue(self.client.get(self.url).json()["phone_search"]["lookup"])
        items = self.items(self.post(preferred_dialect_id=self.county.pk))
        self.assertEqual([i["text"] for i in items], ["乙", "甲"])
        self.assertEqual(items[0]["variant_id"], self.second.pk)
        self.assertEqual(items[0]["match_info"]["kind"], "voice_ctc")
        self.assertEqual(items[0]["entry"]["summary"], "合成释义")
        self.assertEqual(len(self.items(self.post())), 2)
        self.assertTrue(_compiled.cache_info().hits)
        Entry.objects.filter(pk=self.second.entry_id).update(visibility=False)
        self.assertEqual([i["text"] for i in self.items(self.post())], ["甲"])
        PronunciationVariant.objects.filter(pk=self.first.pk).update(status="rejected")
        self.assertEqual(self.post().status_code, 422)

    def test_bulk_ipa_change_and_republication_refresh_the_projection(self):
        variant = PronunciationVariant.objects.filter(pk=self.second.pk)
        variant.update(ipa="at53")
        self.assertEqual([i["text"] for i in self.items(self.post())], ["甲"])
        variant.update(ipa="ta53")
        self.assertEqual({i["text"] for i in self.items(self.post())}, {"甲", "乙"})
        entry = Entry.objects.filter(pk=self.second.entry_id)
        entry.update(visibility=False)
        self.assertEqual([i["text"] for i in self.items(self.post())], ["甲"])
        entry.update(visibility=True)
        self.assertEqual({i["text"] for i in self.items(self.post())}, {"甲", "乙"})

    def test_explicit_scope_general_station_and_unrelated_sibling(self):
        self.client.credentials(HTTP_X_BOX_STATION="general")
        self.assertNotIn("phone_search", self.client.get(self.url).json())
        other = Dialect.objects.create(code="异", name="异")
        add_variant(other, "外")
        self.assertEqual(self.post(f"&dialect_id={other.pk}").status_code, 503)
        items = self.items(
            self.post(f"&dialect_id={self.county.parent_id}&dialect_scope=subtree")
        )
        self.assertEqual([i["text"] for i in items], ["乙"])
        self.assertEqual(
            self.post(
                f"&dialect_id={self.county.parent_id}&dialect_scope=exact"
            ).status_code,
            422,
        )
        self.assertEqual(self.post("&dialect_id=invalid").status_code, 503)

    def test_legacy_supplement_and_no_unattested_contractions(self):
        self.enterContext(
            patch.dict(
                "heritage.smart_voice.CHARACTER_SITES",
                {"合成": self.city.qualified_code},
            )
        )
        Reading.objects.create(
            character="丙", locality="合成", ipa="ta13", source_id=42
        )
        add_variant(self.city, "合音")
        items = self.items(self.post())
        self.assertEqual({item["text"] for item in items}, {"甲", "乙", "丙"})
        self.assertIsNone(next(item for item in items if item["text"] == "丙")["entry"])

    def test_documented_contraction_rechecks_the_source_after_withdrawal(self):
        variant = add_variant(self.city, "合音")
        book = DictionaryEdition.objects.create(
            scope=self.city, public=True, source=DICTIONARY, title="合成资料"
        )
        evidence = EvidenceRecord.objects.create(source_type="book")
        EvidenceLink.objects.create(
            evidence=evidence, pronunciation_variant=variant, relation_type="supports"
        )
        SourceRecord.objects.create(
            edition=book,
            kind="entry",
            entry=variant.entry,
            evidence=evidence,
            headword="合音",
            raw={"莆田IPA": "ta53"},
            notes="莆田念合音，示例",
        )
        items = self.items(self.post())
        self.assertTrue(
            next(i for i in items if i["text"] == "合音")["attested_contraction"]
        )
        book.public = False
        book.save()
        self.assertNotIn("合音", {i["text"] for i in self.items(self.post())})

    def test_shared_visitor_limit_across_peers(self):
        self.client.credentials(
            HTTP_X_BOX_STATION="pxm", HTTP_X_VISITOR_ID=str(uuid4())
        )
        for index in range(7):
            response = self.client.post(
                self.url,
                {"file": SimpleUploadedFile("test.wav", b"x", "audio/wav")},
                format="multipart",
                REMOTE_ADDR=f"192.0.2.{index+1}",
            )
            self.assertEqual(response.status_code, 200 if index < 6 else 429)

    def test_noisy_projection_caps_after_scope_and_preserves_big_ids(self):
        from .smart_voice import CompiledPhoneLexicon

        # 300 out-of-scope homophones precede the retained rows. A full
        # in-scope bucket must not displace the acoustic path at the tail.
        path = (1, 99, 99)
        base = 2**40
        rows = [(i, self.county.pk, path) for i in range(300)]
        rows += [(base + i, self.city.pk, path) for i in range(300)]
        rows += [(i, self.city.pk, (1, i // 30, i % 30)) for i in range(300)]
        with (
            patch("heritage.smart_voice._variants") as variants,
            patch("heritage.smart_voice.phones", side_effect=lambda seq, _: seq),
        ):
            variants.return_value.values_list.return_value.iterator.return_value = rows
            index = CompiledPhoneLexicon({self.city.pk, self.county.pk}, {})
        with (
            patch.object(audio, "acoustic_gate", return_value=(path, bool)),
            patch.object(audio, "accepted_sequences", return_value=[path]) as accept,
        ):
            ranked = list(index.rank(np.ones((1, 100)), "", {self.city.pk}))
        choices = accept.call_args.args[-1]
        self.assertEqual(choices, [path] + [row[2] for row in rows[600:855]])
        self.assertEqual(ranked, [(path, list(range(base, base + 256)))])

    def test_large_groups_bounded_with_precise_clip_binding_and_tone_diversity(self):
        for index in range(55):
            add_variant(self.city, chr(0x5000 + index), index % 7 + 1)
        sense = EntrySense.objects.create(
            entry=self.second.entry,
            status="reviewed",
            gloss="合成",
            bound_pronunciation=self.second,
        )
        recording = Recording.objects.create(
            usage_dialect=self.county,
            publication_consent="public-display-v1",
            audio_url="https://example.invalid/fixture.wav",
            visibility=True,
            status="published",
        )
        RecordingEntryLink.objects.create(
            entry=self.second.entry, recording=recording, sense=sense, status="accepted"
        )
        response = self.post()
        items = self.items(response)
        self.assertEqual(response.json()["candidates"][0]["homophones"], 57)
        self.assertEqual(len(items), 48)
        self.assertEqual(items[0]["recording_ids"], [recording.pk])
        self.assertEqual({i["tone"] for i in items[:7]}, set("1234567"))
        recording.visibility = False
        recording.save()
        self.assertFalse(any(i["recording_ids"] for i in self.items(self.post())))

    def test_no_model_never_routes_to_transcription_and_legacy_stays_authenticated(
        self,
    ):
        old = self.client.post(
            "/heritage/translate/", {"file": SimpleUploadedFile("old.wav", b"x")}
        )
        self.assertEqual(old.status_code, 401)
        self.runtime.return_value = None
        self.assertNotIn("phone_search", self.client.get(self.url).json())
        with patch("heritage.translation.recognize") as recognize:
            self.assertEqual(self.post().status_code, 503)
            recognize.assert_not_called()
        self.decode.assert_not_called()

    @override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=128)
    def test_larger_upload_cannot_spill_or_decode(self):
        with patch("django.core.files.uploadedfile.TemporaryUploadedFile") as disk:
            self.assertEqual(self.post().status_code, 413)
            disk.assert_not_called()
        self.decode.assert_not_called()

    def test_guest_throttled_even_when_rotating_headers(self):
        for index in range(7):
            self.client.credentials(
                HTTP_X_BOX_STATION="pxm",
                HTTP_X_VISITOR_ID=str(uuid4()),
                HTTP_X_FORWARDED_FOR=f"192.0.2.{index+1}",
            )
            response = self.post()
            self.assertEqual(response.status_code, 200 if index < 6 else 429)
        self.assertEqual(self.decode.call_count, 6)
