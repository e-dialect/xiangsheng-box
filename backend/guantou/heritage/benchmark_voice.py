"""Run only via manage.py test heritage.benchmark_voice (isolated synthetic DB)."""

from collections import Counter
import gc
from io import BytesIO
from itertools import product
from math import ceil
import os
from time import perf_counter
import tracemalloc
from unittest.mock import patch
import wave

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
import numpy as np
from rest_framework.test import APITestCase

from guantou.models import (
    Dialect,
    Entry,
    EntryWriting,
    PronunciationVariant,
    WritingForm,
)
from lexicon.testing import add_test_localities
from . import phone_search as audio
from .smart_voice import _compiled, _revision
from .test_smart_voice import synthetic_model


def _fixture(point):
    # 30 homophones and 9,970 distinct unrelated two-syllable sequences.
    syllables = [
        a + b + c + "53" for a, b, c in product("skmlp", "aiueo", ["", "ŋ", "ʔ", "n"])
    ]
    readings = ["ta53"] * 30 + [a + b for a, b in product(syllables, repeat=2)][:9970]
    entries = Entry.objects.bulk_create(
        [
            Entry(usage_dialect=point, status="reviewed", summary="合成释义")
            for _ in readings
        ]
    )
    forms = WritingForm.objects.bulk_create(
        [
            WritingForm(text=chr(0x5000 + i) + ("" if i < 30 else "甲"))
            for i in range(len(entries))
        ]
    )
    EntryWriting.objects.bulk_create(
        [
            EntryWriting(entry=e, writing=w, relation_type="primary", status="reviewed")
            for e, w in zip(entries, forms, strict=True)
        ]
    )
    PronunciationVariant.objects.bulk_create(
        [
            PronunciationVariant(entry=e, dialect=point, ipa=ipa, status="reviewed")
            for e, ipa in zip(entries, readings, strict=True)
        ]
    )


def _wave():
    t = np.arange(6400) / 16000
    signal = np.sin(2 * np.pi * 190 * t) * np.hanning(len(t))
    blob = BytesIO()
    with wave.open(blob, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes((signal * 12000).astype("<i2").tobytes())
    return blob.getvalue()


class ShortSoundBenchmark(APITestCase):
    def test_lookup(self):
        add_test_localities()
        root = Dialect.objects.get(code="莆仙", parent__code="闽")
        point = Dialect.objects.get(code="城里", parent__code="莆田")
        _fixture(point)
        body = _wave()
        model = synthetic_model()
        model.symbols.update({c: i for i, c in enumerate("skmlpiueoŋʔn", 3)})
        ids = frozenset(root.descendant_ids())
        _compiled.cache_clear()
        self.addCleanup(_compiled.cache_clear)
        gc.collect()
        tracemalloc.start()
        index = _compiled(ids, tuple(model.symbols.items()), _revision())
        gc.collect()
        retained, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(
            "Synthetic projection: rows=10000 groups=%s traced_retained=%s peak=%s"
            % (sum(map(len, index.buckets.values())), retained, peak)
        )
        real = os.getenv("VOICE_BENCH_REAL") == "1"
        runtime = audio.local_runtime
        if real:
            self.assertTrue(
                audio.local_runtime(), "Provision the verified local model first"
            )
        else:
            self.enterContext(
                patch.object(audio, "local_runtime", return_value=("mock", "mock"))
            )
            self.enterContext(patch.object(audio, "decode", return_value=b"pcm"))
            self.enterContext(patch.object(audio, "engine", return_value=model))
        self.client.credentials(HTTP_X_BOX_STATION="pxm")
        for mode in ["real" if real else "mock inference", "no model"]:
            if mode == "no model":
                self.enterContext(patch.object(audio, "local_runtime", runtime))
                self.enterContext(override_settings(HINGHWA_PHONE_MODEL_DIR=""))
            times = []
            statuses = Counter()
            for i in range(101):
                start = perf_counter()
                response = self.client.post(
                    "/heritage/translate/?lookup=1",
                    {
                        "file": SimpleUploadedFile("test.wav", body, "audio/wav"),
                    },
                    format="multipart",
                    REMOTE_ADDR=f"192.0.2.{i+1}",
                )
                elapsed = (perf_counter() - start) * 1000
                if i:
                    times.append(elapsed)
                    statuses[response.status_code] += 1
                else:
                    first = elapsed
            times.sort()
            print(
                f"{mode}: statuses={dict(statuses)} first_ms={first:.2f} p50_ms={times[49]:.2f} p95_ms={times[ceil(.95*len(times))-1]:.2f}"
            )
            if mode == "mock inference":
                self.assertEqual(statuses, {200: 100})
            elif mode == "no model":
                self.assertEqual(statuses, {503: 100})
            else:
                self.assertTrue(set(statuses) <= {200, 422})
