"""Verified source senses for the legacy calculator's stable role IDs."""

from collections import Counter, defaultdict

from config.public_materials import read_material

from guantou.models import Concept, EntrySense, EntrySenseConcept
from lexicon.anchors import address
from lexicon.models import ConceptProfile, ExpressionSource, SourceSenseAnchor, Topic
from lexicon.parsing import parse_definition
from lexicon.queries import public_concepts, public_entries, public_expression_links
from lexicon.sources import DICTIONARY, LEGACY

# Each decision names the printed page or immutable legacy word ID, source
# writing, sense number, and exact parsed gloss. Shared forms with a wider or
# differently numbered meaning are kept out of the exact index.
_MATERIAL = read_material("kinship-index.json", {})
ROLES = _MATERIAL.get("ROLES", {})


def source_address(record):
    if record.edition.source == LEGACY:
        return record.source_key
    return str(record.raw.get("PDF页码", "")).strip()


def still_matches(anchor):
    record, sense = anchor.record, anchor.sense
    if (sense.entry_id, sense.sense_number, anchor.code) != (
        record.entry_id,
        anchor.number,
        address(record, anchor.number, anchor.gloss),
    ):
        return False
    if sense.status == EntrySense.Status.REVIEWED:
        return sense.gloss.strip() == anchor.gloss
    # The existing public lexicon supports an unchanged archived word's
    # preserved sense. A raw multi-sense gloss cannot stand in for one sense.
    return (
        sense.status == EntrySense.Status.DRAFT
        and record.edition.source == LEGACY
        and not record.owns_entry
        and anchor.number == 1
        and len(parse_definition(record.evidence.original_gloss).senses) == 1
        and sense.gloss == record.evidence.original_gloss == record.entry.summary
    )


def install_kinship_index(scope, role_ids, edition_label):
    """Associate the fixed editorial decisions without rewriting existing links."""
    region_ids = scope.descendant_ids()
    decisions = {role: spec for role, spec in ROLES.items() if role in role_ids}
    wanted = {key[2] for _, spec in decisions.values() for key in spec}
    anchors = SourceSenseAnchor.objects.filter(
        record__edition__scope=scope,
        record__edition__public=True,
        record__edition__source__in=[DICTIONARY, LEGACY],
        record__entry__in=public_entries(region_ids),
        record__headword__in=wanted,
        sense__isnull=False,
    ).select_related("record__edition", "record__evidence", "record__entry", "sense")
    if edition_label:
        anchors = anchors.filter(record__edition__edition=edition_label)
    by_address = defaultdict(list)
    for anchor in anchors.order_by("pk"):
        record = anchor.record
        key = (
            record.edition.source,
            source_address(record),
            record.headword,
            anchor.number,
            anchor.gloss,
        )
        by_address[key].append(anchor)

    existing = defaultdict(set)
    for sense_id, code in EntrySenseConcept.objects.filter(
        sense_id__in={a.sense_id for rows in by_address.values() for a in rows},
        relation_type=EntrySenseConcept.RelationType.EXACT,
    ).values_list("sense_id", "concept__code"):
        existing[sense_id].add(code)

    stats = Counter()
    links = defaultdict(list)
    for role, (label, specifications) in decisions.items():
        code = f"hinghwa-{role}"
        for source, location, writing, number, gloss in specifications:
            keyed_rows = by_address[(source, str(location), writing, number, gloss)]
            # Index duplicate editions of the same source-native record, while
            # holding addresses with multiple records inside one edition.
            edition_counts = Counter(anchor.record.edition_id for anchor in keyed_rows)
            for anchor in keyed_rows:
                if edition_counts[anchor.record.edition_id] != 1 or not still_matches(
                    anchor
                ):
                    stats["ambiguous_or_changed"] += 1
                    continue
                if existing[anchor.sense_id] - {code}:
                    stats["occupied"] += 1
                    continue
                concept, _ = Concept.objects.get_or_create(
                    code=code, defaults={"label": label}
                )
                profile, _ = ConceptProfile.objects.get_or_create(
                    concept=concept, defaults={"scope": scope, "public": True}
                )
                if not profile.public or profile.scope_id != scope.pk:
                    stats["incompatible_concept"] += 1
                    continue
                link, created = EntrySenseConcept.objects.get_or_create(
                    concept=concept,
                    sense=anchor.sense,
                    relation_type=EntrySenseConcept.RelationType.EXACT,
                    defaults={"note": f"亲属称谓词义核对 · {anchor.code}"},
                )
                ExpressionSource.objects.get_or_create(link=link, record=anchor.record)
                existing[anchor.sense_id].add(code)
                links[role].append(
                    (link.pk, writing, anchor.sense.entry_id, anchor.sense_id)
                )
                stats["new_links"] += int(created)

    concepts = public_concepts(region_ids).filter(
        code__in=[f"hinghwa-{role}" for role in decisions]
    )
    codes = dict(concepts.values_list("code", "id"))
    if codes:
        topic, _ = Topic.objects.get_or_create(
            slug="hinghwa-kinship",
            defaults={
                "title": "亲属称谓",
                "description": "按具体亲属关系区分的称呼。",
                "public": True,
            },
        )
        topic.concepts.add(*codes.values())
    allowed_ids = set(
        public_expression_links(region_ids)
        .filter(
            pk__in={pk for linked in links.values() for pk, *_ in linked},
            concept_id__in=codes.values(),
        )
        .values_list("pk", flat=True)
    )
    result = {}
    for role in decisions:
        code = f"hinghwa-{role}"
        if code in codes:
            terms = {}
            for link_id, writing, entry_id, sense_id in links[role]:
                if link_id in allowed_ids:
                    terms.setdefault(
                        writing, {"sense_id": sense_id, "sense_entry_id": entry_id}
                    )
            result[role] = (code, terms)
    return result, stats
