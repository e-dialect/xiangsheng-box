"""Compose deterministic search hints with the existing public API, before paging."""

import re
from array import array
from itertools import islice

from django.db.models import Q
from lexicon.credits import public_note
from lexicon.presentation import public_evidenced_gloss

from .models import Dialect, EntrySense, EntryWriting
from .query_triage import HAN
from .reading_scheme import flat_spelling
from .reading_scope import reading_subtree
from .search_profiles.catalog import catalog
from .search_profiles.bm25_index import LIMIT, searchable

LABELS = {
    "reverse_sandhi": "按连读实音匹配",
    "homophone_approx": "近音候选",
    "fuzzy_sound": "近似读音",
    "buc": "平话字转写",
    "cross_accent": "跨片区近音",
    "untoned_fallback": "未命中指定声调，按无调匹配",
    "untoned": "无调匹配",
    "original": "原记录",
    "plan": "方案拼音",
    "bm25": "相关释义",
    "related_concept": "相关概念",
    "concept": "概念别名",
    "writing": "词头或异写",
}


def hint(kind, text):
    return {"kind": kind, "label": LABELS[kind], "matched_text": text}


class SoundOptions:
    """Request-only facets. Keep postings private until access checks finish."""

    def __init__(self, params, router):
        self.router = router
        self.region = params.get("sound_region")
        self.filters = {
            field: params.get("sound_" + field)
            for field in ("initial", "final", "tone")
            if params.get("sound_" + field)
        }
        self.postings = {}
        self.rows = {}
        self.selected = set()

    def collect(self, profile, item, kind, pk, dialect, plan):
        # The index includes surface and IPA aliases. Offer citation forms only.
        if not plan or flat_spelling(plan) != item.key:
            return
        key = dialect, plan
        if key not in self.postings:
            parts = profile.sound_parts(plan)
            if not parts or (
                item.tone and item.tone != parts["tone"] and kind != "untoned_fallback"
            ):
                return
            self.postings[key] = (parts, kind, profile.root_code, set())
        self.postings[key][3].add(pk)

    def intersect(self, matched):
        # Intersect after ranking and authorization, before pagination. No
        # entry IDs from other districts or excluded results enter the facets.
        if not self.postings:
            return [] if self.region else matched
        eligible = set(matched)
        selected_ids = set()
        for key, (parts, kind, profile, ids) in self.postings.items():
            if eligible.isdisjoint(ids):
                continue
            dialect, plan = key
            self.rows[key] = {
                **parts,
                "form": plan,
                "profile": profile,
                "dialect": {
                    **self.router.describe(dialect),
                    "qualified_code": self.router.paths[dialect],
                },
                "kind": kind,
                "label": LABELS[kind],
            }
            if self.region == str(dialect) and all(
                value == ":" + parts[field] for field, value in self.filters.items()
            ):
                self.selected.add(key)
                selected_ids.update(ids)
        self.postings.clear()
        if not self.region:
            return matched
        return [pk for pk in matched if pk in selected_ids]

    def annotate(self, row, core):
        variants = [
            r
            for r in row["pronunciation_variants"]
            if r["status"] == "reviewed"
            and not r.get("inferred")
            and (r["dialect"]["id"], r["plan_romanization"]) in self.selected
        ]
        row["pronunciation_variants"] = variants
        if row.get("reading_match", {}).get("variant_id") not in {
            r["id"] for r in variants
        }:
            row.pop("reading_match", None)
        if variants:
            first = variants[0]
            kind = self.rows[(first["dialect"]["id"], first["plan_romanization"])][
                "kind"
            ]
            row["match_info"] = hint(kind, core)


