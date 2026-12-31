"""Search independent entry relations without joining their Cartesian product."""

import re
from array import array
from functools import cached_property
from itertools import islice

from django.db import connection
from django.db.models import (
    BooleanField,
    Case,
    Exists,
    Func,
    Min,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce, Lower, Replace
from django.db.models.lookups import Exact, In

from lexicon.models import ConceptAlias, SourceRecord
from utils.exceptions.types.bad_request import BadRequestException

from .orthography import filter_writing_type
from .reading_scheme import flat_spelling, has_shared_contour
from .models import (
    Concept,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    UsageAttestation,
    WritingForm,
)

MODES = {"all", "literal", "concept", "sound", "example"}
CROSS_ACCENT = "cross_accent"
ORIGINAL_SPELLINGS = ("base_romanization", "surface_romanization")
OTHER_KEYWORD = 50
PARTIAL_READING = 100
ORDERINGS = {"updated_at", "-updated_at", "created_at", "-created_at", "id", "-id"}
SMALL_EVIDENCE_MATCH_LIMIT = 128


def ids(queryset, field="entry_id"):
    return queryset.order_by().values_list(field, flat=True)


def matches(fields, value, lookup="icontains"):
    return Q(*(Q(**{f"{field}__{lookup}": value}) for field in fields), _connector=Q.OR)


def _compact_plan_expression(field="plan_romanization"):
    from .search_profiles.buc import _SYLLABLE_SEPARATORS

    expr = Lower(field)
    for separator in _SYLLABLE_SEPARATORS:
        expr = Replace(expr, Value(separator), Value(""))
    return expr


def _whole_alternate_match(keys):
    # Empty and single-key aliases do not need three LIKEs per candidate.
    # Preserve exact comparisons for single keys and delimiter boundaries for
    # multiple keys. Never compare a substring without both boundaries.
    exact = (
        Q(plan_alternates=keys[0]) if len(keys) == 1 else Q(plan_alternates__in=keys)
    )
    compound = [
        Q(plan_alternates__startswith=key + "|")
        | Q(plan_alternates__endswith="|" + key)
        | Q(plan_alternates__contains="|" + key + "|")
        for key in keys
    ]
    boundary = Q(*compound, _connector=Q.OR)
    if len(keys) == 1:
        return exact | boundary
    return exact | (Q(plan_alternates__contains="|") & boundary)


class ReadingMatch:
    def __init__(self, term, fields, *, allow_plan, puxian_ids=(), reading_scope=None):
        from .search_profiles.buc import reading_query_plan

        plan = reading_query_plan(term) if allow_plan else None
        explicit = self.explicit_buc = bool(plan and plan["explicit_buc"])
        # variants() already filters every matching reading to reading_scope.
        # Only elide the repeated language predicate when this implies Puxian.
        language = (
            Q()
            if reading_scope and set(reading_scope).issubset(puxian_ids)
            else Q(dialect_id__in=puxian_ids)
        )
        self.flat = plan["flat"] if plan else ""
        self.alternate = None
        self.rules = [
            (10, "original", matches(fields, term, "iexact")),
            (20, "original", matches(fields, term)),
        ]
        if plan:
            # Normalize the stored value once per rank, not once per BUC
            # alternative. Keep primary and secondary precedence separate.
            compact_plan = _compact_plan_expression()
            if plan["primary_toned"]:
                toned_q = Q(In(compact_plan, plan["primary_toned"]))
                if connection.vendor == "sqlite" and not any(
                    re.search("[0-9]", key) for key in plan["primary_toned"]
                ):
                    # Removing separators never removes digits. Plain input
                    # cannot equal a numbered citation form, but plan_search
                    # and cross-accent fallback must still be evaluated.
                    numbered = Func(
                        Value("*[0-9]*"),
                        "plan_romanization",
                        function="GLOB",
                        output_field=BooleanField(),
                    )
                    toned_q = ~Q(numbered) & toned_q
                self.rules.append((30, "plan", toned_q))
            untoned = (
                Q(plan_search=plan["primary_untoned"][0])
                if len(plan["primary_untoned"]) == 1
                else Q(plan_search__in=plan["primary_untoned"])
            )
            # A typed tone is binding on uncurated, user-supplied transcriptions.
            # With a documented citation form we may offer a labelled fallback.
            if plan["binding_tone"]:
                untoned &= ~Q(plan_romanization="")
            self.rules.append((40, "untoned", untoned))
            if plan["secondary_toned"]:
                buc_toned_q = Q(In(compact_plan, plan["secondary_toned"]))
                self.rules.append((41, "plan", buc_toned_q))
            if plan["secondary_untoned"]:
                buc_untoned = (
                    Q(plan_search=plan["secondary_untoned"][0])
                    if len(plan["secondary_untoned"]) == 1
                    else Q(plan_search__in=plan["secondary_untoned"])
                )
                if plan["binding_tone"]:
                    buc_untoned &= ~Q(plan_romanization="")
                self.rules.append((42, "untoned", buc_untoned))
            # Only native plan spellings are shared across branches. A BUC
            # expansion must match a reading in the Puxian subtree itself.
            if explicit:
                self.alternate = language & _whole_alternate_match(
                    plan["alternate_flats"]
                )
            else:
                self.alternate = _whole_alternate_match([plan["flat"]])
                if len(plan["alternate_flats"]) > 1:
                    self.alternate |= language & _whole_alternate_match(
                        plan["alternate_flats"][1:]
                    )
            self.rules = [
                (
                    rank,
                    kind,
                    (
                        condition & language
                        if rank in (41, 42) or explicit and rank >= 30
                        else condition
                    ),
                )
                for rank, kind, condition in self.rules
            ]
            if explicit and language:
                # A tone mark can also belong to a different language. Preserve
                # its original lookup on that row, never the BUC projection.
                native = flat_spelling(term)
                if native:
                    compact = Replace(Lower("plan_romanization"), Value(" "), Value(""))
                    joined = "".join(term.casefold().split())
                    untoned = Q(plan_search=native)
                    if any(ch.isdigit() for ch in term):
                        untoned &= ~Q(plan_romanization="")
                    self.rules.extend(
                        [
                            (30, "plan", ~language & Q(Exact(compact, Value(joined)))),
                            (40, "untoned", ~language & untoned),
                        ]
                    )
                    self.alternate |= ~language & _whole_alternate_match([native])
            self.rules.append((60, CROSS_ACCENT, self.alternate))

    def condition(self, *, include_alternates=True):
        # The original contains rule already admits every exact original hit.
        return Q(
            *(
                condition
                for _, kind, condition in self.rules[1:]
                if include_alternates or kind != CROSS_ACCENT
            ),
            _connector=Q.OR,
        )

    def whole_first(self):
        # Keep original priority for a whole key or an uncurated record
        # where we cannot establish that the original is only a fragment.
        # MIN ignores unrelated variants via NULL.
        exact, partial, *plans = self.rules
        return Case(
            When(exact[2], then=Value(exact[0])),
            When(
                partial[2] & Q(plan_search__in=("", self.flat)), then=Value(partial[0])
            ),
            *(When(condition, then=Value(rank)) for rank, _, condition in plans),
            When(partial[2], then=Value(PARTIAL_READING)),
        )

    def order(self):
        return Case(
            *(When(condition, then=Value(rank)) for rank, _, condition in self.rules),
            default=Value(OTHER_KEYWORD),
        )

    def kinds(self):
        return {rank: kind for rank, kind, _ in self.rules}


def visible_reading(row, kind):
    plan = row["plan_romanization"].strip()
    version = row["plan_version"]
    if version and not all(
        re.fullmatch(r"[^\s\d]+[1-7]", syllable) for syllable in plan.split()
    ):
        plan = ""
    payload = {
        "kind": kind,
        "variant_id": row["pk"],
        "ipa": row["ipa"],
        "plan_romanization": plan,
        "plan_version": version,
        "dialect_id": row["dialect_id"],
        "dialect_name": row["dialect__name"],
    }
    if row.get("entry__visibility") and has_shared_contour(row):
        payload.update(
            shared_contour=True,
            surface_romanization=row["surface_romanization"],
            status=row["status"],
        )
    elif not version:
        payload.update(
            base_romanization=row["base_romanization"],
            surface_romanization=row["surface_romanization"],
        )
    return payload


class SQLiteExampleMatch(Func):
    output_field = BooleanField()

    def __init__(self, column, query):
        super().__init__(column)
        self.pattern = f"%{connection.ops.prep_for_like_query(query)}%"

    def as_sql(self, compiler, connection, **extra_context):
        column, params = compiler.compile(self.source_expressions[0])
        expression = f"""
            EXISTS (
                SELECT 1 FROM json_each({column}) item
                WHERE CASE WHEN item.type = 'text'
                    THEN item.value LIKE %s ESCAPE '\\'
                    WHEN item.type = 'object' THEN
                        json_extract(item.value, '$.text') LIKE %s ESCAPE '\\'
                        OR json_extract(item.value, '$.content') LIKE %s ESCAPE '\\'
                        OR json_extract(item.value, '$.translation') LIKE %s ESCAPE '\\'
                        OR json_extract(item.value, '$.explain') LIKE %s ESCAPE '\\'
                    ELSE 0 END
            )
        """
        return expression, (*params, *([self.pattern] * 5))


def example_matches(query, scope=None):
    from lexicon.credits import public_note
    from lexicon.example_queries import matching_examples
    from lexicon.queries import public_records

    found = matching_examples(query, scope)
    legacy_rows = EntrySense.objects.exclude(examples=[])
    if not legacy_rows.exists():
        return EntrySense.objects.filter(pk__in=found)
    # Published citations and the old editable JSON can coexist. Never search
    # hidden references, phonetic metadata, field names or recording IDs.
    owned = SourceRecord.objects.filter(entry_id=OuterRef("entry_id"), owns_entry=True)
    visible = public_records(scope).filter(
        entry_id=OuterRef("entry_id"), owns_entry=True
    )
    permit = ~Exists(owned) | (Q(status=EntrySense.Status.REVIEWED) & Exists(visible))
    literal = (
        Q(SQLiteExampleMatch("examples", query))
        if connection.vendor == "sqlite"
        else Q(examples__icontains=query)
    )
    # Avoid invoking json_each for the common empty array.
    legacy = legacy_rows.filter(literal & permit).values_list("pk", "examples")
    term = query.casefold()
    for pk, examples in legacy.iterator(chunk_size=500):
        if pk in found or not isinstance(examples, list):
            continue
        for example in examples:
            values = (
                [
                    example.get(key)
                    for key in ("text", "content", "translation", "explain")
                ]
                if isinstance(example, dict)
                else [example]
            )
            if any(
                isinstance(value, str) and term in public_note(value).casefold()
                for value in values
            ):
                found.add(pk)
                break
    return EntrySense.objects.filter(pk__in=found)


class EntrySearch:
    def __init__(self, request, selected_dialects, recording_links, concept_links):
        self.params = request.query_params
        self.term = (self.params.get("q") or self.params.get("search") or "").strip()
        self.mode = self.params.get("mode", "all")
        self.ordering = self.params.get("ordering", "-updated_at")
        sound_scope = self.params.get("sound_scope", "all")
        self.only_cross_accent = sound_scope == CROSS_ACCENT
        if self.mode not in MODES:
            raise BadRequestException("不支持该搜索方式")
        if sound_scope not in {"", "all", CROSS_ACCENT} or (
            self.only_cross_accent and self.mode != "sound"
        ):
            raise BadRequestException("读音检索范围无效")
        if self.ordering not in ORDERINGS:
            raise BadRequestException("不支持该 ordering")
        if len(self.term) > 120:
            raise BadRequestException("检索词最多 120 个字符")
        self.station_scope = getattr(request, "station_scope_ids", None)
        self.smart = None
        raw = self.params.get("raw_q") or self.term
        if len(raw) > 120:
            raise BadRequestException("检索词最多 120 个字符")
        if (
            raw.strip()
            and self.mode in {"all", "sound"}
            and not self.only_cross_accent
            and not any(self.params.get(k) for k in ("ipa", "romanization", "status"))
        ):
            from .smart_search import SmartSearch

            self.smart = SmartSearch(
                raw, self.station_scope, selected_dialects, self.params
            )
            selected_dialects = self.smart.scope
            self.term = self.smart.query.core or self.term
        self.region_ids = selected_dialects
        if self.region_ids is not None and self.station_scope is not None:
            self.region_ids = set(self.region_ids).intersection(self.station_scope)
        self.reading_scope = (
            self.region_ids if self.region_ids is not None else self.station_scope
        )
        self.ipa = self.params.get("ipa", "").strip()
        self.romanization = self.params.get("romanization", "").strip()
        puxian_ids = ()
        if self.romanization or (self.term and self.mode in {"all", "sound"}):
            from .search_profiles.catalog import catalog
            from .search_profiles.registry import get_search_profile

            router = (
                self.smart.cache.router
                if self.smart
                else catalog(self.station_scope).router
            )
            puxian_ids = router.profiles.get(get_search_profile("闽.莆仙"), ())
        self.keyword_reading = (
            ReadingMatch(
                self.term,
                ("ipa", *ORIGINAL_SPELLINGS),
                allow_plan=True,
                puxian_ids=puxian_ids,
                reading_scope=self.reading_scope,
            )
            if self.term and self.mode in {"all", "sound"}
            else None
        )
        if self.smart and self.keyword_reading:
            sound = self.smart.query.sound_core
            for profile, ids_ in self.smart.cache.router.profiles.items():
                if sound and profile.checked(sound):
                    # Legacy flat_spelling drops the checked tone. Never let its
                    # open-syllable result override an explicit glottal coda.
                    allowed = {c.key for c in profile.phonetic_keys(sound)}
                    guard = (
                        ~Q(dialect_id__in=ids_)
                        | Q(plan_search__in=allowed)
                        | Q(plan_search="")
                    )
                    self.keyword_reading.rules = [
                        (rank, kind, condition & guard)
                        for rank, kind, condition in self.keyword_reading.rules
                    ]
        self.romanization_reading = (
            ReadingMatch(
                self.romanization,
                ORIGINAL_SPELLINGS,
                allow_plan=True,
                puxian_ids=puxian_ids,
                reading_scope=self.reading_scope,
            )
            if self.romanization
            else None
        )
        self.explicit_ipa = (
            ReadingMatch(self.ipa, ("ipa",), allow_plan=False) if self.ipa else None
        )
        self._recording_links = recording_links
        self._concept_links = concept_links
        self.writings = EntryWriting.objects.filter(is_current=True).exclude(
            status=EntryWriting.Status.REJECTED
        )

    @cached_property
    def recording_links(self):
        return self._recording_links()

    @cached_property
    def concept_links(self):
        links = self._concept_links()
        if self.station_scope is not None:
            return links.filter(
                Q(lexicon_sources__isnull=True)
                | Q(
                    lexicon_sources__record__edition__public=True,
                    lexicon_sources__record__entry__usage_dialect_id__in=self.station_scope,
                )
            )
        return links

    def variants(self, *, active_conditions):
        rows = PronunciationVariant.objects.exclude(
            status=PronunciationVariant.Status.REJECTED
        )
        if self.reading_scope is not None:
            rows = rows.filter(dialect_id__in=self.reading_scope)
        if active_conditions and self.ipa:
            rows = rows.filter(ipa__icontains=self.ipa)
        if active_conditions and self.romanization_reading:
            rows = rows.filter(self.romanization_reading.condition())
        return rows

    def cross_accent_entries(self):
        rule = self.ranked_reading()
        if rule is None or rule.alternate is None:
            return Q(pk__in=[])
        variants = self.variants(active_conditions=True)
        direct = variants.filter(
            rule.condition(include_alternates=False), entry_id=OuterRef("pk")
        )
        return Q(pk__in=ids(variants.filter(rule.alternate))) & ~Exists(direct)

    def cited_entry_branches(self, sources):
        available_recording = self.recording_links.filter(
            recording_id=OuterRef("recording_id")
        )
        unavailable_claim = EvidenceLink.objects.filter(
            ~Exists(available_recording),
            evidence_id=OuterRef("pk"),
            recording_id__isnull=False,
        )
        sources = sources.exclude(sourcerecord__edition__public=False).filter(
            ~Exists(unavailable_claim)
        )
        if self.station_scope is not None:
            sources = sources.filter(
                Q(sourcerecord__isnull=True)
                | Q(sourcerecord__entry__usage_dialect_id__in=self.station_scope)
            )
        claims = EvidenceLink.objects.filter(evidence__in=sources)
        pron_claims = claims.filter(pronunciation_variant__isnull=False).exclude(
            pronunciation_variant__status=PronunciationVariant.Status.REJECTED
        )
        if self.station_scope is not None:
            pron_claims = pron_claims.filter(
                pronunciation_variant__dialect_id__in=self.station_scope
            )
        return (
            ids(claims.filter(entry__isnull=False)),
            ids(claims.filter(sense__isnull=False), "sense__entry_id"),
            ids(
                pron_claims,
                "pronunciation_variant__entry_id",
            ),
            ids(self.recording_links.filter(evidence_links__evidence__in=sources)),
            ids(
                self.recording_links.filter(
                    recording__evidence_links__evidence__in=sources
                )
            ),
        )

    def matching_evidence_text(self):
        sources = EvidenceRecord.objects.filter(
            matches(("original_writing", "original_gloss"), self.term)
        )
        if connection.vendor == "sqlite":
            # Several claim types read the same evidence text. Find a small
            # candidate set once, then check text and access in the final query.
            candidates = list(ids(sources, "pk")[: SMALL_EVIDENCE_MATCH_LIMIT + 1])
            if not candidates:
                return None
            if len(candidates) <= SMALL_EVIDENCE_MATCH_LIMIT:
                sources = sources.filter(pk__in=candidates)
        return sources

    @cached_property
    def has_concept_links(self):
        # Request-local emptiness check only. Never probe private labels.
        return EntrySenseConcept.objects.exists()

    def concept_entries(self, *, exact=False):
        lookup = "iexact" if exact else "icontains"
        aliases = ConceptAlias.objects.filter(public=True).filter(
            matches(("label",), self.term, lookup)
        )
        matching = Concept.objects.filter(matches(("label", "code"), self.term, lookup))
        return ids(
            self.concept_links.filter(
                concept_id__in=ids(matching, "pk").union(
                    ids(aliases, "concept_id"), all=True
                )
            ),
            "sense__entry_id",
        )

    def term_entries(self):
        branches = []
        if self.mode in {"all", "literal"}:
            forms = WritingForm.objects.filter(
                matches(("text", "normalized_text"), self.term)
            )
            branches.append(ids(self.writings.filter(writing_id__in=ids(forms, "pk"))))
        if self.keyword_reading:
            branches.append(
                ids(
                    self.variants(active_conditions=True).filter(
                        self.keyword_reading.condition()
                    )
                )
            )
        if self.mode == "concept" or (self.mode == "all" and self.has_concept_links):
            branches.append(self.concept_entries())
        if self.mode in {"all", "example"}:
            branches.append(ids(example_matches(self.term, self.station_scope)))
        if self.mode == "all":
            branches.extend(
                [
                    ids(
                        Entry.objects.filter(
                            matches(("summary", "identity_note"), self.term)
                        ),
                        "pk",
                    ),
                    ids(EntrySense.objects.filter(gloss__icontains=self.term)),
                ]
            )
            sources = self.matching_evidence_text()
            if sources is not None:
                branches.extend(self.cited_entry_branches(sources))
        first, *others = branches
        return Q(pk__in=first.union(*others, all=True) if others else first)

    def apply(self, queryset, has_recording, *, include_keyword=True):
        params = self.params
        if entry_status := params.get("status"):
            queryset = queryset.filter(status=entry_status)
        writing = params.get("writing", "").strip()
        writing_type = params.get("writing_type")
        if writing or writing_type:
            writer = self.writings
            if writing:
                writer = writer.filter(writing__text__iexact=writing)
            if writing_type:
                writer = filter_writing_type(writer, writing_type)
            queryset = queryset.filter(pk__in=ids(writer))

        kind, citation = params.get("source_type"), params.get("source", "").strip()
        if self.term or kind or citation:
            owned_sources = SourceRecord.objects.filter(
                entry_id=OuterRef("pk"), owns_entry=True
            )
            queryset = queryset.filter(
                Q(~Exists(owned_sources))
                | Q(Exists(owned_sources.filter(edition__public=True)))
            )
        if kind or citation:
            evidence = EvidenceRecord.objects.all()
            if kind:
                evidence = evidence.filter(source_type=kind)
            if citation:
                from lexicon.credits import matching_byline

                evidence = matching_byline(evidence, citation)
            first, *others = self.cited_entry_branches(evidence)
            queryset = queryset.filter(pk__in=first.union(*others, all=True))

        if concept := params.get("concept"):
            selector = (
                {"concept_id": concept}
                if concept.isdecimal()
                else {"concept__code__iexact": concept}
            )
            queryset = queryset.filter(
                pk__in=ids(self.concept_links.filter(**selector), "sense__entry_id")
            )

        if self.ipa or self.romanization:
            queryset = queryset.filter(
                pk__in=ids(self.variants(active_conditions=True))
            )
        elif self.station_scope is not None and self.region_ids == set(
            self.station_scope
        ):
            # The station already restricts entries to these usage dialects.
            # The first arm of the regional OR covers every such entry, so no
            # additional reading, clip or attestation can broaden the result.
            queryset = queryset.filter(usage_dialect_id__in=self.region_ids)
        elif self.region_ids is not None and not (
            include_keyword and self.term and self.mode == "sound"
        ):
            regional_variants = self.variants(active_conditions=False)
            region_recordings = self.recording_links.filter(
                recording__usage_dialect_id__in=self.region_ids
            )
            attestations = UsageAttestation.objects.filter(
                active=True, dialect_id__in=self.region_ids
            )
            queryset = queryset.filter(
                Q(usage_dialect_id__in=self.region_ids)
                | Q(pk__in=ids(regional_variants))
                | Q(pk__in=ids(region_recordings))
                | Q(pk__in=ids(attestations))
            )
        if has_recording is not None:
            queryset = queryset.filter(
                Exists(self.recording_links.filter(entry_id=OuterRef("pk")))
                if has_recording
                else ~Exists(self.recording_links.filter(entry_id=OuterRef("pk")))
            )
        if self.only_cross_accent and include_keyword:
            queryset = queryset.filter(self.cross_accent_entries())
        elif self.term and include_keyword:
            queryset = queryset.filter(self.term_entries())
        return queryset

    def ranked_reading(self):
        if self.keyword_reading and (self.mode == "sound" or self.keyword_reading.flat):
            return self.keyword_reading
        return self.romanization_reading or self.explicit_ipa

    def ranked_variants(self, rule):
        variants = self.variants(active_conditions=True)
        if self.only_cross_accent:
            variants = variants.filter(rule.alternate).exclude(
                rule.condition(include_alternates=False)
            )
        else:
            variants = variants.filter(rule.condition())
        return variants.annotate(reading_rank=rule.order())

    def precise_writings(self):
        return self.writings.filter(
            matches(("writing__text", "writing__normalized_text"), self.term, "iexact")
        )

    def ordered_ids(self, queryset):
        q = self.smart.query if self.smart else None
        if (
            not q
            or q.route != "ROUTE_PHONETIC"
            or not self.keyword_reading
            or not self.keyword_reading.flat
            or self.keyword_reading.explicit_buc
            or self.params.get("ordering")
            or any(c.isdigit() for c in self.term)
        ):
            stream = (
                self.ordered(queryset)
                .values_list("pk", flat=True)
                .iterator(chunk_size=512)
            )
            # DRF holds the whole ID sequence through serialization. Pack
            # broad lookups while reading, before a full boxed list exists.
            first = list(islice(stream, 513))
            if len(first) <= 512:
                return first
            packed = array("q", first)
            packed.extend(stream)
            return packed
        ranked = self.ordered(queryset, whole_first=True)
        result = []
        for pk, rank in ranked.values_list("pk", "search_match_rank").iterator():
            if rank == PARTIAL_READING and self.smart.first_partial is None:
                self.smart.first_partial = len(result)
            result.append(pk)
        return result

    def ordered(self, queryset, *, whole_first=False):
        ordering = (self.ordering, "-id")
        if self.params.get("ordering") or self.only_cross_accent:
            return queryset.order_by(*ordering)
        if self.term and self.mode in {"all", "concept"}:
            # A word for the requested concept belongs before examples merely
            # mentioning it. Use the *same scoped public links* as retrieval,
            # before pagination, and retain exact writings and reading ranks.
            direct = (
                Q(pk__in=self.concept_entries(exact=True))
                if self.has_concept_links
                else Q(pk__in=[])
            )
            if self.mode == "all":
                direct |= Q(summary__iexact=self.term) | Q(
                    summary__istartswith=self.term + "。"
                )
            queryset = queryset.alias(
                direct_meaning=Case(When(direct, then=Value(0)), default=Value(1))
            )
            ordering = ("direct_meaning", *ordering)
        rank = Value(PARTIAL_READING + 1 if whole_first else OTHER_KEYWORD)
        rule = self.ranked_reading()
        if rule is not None:
            variants = (
                self.variants(active_conditions=True).annotate(
                    reading_rank=rule.whole_first()
                )
                if whole_first
                else self.ranked_variants(rule)
            )
            best = (
                variants.filter(entry_id=OuterRef("pk"))
                .order_by()
                .values("entry_id")
                .annotate(best_rank=Min("reading_rank"))
            )
            rank = Coalesce(Subquery(best.values("best_rank")), rank)
        if self.term and self.mode in {"all", "literal"}:
            precise_writing = self.precise_writings().filter(entry_id=OuterRef("pk"))
            rank = Case(When(Exists(precise_writing), then=Value(0)), default=rank)
        elif rule is None:
            return queryset.order_by(*ordering)
        if whole_first:
            queryset = queryset.annotate(search_match_rank=rank)
        else:
            queryset = queryset.alias(search_match_rank=rank)
        return queryset.order_by("search_match_rank", *ordering)

    def published_reading_matches(self, results):
        rule = self.ranked_reading()
        if self.smart and rule is self.keyword_reading and rule is not None:
            # term_entries already admitted every visible match for this
            # reading rule. Expanded-only hits have a separate match_info.
            results = [row for row in results if row["id"] not in self.smart.extra_ids]
        if not results or rule is None:
            return {}
        # Project the scoped matches for this page once. Ordering by the
        # annotated rank avoids a second CASE and a correlated best-ID query.
        ranked = (
            self.ranked_variants(rule)
            .filter(entry_id__in=[result["id"] for result in results])
            .order_by("entry_id", "reading_rank", "pk")
            .values(
                "entry_id",
                "pk",
                "reading_rank",
                "ipa",
                "base_romanization",
                "surface_romanization",
                "entry__visibility",
                "status",
                "usage_note",
                "plan_romanization",
                "plan_version",
                "dialect_id",
                "dialect__name",
            )
        )
        kinds = rule.kinds()
        best = {}
        for row in ranked.iterator(chunk_size=128):
            best.setdefault(row["entry_id"], row)
        ranked = best.values()
        cross = [
            row["entry_id"]
            for row in ranked
            if kinds[row["reading_rank"]] == CROSS_ACCENT
        ]
        exact_writing_ids = (
            set(ids(self.precise_writings().filter(entry_id__in=cross)))
            if self.mode == "all" and rule is self.keyword_reading and cross
            else set()
        )
        return {
            row["entry_id"]: visible_reading(row, kinds[row["reading_rank"]])
            for row in ranked
            if row["entry_id"] not in exact_writing_ids
        }
