"""Find inspectable orthography candidates in attested, sense-scoped observations."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from itertools import combinations
import re
import unicodedata as ud

REPORT_SCHEMA = "orthography-candidates/v1"
CONTEXTS = {"original", "citation", "connected"}
READING_TYPES = {"general", "literary", "colloquial", "other"}
MAX_WEAK_PAIRS = 1000
MAX_HOMOPHONE_GROUPS = 50
MAX_HOMOPHONE_MEMBERS = 32
MAX_CLUSTER_STEPS = 2048

_TONES = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹˩˨˧˦˥", "012345678912345")
_IPA_SYLLABLE = re.compile(r"([^0-9\s.]+)([0-9]+)")
_QUOTED_WRITING = r"(?:“[^”]+”|【[^】]+】|「[^」]+」)"
_EXPLICIT_WRITING = re.compile(
    rf"(?:又作|亦作|也作|俗作|或作|又写作|亦写作)\s*{_QUOTED_WRITING}(?:\s*[、，,]\s*{_QUOTED_WRITING})*"
)


def ipa_units(value):
    body = ud.normalize("NFC", value.strip()).translate(_TONES)
    if (body.startswith("/") and body.endswith("/")) or (
        body.startswith("[") and body.endswith("]")
    ):
        body = body[1:-1]
    parts = _IPA_SYLLABLE.findall(body)
    if "".join(s + tone for s, tone in parts) != re.sub(r"[\s.]", "", body):
        return ()
    if any(not all(ud.category(ch)[0] in "LM" for ch in s) for s, _ in parts):
        return ()
    return tuple(s + tone for s, tone in parts)


def han_units(text):
    """Preserve literals and selectors, including compatibility ideographs and 〇."""
    units = []
    for char in text:
        code = ord(char)
        if char in "□〇" or ud.name(char, "").startswith(
            ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")
        ):
            units.append(char)
        elif (
            (0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF)
            and units
            and len(units[-1]) == 1
            and units[-1] != "□"
        ):
            units[-1] += char
        else:
            return ()
    return tuple(units)


def quoted_alternates(quote):
    if not _EXPLICIT_WRITING.fullmatch(quote):
        return ()
    targets = tuple(raw[1:-1] for raw in re.findall(_QUOTED_WRITING, quote))
    return targets if all(han_units(text) for text in targets) else ()


def gloss_key(text):
    return " ".join(ud.normalize("NFC", text).strip().rstrip("。.!！").split())


@dataclass(frozen=True, slots=True)
class Observation:
    entry_id: int | str
    dialect_id: int | str
    writing: str
    ipa: str
    ipa_context: str
    gloss: str
    source_work: str
    citation: str
    original_writing: str
    original_gloss: str = ""
    source_key: str = ""
    evidence_id: int | str | None = None
    sense_id: int | str | None = None
    reading_id: int | str | None = None
    reading_type: str = "general"
    concept_ids: tuple = ()
    explicit_alternates: tuple[str, ...] = ()
    quote: str = ""
    reviewed_primary: bool = False

    def phonology(self):
        return (
            self.dialect_id,
            self.ipa_context,
            self.reading_type,
            ipa_units(self.ipa),
        )

    def meanings(self):
        if key := gloss_key(self.gloss):
            yield ("exact_gloss", key)
        for concept in self.concept_ids:
            yield ("exact_concept", concept)


def _id(value):
    return (type(value) is int and value > 0) or (
        isinstance(value, str) and bool(value.strip()) and value == value.strip()
    )


def parse_observation(data):
    if not isinstance(data, dict):
        raise ValueError("一行须是 JSON 对象")
    try:
        row = Observation(**data)
    except TypeError as exc:
        raise ValueError(str(exc)) from exc
    for field in ("entry_id", "dialect_id", "sense_id", "reading_id", "evidence_id"):
        value = getattr(row, field)
        if (value is not None or field in {"entry_id", "dialect_id"}) and not _id(
            value
        ):
            raise ValueError(f"{field} 须为正整数或非空标识")
    for field in (
        "writing",
        "ipa",
        "ipa_context",
        "gloss",
        "source_work",
        "citation",
        "original_writing",
        "original_gloss",
        "source_key",
        "reading_type",
        "quote",
    ):
        if not isinstance(getattr(row, field), str):
            raise ValueError(f"{field} 须为字符串")
    if (
        not row.source_work.strip()
        or not row.citation.strip()
        or not row.original_writing.strip()
    ):
        raise ValueError("须有来源书目、出处和原写法")
    if row.writing != row.original_writing:
        raise ValueError("writing 须与出处记录的 original_writing 原样一致")
    if row.ipa_context not in CONTEXTS or row.reading_type not in READING_TYPES:
        raise ValueError("IPA 语境或读音类型无效")
    if not isinstance(row.reviewed_primary, bool):
        raise ValueError("reviewed_primary 须为布尔值")
    if not isinstance(row.concept_ids, (tuple, list)) or not all(
        map(_id, row.concept_ids)
    ):
        raise ValueError("concept_ids 须为精确概念标识数组")
    if not isinstance(row.explicit_alternates, (tuple, list)) or any(
        text not in quoted_alternates(row.quote) for text in row.explicit_alternates
    ):
        raise ValueError("explicit_alternates 须为引文实际载明的完整写法数组")
    return Observation(
        **(
            data
            | {
                "concept_ids": tuple(row.concept_ids),
                "explicit_alternates": tuple(row.explicit_alternates),
            }
        )
    )


def _pair(a, b):
    return tuple(sorted((a, b)))


def _slot_key(phonology, index, a, b):
    return (*phonology[:3], phonology[3][index], _pair(a, b))


def _member_order(row):
    return (
        row.source_work,
        row.citation,
        row.source_key,
        str(row.evidence_id),
        str(row.sense_id),
        str(row.reading_id),
        row.original_writing,
        row.original_gloss,
        row.ipa,
        row.gloss,
        tuple(sorted(map(str, row.concept_ids))),
        row.quote,
        row.explicit_alternates,
        row.reviewed_primary,
    )


def _source_trace(row):
    return {
        "source_work": row.source_work,
        "citation": row.citation,
        "source_key": row.source_key,
        "evidence_id": row.evidence_id,
        "sense_id": row.sense_id,
        "reading_id": row.reading_id,
        "dialect_id": row.dialect_id,
        "ipa": row.ipa,
        "ipa_context": row.ipa_context,
        "original_writing": row.original_writing,
        "original_gloss": row.original_gloss,
    }


def _slot_proofs(buckets):
    slots = defaultdict(dict)
    for (phonology, meaning), members in buckets:
        # Slot witnesses must agree on an exact whole-word gloss. A shared
        # concept alone can pool distinct synonyms into the same frame.
        if meaning[0] != "exact_gloss" or len(phonology[3]) < 2:
            continue
        for (left, left_rows), (right, right_rows) in combinations(members.items(), 2):
            if left[0] == right[0]:
                continue
            a, b = han_units(left[1]), han_units(right[1])
            differences = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
            if len(differences) != 1:
                continue
            (i,) = differences
            witness = (a[:i], a[i + 1 :])
            key = _slot_key(phonology, i, a[i], b[i])
            # Different glosses, syllable tones, duplicate rows and editions
            # of the same frame do not count as additional contexts.
            proof = {
                "slot": i + 1,
                "ipa_units": phonology[3],
                "gloss": meaning[1],
                "observations": [
                    {"entry_id": entry_id, "writing": writing, **_source_trace(row)}
                    for (entry_id, writing, _), row in (
                        (left, left_rows[0]),
                        (right, right_rows[0]),
                    )
                ],
            }
            slots[key].setdefault(witness, proof)
    return slots


def _quote_proofs(members):
    by_writing = defaultdict(list)
    for key in members:
        by_writing[key[1]].append(key)
    edges = defaultdict(list)
    for owner, rows in members.items():
        for row in rows:
            if not row.explicit_alternates:
                continue
            cited = {owner}
            for writing in row.explicit_alternates:
                # A bare citation cannot distinguish multiple matching entries
                # with the same writing, reading and meaning in this bucket.
                matches = by_writing[writing]
                if len(matches) == 1:
                    cited.add(matches[0])
            for a, b in combinations(sorted(cited, key=str), 2):
                if a[0] != b[0] and a[1] != b[1]:
                    edges[frozenset((a, b))].append(
                        {
                            "kind": "explicit_orthography_quote",
                            "entry_id": owner[0],
                            **_source_trace(row),
                            "quote": row.quote,
                            "explicit_alternates": row.explicit_alternates,
                        }
                    )
    return edges


def _supported_slots(phonology, meaning, left, right, slots):
    support = []
    a, b = han_units(left), han_units(right)
    for i, (x, y) in enumerate(zip(a, b)):
        if x == y:
            continue
        witnesses = slots.get(_slot_key(phonology, i, x, y), {})
        own_contexts = {(a[:i], a[i + 1 :]), (b[:i], b[i + 1 :])}
        own_frame = (phonology[3][:i] + phonology[3][i + 1 :], meaning[1])
        independent = {}
        for context, proof in witnesses.items():
            slot = proof["slot"] - 1
            surrounding = proof["ipa_units"][:slot] + proof["ipa_units"][slot + 1 :]
            frame = (surrounding, proof["gloss"])
            if context not in own_contexts and frame != own_frame:
                independent.setdefault(frame, proof)
        external = list(independent.values())
        if len(external) < 2:
            return []
        support.append(
            {
                "kind": "attested_slot_pairs",
                "slot": i + 1,
                "glyphs": [x, y],
                "independent_frames": len(external),
                "sample_frames": external[:3],
            }
        )
    return support


def _cliques(graph):
    """Maximal complete subgraphs, with a budget for ambiguous buckets."""
    results = []
    steps = 0

    def visit(found, remaining, excluded):
        nonlocal steps
        steps += 1
        if steps > MAX_CLUSTER_STEPS:
            return False
        if not remaining and not excluded and len(found) >= 2:
            results.append(sorted(found, key=str))
        if remaining:
            pivot = max(
                remaining | excluded,
                key=lambda key: (len(graph[key] & remaining), str(key)),
            )
            for vertex in sorted(remaining - graph[pivot], key=str):
                if not visit(
                    found | {vertex},
                    remaining & graph[vertex],
                    excluded & graph[vertex],
                ):
                    return False
                remaining.remove(vertex)
                excluded.add(vertex)
        return True

    if visit(set(), set(graph), set()):
        return results
    return None


_SOURCE_NOTE = re.compile(
    r"(?:【(?:本字|训读(?:字)?|假借(?:字)?|借用字)】.*"
    r"|(?:本字|训读(?:字)?|假借(?:字)?|借用字|俗作)(?:(?:作|为|是).+|[：:“【「].*|))"
)


def _cited_notes(row):
    return [
        note
        for clause in re.split(r"[。；;‖\n]", row.original_gloss)
        if _SOURCE_NOTE.fullmatch(note := clause.strip().lstrip("”」】"))
    ]


def _member(rows):
    first = rows[0]
    sources = sorted({row.source_work for row in rows})
    return {
        "entry_id": first.entry_id,
        "writing": first.writing,
        "contains_square_placeholder": "□" in first.writing,
        "source_count": len(sources),
        "reviewed_primary": any(row.reviewed_primary for row in rows),
        "observations": [
            asdict(row)
            | {
                "source_annotation_excerpts": _cited_notes(row),
                "gloss_contains_writing": row.writing in row.gloss,
            }
            for row in rows
        ],
    }


def _collect_source_quote(groups, row):
    """Keep a book's list separate from matches between independent entries."""
    if not row.explicit_alternates:
        return
    targets = quoted_alternates(row.quote)
    if targets != row.explicit_alternates:
        return
    writings = tuple(dict.fromkeys((row.writing, *targets)))
    if len(writings) < 2 or any(
        len(han_units(text)) != len(han_units(row.writing)) for text in targets
    ):
        return
    key = (
        row.entry_id,
        row.source_work,
        row.source_key,
        row.citation,
        row.evidence_id,
        row.writing,
        row.quote,
    )
    groups[key].add(row)