class SmartSearch:
    def __init__(self, raw, station, selected, params):
        self.cache = catalog(station)
        self.query = self.cache.router.parse(raw)
        self.inferred = None
        self.scope = selected
        implicit_root = (
            params.get("implicit_station_root") == "1"
            and params.get("dialect_scope") == "subtree"
            and station
            and selected
            and set(selected) == set(station)
        )
        if (
            (selected is None or implicit_root)
            and params.get("infer_dialect") != "0"
            and self.query.inferred_id
        ):
            node = Dialect.objects.get(pk=self.query.inferred_id)
            self.scope = reading_subtree(node, station)
            self.inferred = self.cache.router.describe(node.pk)
        self.kinds = {}
        self.extra_ids = set()
        self.first_partial = None
        self.options = None
        if (
            params.get("include_sound_options") == "1"
            and self.query.route == "ROUTE_PHONETIC"
            and (params.get("sound_region") or params.get("page", "1") == "1")
        ):
            self.options = SoundOptions(params, self.cache.router)

    def expand(self, search, direct, visible, recording):
        try:
            return self._expand(search, direct, visible, recording)
        except (OSError, ValueError, UnicodeError, EOFError):
            # Missing or damaged optional language material cannot remove the
            # ordinary search results. Do not log the question or the audio.
            self.kinds.clear()
            self.options = None
            return direct

    def _expand(self, search, direct, visible, recording):
        q = self.query
        scope = search.reading_scope
        scores = {}
        semantic = {}
        if search.mode == "all" and q.text_core:
            if not direct or q.sound_core or q.intent == "ASK_HOW_TO_SAY":
                if (
                    not direct
                    and not q.sound_core
                    and (q.mimic_mode or q.intent == "GENERAL_LOOKUP")
                    and re.fullmatch(HAN + "{2,4}", q.keywords)
                ):
                    semantic = self.cache.rank_short(q.keywords, scope)
                else:
                    semantic = self.cache.meanings.rank(q.keywords, scope)
                for pk, score in semantic.items():
                    scores[pk] = score / (score + 1)
                    self.kinds[pk] = "bm25"
            for pk in islice(self.cache.graph.neighbors(q.keywords), LIMIT):
                if pk not in direct and pk not in scores:
                    scores[pk] = 0
                    self.kinds[pk] = "related_concept"
        imitate = q.mimic_mode or (not direct and not semantic)
        han = not q.sound_core and imitate and re.fullmatch(HAN + "{1,4}", q.text_core)
        whole_keys = set() if self.first_partial is not None else None
        if q.sound_core or han:
            sounds = self.cache.pronunciations.search(
                q, scope, han=bool(han), whole_keys=whole_keys, options=self.options
            )
            for pk, (weight, kind) in sounds.items():
                scores[pk] = (
                    1
                    + weight
                    + (
                        2 + scores.get(pk, 0)
                        if pk in semantic or pk in direct and q.text_core
                        else 0
                    )
                )
                self.kinds[pk] = kind
        if not scores:
            return direct
        candidates = set(scores)
        candidates.difference_update(direct)
        extras = sorted(candidates, key=lambda pk: (-scores[pk], pk))[:LIMIT]
        # These bounded candidates are disjoint from direct, including when
        # custom sorting later interleaves both sets.
        self.extra_ids = set(extras)
        if extras:
            allowed = search.apply(
                visible.filter(pk__in=extras, status="reviewed", visibility=True),
                recording,
                include_keyword=False,
            )
            if search.params.get("ordering"):
                return list(
                    visible.filter(
                        pk__in=set(direct).union(allowed.values_list("pk", flat=True))
                    )
                    .order_by(search.ordering, "-id")
                    .values_list("pk", flat=True)
                )
            eligible = set(allowed.values_list("pk", flat=True))
            extras = [pk for pk in extras if pk in eligible]
        for pk in direct:
            if not q.sound_core or (
                not q.text_core and self.kinds.get(pk) != "untoned_fallback"
            ):
                self.kinds.pop(pk, None)
        if isinstance(direct, array):
            extras = array("q", extras)
        if search.params.get("ordering"):
            return direct + extras
        if q.route == "ROUTE_MIXED" or (han and q.mimic_mode):
            return sorted(direct + extras, key=lambda pk: -scores.get(pk, 0))
        if whole_keys and extras:
            # Only explicit profile keys qualify, never bucket similarity.
            # Reorder after access checks, before pagination. Leave room for
            # literal fragments and keep the original labelled fallback tail.
            promoted = [pk for pk in extras if pk in whole_keys][:3]
            if not promoted:
                return direct + extras
            # A complete original may lack a curated plan_search. Keep its
            # indexed untoned base/surface key ahead of approximate hits.
            native = set(direct).intersection(
                self.cache.pronunciations.whole_entries(
                    search.keyword_reading.flat, scope
                )
            )
            at = self.first_partial
            return (
                direct[:at]
                + [pk for pk in direct[at:] if pk in native]
                + promoted
                + [pk for pk in direct[at:] if pk not in native]
                + [pk for pk in extras if pk not in promoted]
            )
        return direct + extras

    @property
    def needs_answers(self):
        return self.query.intent != "GENERAL_LOOKUP" and not self.query.mimic_mode

    def decorate(self, data, objects, scope):
        rows = data["results"]
        q = self.query
        answers = []
        for row in rows:
            kind = self.kinds.get(row["id"])
            if kind:
                row["match_info"] = hint(kind, q.core)
            if self.options and self.options.selected:
                self.options.annotate(row, q.core)
                continue
            if (
                not self.needs_answers
                or len(answers) >= 4
                or kind
                or row.get("reading_match", {}).get("kind") == "cross_accent"
            ):
                continue
            obj = objects[row["id"]]
            if obj.visibility and row["status"] == "reviewed":
                answer = evidenced_answer(row, obj, scope)
                if answer:
                    answers.append(answer)
        router = self.cache.router
        top = self.kinds.get(rows[0]["id"]) if rows else None
        data["search_meta"] = {
            "intent": q.intent,
            "route": q.route,
            "normalized_query": q.core,
            "inferred_dialect": self.inferred,
            "dialect_candidates": (
                [router.describe(i) for i in q.extracted_dialect_ids]
                if len(q.extracted_dialect_ids) > 1
                else []
            ),
            "match_tier": top or ("direct" if rows else "none"),
            "fallback_used": bool(top),
            "answer_summary": answers,
        }
        if self.options and self.options.rows:
            data["search_meta"]["sound_options"] = list(self.options.rows.values())


