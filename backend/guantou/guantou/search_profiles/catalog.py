"""Worker-local, public-only search snapshot. Never retain requests or users."""

from array import array
from bisect import bisect_left
from collections import defaultdict
from functools import cached_property
import re
from threading import RLock

from django.db import connection

from ..models import EntryWriting, PronunciationVariant
from ..query_triage import QueryTriageRouter
from ..reading_scheme import flat_spelling
from .revision import revision
from .shared_postings import shared_build
from .bm25_index import BM25Index, LIMIT, ShortCoverage, reviewed

_lock = RLock()
_snapshot = None


def _in_transaction():
    return connection.in_atomic_block or not connection.get_autocommit()


def catalog(scope):
    global _snapshot
    key = frozenset(scope) if scope is not None else None
    if _in_transaction():
        # No uncommitted or rolled-back record may enter a shared snapshot.
        return Catalog(key)
    with _lock:
        version = revision()
        if version is None:
            return Catalog(key)
        if _snapshot is None or (_snapshot.scope, _snapshot.version) != (key, version):
            _snapshot = Catalog(key, version)
        return _snapshot


def warm_station(spec):
    """Build one optional worker snapshot before serving, never warm request pages."""
    global _snapshot
    from lexicon.credits import public_credits
    from siteconfig.stations import root_for, station_query_scope

    station, _, mode = spec.partition(":")
    if not station or mode not in {"sound", "lookup"} or _in_transaction():
        return False
    version = revision()
    if version is None:
        return False
    root = root_for(station)
    key = frozenset(root.descendant_ids()) if root else None
    # Match StationMiddleware, including nested visibility and credit queries.
    # Keep this candidate private until the entire build is current.
    with station_query_scope(key), public_credits(key):
        candidate = Catalog(key, version)
        _ = candidate.book_sources, candidate.reviewed_writings
        sounds = candidate.pronunciations
        if mode == "lookup":
            _ = sounds.local
            _ = candidate.meanings
    with _lock:
        if revision() != version:
            return False
        _snapshot = candidate
        return True


class Catalog:
    def __init__(self, scope, version=None):
        self.scope = scope
        self.version = version
        self.router = QueryTriageRouter(scope)
        self._graph = None
        self._meanings = None
        self._coverage = None
        self._pronunciations = None

    # Unevaluated, public-only templates. Callers always clone/filter before
    # use, so publication and station predicates still execute on every page.
    @cached_property
    def book_sources(self):
        from ..orthography import public_books

        return public_books()

    @cached_property
    def reviewed_writings(self):
        from lexicon.written_forms import indexed_writings

        return indexed_writings(self.scope, include_archived=False)

    @cached_property
    def writing_index_sql(self):
        from django.db.models import F
        from lexicon.written_forms import indexed_writings

        # Only public predicates and this station's scope. Page IDs, spellings
        # and the result of permission checks are never part of the template.
        projection = (
            indexed_writings(self.scope, include_archived=True)
            .order_by()
            .values(box_entry=F("entry_id"), box_text=F("writing__text"))
        )
        return projection.query.sql_with_params()

    @property
    def graph(self):
        # A literal hit needs only the public one-hop graph. Do not tokenize
        # the entire dictionary until a question actually needs ranking.
        with _lock:
            if self.version is not None and _in_transaction():
                return BM25Index.graph(self.scope)
            if self._graph is None:
                self._graph = BM25Index.graph(self.scope)
            return self._graph

    def rank_short(self, text, scope):
        with _lock:
            if (
                self._meanings is None
                and self.version is not None
                and not _in_transaction()
            ):
                coverage = self._coverage or ShortCoverage()
                excluded = (
                    not coverage.possible(text)
                    if self._coverage
                    else coverage.excludes(self.scope, self.graph, text)
                )
                if excluded and revision() == self.version:
                    self._coverage = coverage
                    return {}
        return self.meanings.rank(text, scope)

    @property
    def meanings(self):
        with _lock:
            if self.version is not None and _in_transaction():
                return BM25Index.build(self.scope)
            if self._meanings is None:
                self._coverage = None
                graph = self._graph
                if self.version is None or (
                    graph is not None and revision() != self.version
                ):
                    graph = None
                index = shared_build(self.scope, self.version, graph)
                # SQLite writers do not take this process's snapshot lock.
                # Discard the mixed result if publication changed during build.
                if index is None or (
                    self.version is not None and revision() != self.version
                ):
                    del index
                    index = BM25Index.build(self.scope)
                self._graph = self._meanings = index
            return self._meanings

    @property
    def pronunciations(self):
        with _lock:
            if self._pronunciations is None:
                self._pronunciations = Sounds(self)
            return self._pronunciations