def _source_quote(rows):
    # Several readings of the cited headword do not create independent sources.
    first = rows[0]
    writings = tuple(dict.fromkeys((first.writing, *first.explicit_alternates)))
    return {
        "headword_entry_id": first.entry_id,
        "headword": first.writing,
        "quote": first.quote,
        "writings": writings,
        "writing_count": len(writings),
        "headword_observations": [_source_trace(row) for row in rows],
    }


def mine_candidates(rows, max_bucket_size=64):
    buckets = defaultdict(lambda: defaultdict(set))
    counts = Counter()
    homophones = defaultdict(dict)
    source_quotes = defaultdict(set)
    for row in rows:
        counts["observations"] += 1
        phonology = row.phonology()
        if not phonology[3] or len(han_units(row.writing)) != len(phonology[3]):
            counts["skipped_unaligned_or_toneless"] += 1
            continue
        _collect_source_quote(source_quotes, row)
        form = (row.entry_id, row.writing)
        first = homophones[phonology].get(form)
        if first is None or _member_order(row) < _member_order(first):
            homophones[phonology][form] = row
        meanings = tuple(row.meanings())
        if not meanings:
            counts["skipped_without_sense"] += 1
        sense = row.sense_id if row.sense_id is not None else gloss_key(row.gloss)
        for meaning in meanings:
            buckets[(phonology, meaning)][(row.entry_id, row.writing, sense)].add(row)

    comparable = []
    limits = []
    for key, members in sorted(buckets.items(), key=lambda item: str(item[0])):
        if len(members) > max_bucket_size:
            limits.append(
                {"bucket": key, "members": len(members), "reason": "bucket_size"}
            )
        elif len(members) > 1:
            comparable.append(
                (
                    key,
                    {
                        member: sorted(items, key=_member_order)
                        for member, items in sorted(
                            members.items(), key=lambda item: str(item[0])
                        )
                    },
                )
            )
    slots = _slot_proofs(comparable)
    clusters, weak_pairs = {}, {}
    strong_pairs = set()
    for (phonology, meaning), members in comparable:
        quotes = _quote_proofs(members)
        graph = defaultdict(set)
        edge_evidence = {}
        for left, right in combinations(members, 2):
            if left[0] == right[0] or left[1] == right[1]:
                continue
            edge = frozenset((left, right))
            signals = quotes.get(edge, []) + _supported_slots(
                phonology, meaning, left[1], right[1], slots
            )
            if signals and meaning[0] == "exact_gloss":
                graph[left].add(right)
                graph[right].add(left)
                edge_evidence[edge] = signals
            else:
                key = (phonology, edge)
                if key not in strong_pairs:
                    if key in weak_pairs or len(weak_pairs) < MAX_WEAK_PAIRS:
                        weak_pairs[key] = {
                            "phonology": phonology,
                            "meaning": meaning,
                            "supplementary_signals": signals,
                            "members": [
                                _member(members[left]),
                                _member(members[right]),
                            ],
                        }
                    else:
                        counts["weak_pair_limit_hits"] += 1
        for edge in edge_evidence:
            key = (phonology, edge)
            strong_pairs.add(key)
            weak_pairs.pop(key, None)
        graph_cliques = _cliques(graph)
        if graph_cliques is None:
            limits.append(
                {
                    "bucket": (phonology, meaning),
                    "members": len(members),
                    "reason": "clique_budget",
                }
            )
            continue
        for clique in graph_cliques:
            entry_ids = [key[0] for key in clique]
            reports = [_member(members[key]) for key in clique]
            suggested = min(
                reports,
                key=lambda row: (
                    not row["reviewed_primary"],
                    row["contains_square_placeholder"],
                    -row["source_count"],
                    any(
                        ud.category(ch) == "Co" or ord(ch) > 0xFFFF
                        for ch in row["writing"]
                    ),
                    row["writing"],
                    str(row["entry_id"]),
                ),
            )
            key = (phonology, tuple((entry, writing) for entry, writing, _ in clique))
            evidence = []
            for a, b in combinations(clique, 2):
                evidence.append(
                    {
                        "entry_ids": [a[0], b[0]],
                        "signals": edge_evidence[frozenset((a, b))],
                    }
                )
            if key in clusters:
                # Retain each sense-scoped case; merging evidence from several
                # semantic buckets could conflate matching senses.
                clusters[key]["cases"].append(
                    {"meaning": meaning, "members": reports, "pair_evidence": evidence}
                )
            else:
                clusters[key] = {
                    "entry_ids": entry_ids,
                    "writing_count": len(clique),
                    "phonology": phonology,
                    "suggested_primary_id": suggested["entry_id"],
                    "cases": [
                        {
                            "meaning": meaning,
                            "members": reports,
                            "pair_evidence": evidence,
                        }
                    ],
                }

    exploration = []
    for phonology, members in homophones.items():
        by_writing = {}
        for _, row in sorted(members.items(), key=lambda item: str(item[0])):
            by_writing.setdefault(row.writing, row)
        if len(by_writing) >= 3:
            exploration.append((phonology, len(members), by_writing))
    exploration.sort(key=lambda group: (-len(group[2]), str(group[0])))
    counts["exploratory_homophone_groups"] = len(exploration)
    sizes = Counter(cluster["writing_count"] for cluster in clusters.values())
    counts["candidate_clusters"] = len(clusters)
    counts["weak_pairs_exported"] = len(weak_pairs)
    counts["source_quoted_groups"] = len(source_quotes)
    return {
        "schema": REPORT_SCHEMA,
        "statistics": counts,
        "source_quoted_groups": sorted(
            (
                _source_quote(
                    sorted(
                        source_quotes[key],
                        key=lambda row: (str(row.phonology()), _member_order(row)),
                    )
                )
                for key in sorted(source_quotes, key=str)
            ),
            key=lambda group: -group["writing_count"],
        ),
        "cluster_sizes": dict(sorted(sizes.items())),
        "skipped_buckets": limits,
        "clusters": sorted(
            clusters.values(), key=lambda c: (-c["writing_count"], str(c["entry_ids"]))
        ),
        "weak_pairs": list(weak_pairs.values()),
        "exploratory_homophones": [
            {
                "phonology": phonology,
                "writing_count": len(by_writing),
                "member_count": member_count,
                "sample_observations": [
                    asdict(row)
                    for row in list(by_writing.values())[:MAX_HOMOPHONE_MEMBERS]
                ],
            }
            for phonology, member_count, by_writing in exploration[
                :MAX_HOMOPHONE_GROUPS
            ]
        ],
    }
