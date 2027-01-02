"""Repeatable, offline end-to-end timing, using only synthetic records."""

import ctypes
import gc
from itertools import product
import platform
from time import perf_counter, process_time

from django.test import TransactionTestCase

from .models import (
    Dialect,
    Entry,
    EntryWriting,
    EntrySense,
    PronunciationVariant,
    WritingForm,
)
from .reading_scheme import flat_spelling
from .search_profiles.catalog import catalog

REPORT = {}
SAMPLES = [
    ("郎罢", "父亲", "lorng2 ba5"),
    ("食昼", "早饭；早餐", "dia1"),
    ("甲乙", "害怕", "dy1"),
    ("示例", "骂人", "diao2"),
    ("合成", "锅底粘住焦块", "a1 da1"),
    ("例词", "家人", "a1 ba1"),
]
QUERIES = [
    "郎罢",
    "吃早饭",
    "害怕用莆田话怎么说？",
    "读起来像阿巴的是什么字",
    "骂人话 diao",
    "锅底焦了粘住",
    "a la",
    "lorngba",
    "郎罢什么意思",
    "不存在的空查询",
]


def resident():
    if platform.system() == "Linux":
        with open("/proc/self/status") as handle:
            return next(
                int(line.split()[1]) * 1024
                for line in handle
                if line.startswith("VmRSS:")
            )
    if platform.system() == "Darwin":
        # MACH_TASK_BASIC_INFO, whose second mach_vm_size_t is resident_size.
        lib = ctypes.CDLL(None)
        task = ctypes.c_uint.in_dll(lib, "mach_task_self_")
        buf = (ctypes.c_uint64 * 16)()
        count = ctypes.c_uint(32)
        if not lib.task_info(task, 20, buf, ctypes.byref(count)):
            return buf[1]
    raise RuntimeError("RSS unavailable")


def seed(point):
    syllables = [
        a + b + "1"
        for a, b in product(
            "bpmdtnlzcsgkh", ("a", "i", "e", "o", "ang", "eng", "ing", "ong")
        )
    ]
    phones = [
        a + b + c + "53" for a, b, c in product("skmlp", "aiueo", ("", "ŋ", "ʔ", "n"))
    ]
    for start in range(0, 10000, 250):
        rows = [
            (
                SAMPLES[i]
                if i < len(SAMPLES)
                else (
                    chr(0x5000 + i) + "样",
                    f"合成释义{chr(0x5000+i)}用作第{i}项",
                    syllables[i // len(syllables)]
                    + " "
                    + syllables[i % len(syllables)],
                )
            )
            for i in range(start, start + 250)
        ]
        entries = Entry.objects.bulk_create(
            [
                Entry(
                    usage_dialect=point, visibility=True, status="reviewed", summary=s
                )
                for w, s, p in rows
            ]
        )
        forms = WritingForm.objects.bulk_create(
            [WritingForm(text=w) for w, s, p in rows]
        )
        EntryWriting.objects.bulk_create(
            [
                EntryWriting(
                    entry=e, writing=f, relation_type="primary", status="reviewed"
                )
                for e, f in zip(entries, forms, strict=True)
            ]
        )
        EntrySense.objects.bulk_create(
            [EntrySense(entry=e, status="reviewed", gloss=e.summary) for e in entries]
        )
        PronunciationVariant.objects.bulk_create(
            [
                PronunciationVariant(
                    entry=e,
                    dialect=point,
                    status="reviewed",
                    ipa=phones[(start + i) // 100] + phones[(start + i) % 100],
                    plan_search=flat_spelling(p),
                    plan_romanization=p,
                    base_romanization=p,
                )
                for i, (e, (_, _, p)) in enumerate(zip(entries, rows, strict=True))
            ]
        )


def measure(function, queries):
    samples = []
    cpu = []
    hits = []
    for i in range(100):
        start = perf_counter()
        cpu_start = process_time()
        result = function(queries[i % len(queries)])
        samples.append((perf_counter() - start) * 1000)
        cpu.append((process_time() - cpu_start) * 1000)
        if i < len(queries):
            hits.append(result)

    def p95(values):
        return (
            round(sorted(values)[(95 * len(values) - 1) // 100], 3) if values else None
        )

    first = samples[: len(queries)]
    repeats = samples[len(queries) :]
    # First pass and repeats describe the input schedule, not cache eligibility.
    samples.sort()
    return dict(
        n=len(samples),
        p50_ms=round(samples[49], 3),
        p95_ms=round(samples[94], 3),
        counts=hits,
        cpu_p95_ms=p95(cpu),
        first_pass_ms=[round(v, 3) for v in first],
        repeat_p95_ms=p95(repeats),
    )


def measure_h5(client):
    def h5(q):
        r = client.get(
            "/entries/",
            {
                "search": q,
                "include_concepts": 1,
                "dialect_scope": "subtree",
                "page": 1,
                "page_size": 20,
                "include_writing_index": 1,
            },
        )
        if r.status_code != 200:
            raise RuntimeError(r.status_code)
        return r.data["count"]

    return measure(h5, QUERIES)


def benchmark(client):
    from heritage.smart_voice import CompiledPhoneLexicon

    gc.collect()
    baseline = resident()
    start = perf_counter()
    snapshot = catalog(None)
    index = snapshot.meanings
    t1 = perf_counter()
    sounds = snapshot.pronunciations
    sounds.local
    t2 = perf_counter()

    def core(query):
        slots = snapshot.router.parse(query)
        results = index.rank(slots.keywords) if slots.text_core else {}
        if slots.sound_core or slots.mimic_mode:
            results.update(sounds.search(slots, None, han=slots.mimic_mode))
        return len(results)

    stats = measure(core, QUERIES)
    gc.collect()
    delta = resident() - baseline
    inventory = {symbol: i for i, symbol in enumerate("skmlpaiueoŋʔn", 1)}
    projection = CompiledPhoneLexicon(frozenset(snapshot.router.paths), inventory)
    gc.collect()
    report = dict(
        phone_groups=sum(map(len, projection.buckets.values())),
        combined_rss_delta_bytes=resident() - baseline,
        rows=len(index.ids),
        terms=len(index.postings),
        router_bm25_build_ms=round((t1 - start) * 1000, 2),
        sounds_build_ms=round((t2 - t1) * 1000, 2),
        rss_delta_bytes=delta,
        core=stats,
    )
    print(report, flush=True)

    def get(q, path="/entries/"):
        response = client.get(path, {"q": q})
        if response.status_code != 200:
            raise RuntimeError(response.status_code)
        return response.data["count"] if path == "/entries/" else len(response.data)

    get(QUERIES[0])
    report["entries"] = measure(get, QUERIES)
    report["suggestions"] = measure(
        lambda q: get(q, "/entries/suggestions/"), ["郎", "langb", "lorng", "父亲"]
    )
    report["entries_repeat"] = measure(get, QUERIES)
    report["suggestions_repeat"] = measure(
        lambda q: get(q, "/entries/suggestions/"), ["郎", "langb", "lorng", "父亲"]
    )

    report["h5_params"] = measure_h5(client)
    gc.collect()
    report["after_http_rss_delta_bytes"] = resident() - baseline
    report["reused"] = catalog(None) is snapshot
    return report


class SyntheticBenchmark(TransactionTestCase):
    def test_search(self):
        seed(Dialect.objects.get(code="莆田", parent__code="莆仙"))
        REPORT.update(benchmark(self.client))
        self.assertEqual(REPORT["rows"], 10000)
        self.assertTrue(REPORT["reused"])
