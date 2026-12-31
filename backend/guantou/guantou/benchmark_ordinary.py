"""Fixed-candidate synthetic pilot. Run explicitly through Django's test runner."""

from copy import copy
from unittest.mock import patch

from django.test import TransactionTestCase

from .benchmark_search import seed
from .entry_search import EntrySearch
from .models import Dialect, Entry, PronunciationVariant
from .reading_scheme import flat_spelling
from .smart_search import SmartSearch

# One-based positions within the synthetic fixture, not production identifiers.
TASKS = (
    ("scheme", "lorng2 ba5", 1),
    ("scheme", "lorngba", 1),
    ("mandarin", "langba", 1),
    ("mandarin", "zhang", 7),
    ("mimic", "郎爸", 1),
    ("mimic", "读起来像阿巴的是什么字", 6),
    ("fuzzy", "fu", 8),
    ("fuzzy", "di", 3),
    ("sandhi", "a la", 5),
    ("sandhi", "ang ma", 9),
)


def replay(search, direct, original, extras):
    """Only reposition already admitted IDs. Keep all other relative orders."""
    smart = search.smart
    cut = smart.first_partial
    if cut is None or smart.query.route != "ROUTE_PHONETIC":
        return [original + extras] + [direct + extras] * 3
    sounds = smart.cache.pronunciations
    scope = search.reading_scope
    whole = set(direct[:cut])
    whole.update(sounds.whole_entries(search.keyword_reading.flat, scope))
    keys = set()
    sounds.search(smart.query, scope, whole_keys=keys)
    lead = [pk for pk in original if pk in whole]
    tail = [pk for pk in original if pk not in whole]
    arms = [original + extras]
    for count in (0, 1, 3):
        promoted = [pk for pk in extras if pk in keys][:count]
        arms.append(
            lead + promoted + tail + [pk for pk in extras if pk not in promoted]
        )
    return arms


class OrdinaryRankingPilot(TransactionTestCase):
    def test_fixed_candidates(self):
        root = Dialect.objects.get(code="莆仙", parent__code="闽")
        point = Dialect.objects.get(code="莆田", parent=root)
        self.assertFalse(Entry.objects.exists())
        seed(point)
        targets = list(Entry.objects.order_by("pk").values_list("pk", flat=True)[:9])
        for pk, plan in zip(targets[6:], ("zang1", "hu1", "ang1 ba2"), strict=True):
            PronunciationVariant.objects.filter(entry_id=pk).update(
                base_romanization=plan,
                plan_romanization=plan,
                plan_search=flat_spelling(plan),
            )

        ordered = EntrySearch.ordered_ids
        expand = SmartSearch.expand
        original = []
        arms = []

        def capture_order(search, queryset):
            original[:] = search.ordered(queryset).values_list("pk", flat=True)
            return ordered(search, queryset)

        def capture_expansion(smart, search, direct, visible, recording):
            # Re-run without promotion to recover E in its original order.
            # This instrumentation must never run inside a latency benchmark.
            probe = copy(smart)
            probe.kinds = {}
            probe.first_partial = None
            baseline = expand(probe, search, direct, visible, recording)
            admitted = set(direct)
            extras = [pk for pk in baseline if pk not in admitted]
            live = expand(smart, search, direct, visible, recording)
            arms[:] = replay(search, direct, original, extras) + [live]
            return live

        with patch.object(EntrySearch, "ordered_ids", capture_order), patch.object(
            SmartSearch, "expand", capture_expansion
        ):
            for group, term, number in TASKS:
                arms.clear()
                response = self.client.get(
                    "/entries/",
                    dict(
                        search=term,
                        dialect_id=root.pk,
                        dialect_scope="subtree",
                        implicit_station_root=1,
                        include_concepts=1,
                        include_writing_index=1,
                        page=1,
                        page_size=20,
                    ),
                    HTTP_X_BOX_STATION="pxm",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(arms), 5)
                self.assertEqual(
                    arms[-1][:20], [item["id"] for item in response.data["results"]]
                )
                for arm in arms:
                    self.assertEqual(len(set(arm)), len(arm))
                    self.assertEqual(set(arm), set(arms[-1]))
                ranks = [arm.index(targets[number - 1]) + 1 for arm in arms]
                print(group, term, len(arms[-1]), ranks)
                self.assertLessEqual(ranks[-1], 2)