class Sounds:
    def __init__(self, cache):
        self.router = cache.router
        # Positions stay aligned with the sorted spelling keys and buckets.
        # Store full BigAutoField values without a tuple per pronunciation.
        self.entry_ids = array("q")
        self.dialects = array("q")
        self.plans = []
        self.buckets = defaultdict(lambda: array("I"))
        self.keys = []
        entries = reviewed(cache.scope)
        rows = PronunciationVariant.objects.filter(entry__in=entries, status="reviewed")
        if cache.scope is not None:
            rows = rows.filter(dialect_id__in=cache.scope)
        profiles = {pk: p for p, ids in self.router.profiles.items() for pk in ids}
        for pk, region, plan, key, ipa, base, surface in (
            rows.order_by("id")
            .values_list(
                "entry_id",
                "dialect_id",
                "plan_romanization",
                "plan_search",
                "ipa",
                "base_romanization",
                "surface_romanization",
            )
            .iterator()
        ):
            if region not in profiles:
                continue
            profile = profiles[region]
            pos = len(self.plans)
            self.entry_ids.append(pk)
            self.dialects.append(region)
            self.plans.append(plan)
            # Most variants yield two distinct keys. Share the suffix and
            # skip duplicate emission without allocating two temporary sets.
            suffix = b"\0" + pos.to_bytes(4, "little")
            primary = key or flat_spelling(plan)
            phonetic = ipa.casefold()
            original = flat_spelling(base) if base else ""
            if primary:
                self.keys.append(primary.encode() + suffix)
            if phonetic and phonetic != primary:
                self.keys.append(phonetic.encode() + suffix)
            if original and original != primary and original != phonetic:
                self.keys.append(original.encode() + suffix)
            if surface:
                alternate = flat_spelling(surface)
                if alternate and alternate not in (primary, phonetic, original):
                    self.keys.append(alternate.encode() + suffix)
            if plan:
                for bucket in profile.bucket_keys(plan):
                    self.buckets[bucket].append(pos)
        self.keys.sort()

    def _row(self, pos):
        return self.entry_ids[pos], self.dialects[pos], self.plans[pos]

    def positions(self, key, prefix=False):
        needle = key.encode() + (b"" if prefix else b"\0")
        for i in range(bisect_left(self.keys, needle), len(self.keys)):
            value = self.keys[i]
            if not value.startswith(needle):
                break
            yield int.from_bytes(value[-4:], "little")

    @cached_property
    def local(self):
        from heritage.models import Reading
        from lexicon.accents import CHARACTER_SITES, visible_points
        from django.db.models.functions import Length

        lookup = defaultdict(list)
        forms = (
            EntryWriting.objects.filter(is_current=True)
            .exclude(status="rejected")
            .annotate(size=Length("writing__text"))
            .filter(size=1)
            .values_list("entry_id", "writing__text")
        )
        chars = defaultdict(list)
        for pk, char in forms.iterator():
            chars[pk].append(char)
        for pk, region, plan in zip(
            self.entry_ids, self.dialects, self.plans, strict=True
        ):
            if plan and len(plan.split()) == 1:
                for char in chars.get(pk, ()):
                    lookup[char].append((region, flat_spelling(plan)))
        if CHARACTER_SITES:
            points = visible_points(self.router.paths)
            sites = {
                name: points[code]
                for name, code in CHARACTER_SITES.items()
                if code in points
            }
            for place, char, plan in (
                Reading.objects.filter(locality__in=sites)
                .values_list("locality", "character", "pinyin")
                .iterator()
            ):
                if len(char) == 1 and plan:
                    lookup[char].append((sites[place], flat_spelling(plan)))
        return lookup

    def active(self, scope):
        for profile, ids in self.router.profiles.items():
            allowed = ids if scope is None else ids.intersection(scope)
            if allowed:
                yield profile, allowed

    def whole_entries(self, key, scope):
        for pos in self.positions(key):
            if scope is None or self.dialects[pos] in scope:
                yield self.entry_ids[pos]

    def prefix(self, term, scope):
        for profile, allowed in self.active(scope):
            for key in profile.prefix_keys(term):
                if not key:
                    continue
                for pos in self.positions(key, prefix=True):
                    pk, region, plan = self._row(pos)
                    if region in allowed:
                        yield pk, plan

    def search(self, query, scope, *, han=False, whole_keys=None, options=None):
        raw = query.sound_core
        matches = {}
        capped = False
        for profile, allowed in self.active(scope):

            def local(char):
                return [
                    key
                    for region, key in self.local.get(char, ())
                    if region in allowed and key
                ]

            candidates = (
                profile.han_keys(query.text_core, local)
                if han
                else profile.phonetic_keys(raw)
            )
            if query.glued and not han:
                heads = profile.han_keys(query.text_core, local)
                from .base import PhoneticCandidate

                candidates = [
                    PhoneticCandidate(h.key + c.key, "", 0.86, "homophone_approx")
                    for h in heads[:6]
                    for c in candidates[:4]
                ] + candidates[:24]
            checked = not han and profile.checked(raw)
            direct = 0
            for item in candidates:
                for pos in self.positions(item.key):
                    pk, region, plan = self._row(pos)
                    if region not in allowed:
                        continue
                    if checked and plan and not profile.checked_match(raw, plan):
                        continue
                    kind = item.match_kind
                    weight = item.weight
                    if (
                        item.tone
                        and kind in ("plan", "untoned", "buc")
                        and item.tone != "".join(re.findall(r"\d", plan))
                    ):
                        if not plan:
                            continue
                        kind, weight = "untoned_fallback", 0.94
                    if options is not None:
                        options.collect(profile, item, kind, pk, region, plan)
                        # Continue reading whole keys for facets, but never
                        # expand the original bounded ranking or its fallback.
                        if capped:
                            continue
                    if pk not in matches or weight > matches[pk][0]:
                        if whole_keys is not None:
                            whole_keys.add(pk)
                        matches[pk] = (weight, kind)
                        direct += 1
                    if len(matches) >= LIMIT:
                        if options is None:
                            return matches
                        capped = True
            if capped:
                continue
            if not han and direct < 3 and not checked and not query.glued:
                seen = set()
                for bucket in profile.bucket_keys(raw):
                    for pos in self.buckets.get(bucket, ()):
                        pk, region, plan = self._row(pos)
                        if region not in allowed or pk in matches or pos in seen:
                            continue
                        if len(seen) >= LIMIT:
                            break
                        seen.add(pos)
                        score = profile.similarity(raw, plan)
                        if score >= 0.72:
                            matches[pk] = (0.70 * score, "fuzzy_sound")
        return matches
