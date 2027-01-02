"""Public, sense-specific excerpts for entry detail, never an evidence export."""

from collections import defaultdict

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import Exists, F, OuterRef, Q

from lexicon.credits import public_note, public_record, with_evidence_credit
from lexicon.parsing import parse_definition, reviewed_sections
from lexicon.sources import LEGACY, public_evidence_citation

from .models import (
    Entry,
    EntrySense,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)


def _claims(entry, sense_ids, reading_ids, books):
    from lexicon.queries import public_entries

    # Don't borrow the current viewer's access to other entries, recordings
    # or review-only material. Audio-backed claims need their own consent path.
    other_targets = EvidenceLink.objects.filter(evidence_id=OuterRef("pk")).exclude(
        Q(entry=entry)
        | Q(sense_id__in=sense_ids)
        | Q(pronunciation_variant_id__in=reading_ids)
    )
    rows = (
        EvidenceRecord.objects.filter(
            Exists(public_entries(None).filter(pk=entry.pk)),
            ~Exists(other_targets),
            Q(sourcerecord__isnull=True) | Q(pk__in=books),
            claim_links__sense_id__in=sense_ids,
            claim_links__relation_type__in=EvidenceLink.RelationType.values,
        )
        .annotate(
            target_id=F("claim_links__sense_id"),
            relation=F("claim_links__relation_type"),
        )
        .order_by("pk", "claim_links__id")
    )
    return with_evidence_credit(rows)


def _excerpt(proof, sense, book, numbered):
    metadata = proof.source_metadata or {}
    if not isinstance(metadata, dict) or metadata.get("table") == "word_pronunciation":
        return None
    text = proof.original_gloss or proof.original_text
    if (
        proof.source_type == EvidenceRecord.SourceType.LEGACY
        and len(numbered) > 1
        and "②" in text
        and len(parse_definition(text, source=LEGACY).senses) == 1
    ):
        text = reviewed_sections(text, numbered).get(sense.sense_number, "")
        if not text:
            return None
    elif book or text.lstrip().startswith("①"):
        # Imported dictionaries can link one complete, numbered definition to
        # every sense. Never attach another sense's wording to this one.
        parsed = parse_definition(text)
        if any(issue[0] == "irregular-sense-number" for issue in parsed.issues):
            return None
        if len(parsed.senses) > 1:
            text = next(
                (
                    part.gloss
                    for part in parsed.senses
                    if part.number == sense.sense_number
                    and part.gloss.strip() == sense.gloss.strip()
                ),
                "",
            )
            if not text:
                return None
    if book:
        credit = public_record(book)
        citation = " · ".join(filter(None, (credit["title"], credit["locator"])))
    else:
        # Field notes may identify a speaker in a free-form byline. The text
        # of the claim is public, not the contributor's profile or metadata.
        citation = (
            ""
            if proof.source_type
            in (
                EvidenceRecord.SourceType.USER_STATEMENT,
                EvidenceRecord.SourceType.ORAL,
                EvidenceRecord.SourceType.FIELDWORK,
            )
            else public_evidence_citation(proof)
        )
    original = (
        proof.original_writing
        if book
        or proof.source_type
        in (
            EvidenceRecord.SourceType.BOOK,
            EvidenceRecord.SourceType.ARTICLE,
            EvidenceRecord.SourceType.ARCHIVE,
        )
        else ""
    )
    if not text.strip() and not citation.strip() and not original.strip():
        return None
    return {
        "id": proof.pk,
        "source_type": proof.source_type,
        "citation": public_note(citation),
        "original_text": public_note(text),
        "original_writing": public_note(original),
        "contributor_label": None,
    }


def _public_examples(entry):
    from lexicon.atlas import available_public_audio
    from lexicon.queries import public_entries

    # Reuse the station-scoped links, but only publish the identifier after
    # rechecking anonymous eligibility and managed media availability in bulk.
    candidates = {
        link.recording_id: link.sense_id
        for link in getattr(entry, "available_recording_links", ())
        if link.public_clip
        and link.is_current
        and link.role == RecordingEntryLink.Role.PRIMARY
        and link.status == RecordingEntryLink.Status.ACCEPTED
        and link.recording.recording_type == Recording.RecordingType.EXAMPLE
        and link.sense_id
        and link.sense.entry_id == entry.pk
        and link.sense.status == EntrySense.Status.REVIEWED
    }
    examples = defaultdict(list)
    if candidates:
        playable = available_public_audio(None).filter(
            Exists(
                public_entries(None).filter(pk=entry.pk, status=Entry.Status.REVIEWED)
            ),
            pk__in=candidates,
        )
        validate = URLValidator(schemes=["http", "https"])
        for pk, media_id, url in playable.order_by("pk").values_list(
            "pk", "media_id", "audio_url"
        ):
            # Match /recordings/playable/ for clips without managed media.
            if not media_id:
                try:
                    validate(url.strip())
                except ValidationError:
                    continue
            examples[candidates[pk]].append(pk)
    return examples


def add_sense_details(entry, data):
    senses = {sense.pk: sense for sense in entry.senses.all()}
    numbered = {s.sense_number: s for s in senses.values()}
    eligible = {
        pk
        for pk, sense in senses.items()
        if sense.status in (EntrySense.Status.REVIEWED, EntrySense.Status.DISPUTED)
    }
    readings = {
        row["id"]
        for row in data["pronunciation_variants"]
        if row["status"] == PronunciationVariant.Status.REVIEWED
    }
    books = {
        book.evidence_id: book for book in getattr(entry, "public_book_sources", ())
    }
    groups = defaultdict(dict)
    if eligible:
        for proof in _claims(entry, eligible, readings, books):
            rows = groups[proof.target_id]
            # A repeated link is one source. A conflicting claim should
            # remain visible as a dispute rather than inflate both counts.
            if (
                proof.pk in rows
                and proof.relation != EvidenceLink.RelationType.DISPUTES
            ):
                continue
            excerpt = _excerpt(
                proof, senses[proof.target_id], books.get(proof.pk), numbered
            )
            if excerpt:
                rows[proof.pk] = (proof.relation, excerpt)

    examples = _public_examples(entry)
    for row in data["senses"]:
        row["public_example_recording_ids"] = examples[row["id"]]
        binding = senses[row["id"]].bound_pronunciation_id
        row["bound_pronunciation_id"] = binding if binding in readings else None
        supports, disputes = [], []
        for relation, excerpt in groups[row["id"]].values():
            group = (
                disputes if relation == EvidenceLink.RelationType.DISPUTES else supports
            )
            group.append(excerpt)
        row["evidence_summary"] = {
            "support_count": len(supports),
            "dispute_count": len(disputes),
            "supports": supports,
            "disputes": disputes,
        }