def evidenced_answer(row, obj, scope):
    # Match only clips explicitly bound to this version of the reading.
    bindings = {
        link.recording_id: link.sense.bound_pronunciation_id
        for link in getattr(obj, "available_recording_links", ())
        if link.sense_id
    }

    def allowed(pk):
        return scope is None or pk in scope

    readings = [
        r
        for r in row["pronunciation_variants"]
        if r["status"] == "reviewed"
        and not r.get("inferred")
        and allowed(r["dialect"]["id"])
    ]
    clips = [c for c in row["public_recordings"] if allowed(c["usage_dialect"]["id"])]
    books = row["book_sources"]
    if not books and not clips:
        return None
    glosses = [
        public_note(
            public_evidenced_gloss(
                s.gloss,
                getattr(obj, "public_book_sources", ()),
                sense_number=s.sense_number,
            )
        )
        for s in obj.card_senses
        if s.status == EntrySense.Status.REVIEWED
        and (
            not s.bound_pronunciation_id
            or any(r["id"] == s.bound_pronunciation_id for r in readings)
        )
    ]
    results = []
    for r in readings:
        point = r["dialect"]["id"]
        ids = [
            c["id"]
            for c in clips
            if c["usage_dialect"]["id"] == point
            and c["reading_type"] == r["reading_type"]
            and bindings.get(c["id"]) == r["id"]
        ]
        results.append(
            {
                "dialect": r["dialect"]["name"],
                "ipa": r["ipa"],
                "plan_romanization": r["plan_romanization"],
                "recording_ids": ids,
            }
        )
    return {
        "entry_id": row["id"],
        "writings": [f["text"] for f in row["display_writings"]],
        "glosses": glosses or ([row["summary"]] if row["summary"] else []),
        "readings": results,
        "source_count": len(books),
        "recording_count": len(clips),
    }


def suggest(term, station, selected):
    from lexicon.queries import public_expression_links, public_concept_profiles

    cache = catalog(station)
    if selected is not None and station is not None:
        selected = set(selected).intersection(station)
    forms = EntryWriting.objects.filter(is_current=True).exclude(status="rejected")
    links = (
        public_expression_links(station)
        .filter(concept__in=public_concept_profiles())
        .filter(
            Q(concept__label__istartswith=term)
            | Q(
                concept__lexicon_aliases__public=True,
                concept__lexicon_aliases__label__istartswith=term,
            )
        )
    )
    entries = searchable(station)
    regional = (
        entries if selected is None else entries.filter(usage_dialect_id__in=selected)
    )
    result = {}

    def take(rows, kind):
        for pk in rows.order_by("-updated_at", "-id").values_list("pk", flat=True)[:8]:
            result.setdefault(pk, (kind, ""))

    take(
        regional.filter(
            pk__in=forms.filter(writing__text__istartswith=term).values("entry_id")
        ),
        "writing",
    )
    if len(result) < 8:
        take(regional.filter(pk__in=links.values("sense__entry_id")), "concept")
    if len(result) < 8 and not re.search(HAN, term):
        for pk, plan in cache.pronunciations.prefix(term, selected):
            result.setdefault(pk, ("plan", plan))
            if len(result) >= 8:
                break
    if len(result) < 8:
        take(
            regional.filter(
                Q(summary__icontains=term)
                | Q(
                    pk__in=forms.filter(writing__text__icontains=term).values(
                        "entry_id"
                    )
                )
            ),
            "bm25",
        )
    return dict(islice(result.items(), 8))
