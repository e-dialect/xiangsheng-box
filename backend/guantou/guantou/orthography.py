"""Public written forms of one entry. Never infer a relationship between entries."""

from collections import defaultdict
import unicodedata

from django.conf import settings
from django.db.models import Count, Exists, F, Min, OuterRef, Prefetch, Q, Subquery

from lexicon.credits import book_source, public_note, public_record
from siteconfig.stations import scoped

from .models import (
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    Recording,
    RecordingEntryLink,
    WritingForm,
)


def neutral_type(text):
    # U+3007 is also an ordinary numeral. Only an editor can disambiguate it.
    return (
        WritingForm.FormType.MISSING_GLYPH
        if "□" in text
        else WritingForm.FormType.UNCLASSIFIED
    )


def shared_form(text, *, language_tag=""):
    # Provenance-bearing historical forms remain addressable by their own PK.
    return WritingForm.objects.get_or_create(
        text=text,
        form_type=neutral_type(text),
        language_tag=language_tag,
        shared=True,
        defaults={"normalized_text": text},
    )[0]


def recording_votes():
    """Only count an explicit spelling on an eligible, linked public word clip."""
    from lexicon.atlas import available_public_audio

    proofs = (
        EvidenceLink.objects.filter(
            recording_entry_link_id=OuterRef("pk"),
            relation_type=EvidenceLink.RelationType.SUBMITTED,
            evidence__source_type=EvidenceRecord.SourceType.USER_STATEMENT,
        )
        .exclude(evidence__original_writing="")
        .order_by("-evidence_id")
    )
    links = scoped(RecordingEntryLink.objects.all(), "recording__usage_dialect_id")
    return (
        links.filter(
            Exists(
                available_public_audio(None).filter(
                    pk=OuterRef("recording_id"),
                    recording_type=Recording.RecordingType.WORD,
                )
            ),
            Q(sense__isnull=True)
            | Q(
                sense__entry_id=F("entry_id"), sense__status=EntrySense.Status.REVIEWED
            ),
            role=RecordingEntryLink.Role.PRIMARY,
            is_current=True,
            status=RecordingEntryLink.Status.ACCEPTED,
        )
        .annotate(
            original_form=Subquery(proofs.values("evidence__original_writing")[:1])
        )
        .only("recording_id", "entry_id")
        .order_by()
    )


def recording_prefetch(prefix=""):
    return Prefetch(
        prefix + "recording_links", queryset=recording_votes(), to_attr="writing_votes"
    )


def public_books():
    from lexicon.queries import public_records

    return (
        scoped(public_records(None, with_credit=True), "edition__scope_id")
        .select_related(None)
        .select_related("edition", "evidence")
        .only(
            "entry_id",
            "locator",
            "headword",
            "edition__title",
            "edition__source",
            "edition__scope",
            "evidence__original_writing",
            "evidence__original_gloss",
            "evidence__original_text",
        )
    )


_REVIEWED_TYPES = EntryWriting.VerifiedType.values


def _type(links, text):
    decisions = {
        (link.verified_form_type, link.type_note.strip())
        for link in links
        if link.verified_form_type in _REVIEWED_TYPES
        and link.type_note.strip()
        and link.status == EntryWriting.Status.REVIEWED
    }
    # Never choose between conflicting decisions on duplicate historical links.
    if len({value for value, _ in decisions}) == 1 and "□" not in text:
        kind = next(iter(decisions))[0]
        note = "；".join(sorted({public_note(note) for _, note in decisions}))
        return kind, True, note
    return neutral_type(text), False, ""


def filter_writing_type(links, kind):
    """Resolve _type per literal spelling in SQL, before search pagination."""
    reviewed = Q(
        status=EntryWriting.Status.REVIEWED,
        verified_form_type__in=_REVIEWED_TYPES,
        type_note__regex=r"\S",
    )
    groups = (
        links.exclude(writing__text="")
        .order_by()
        .values("entry_id", "writing__text")
        .alias(
            decisions=Count("verified_form_type", distinct=True, filter=reviewed),
            decision=Min("verified_form_type", filter=reviewed),
        )
    )
    missing = Q(writing__text__contains="□")
    consensus = Q(decisions=1, decision=kind)
    if kind == "missing_glyph":
        return groups.filter(missing | consensus)
    groups = groups.exclude(missing)
    if kind in ("unclassified", "uncertain"):
        return groups.exclude(decisions=1)
    if kind in ("phonetic", "romanization"):
        # Legacy notation filters only apply when there is no reviewed decision.
        groups = groups.alias(legacy=Count("pk", filter=Q(writing__form_type=kind)))
        return groups.filter(consensus | Q(decisions=0, legacy__gt=0))
    return groups.filter(consensus)


def _font_risk(text):
    # A tie-break only. Do not normalize compatibility ideographs or erase IVS.
    if any(unicodedata.category(c) == "Co" for c in text):
        return 2
    return int(any(ord(c) > 0xFFFF for c in text))


def ranked_writings(links, books=(), votes=()):
    forms = defaultdict(list)
    for link in links:
        if (
            link.is_current
            and link.status != EntryWriting.Status.REJECTED
            and link.writing.text
        ):
            forms[link.writing.text].append(link)
    works = defaultdict(dict)
    for record in books:
        text = (record.evidence.original_writing or record.headword).strip()
        if text in forms:
            works[text][book_source(record)] = public_record(record)["title"]
    clips = defaultdict(set)
    for link in votes:
        if link.original_form:
            clips[link.original_form.strip()].add(link.recording_id)
    priority = {
        source: rank
        for rank, source in enumerate(
            getattr(settings, "ORTHOGRAPHY_SOURCE_PRIORITY", ())
        )
    }

    def rank(text):
        group = forms[text]
        pinned = any(
            link.relation_type == EntryWriting.RelationType.PRIMARY
            and link.status == EntryWriting.Status.REVIEWED
            for link in group
        )
        missing = _type(group, text)[0] == WritingForm.FormType.MISSING_GLYPH
        return (
            not pinned,
            missing,
            -(len(works[text]) + len(clips[text])),
            min(
                (priority.get(key, len(priority)) for key in works[text]),
                default=len(priority),
            ),
            _font_risk(text),
            not any(
                link.relation_type == EntryWriting.RelationType.PRIMARY
                for link in group
            ),
            min(link.pk for link in group),
        )

    rows = []
    for text in sorted(forms, key=rank):
        kind, verified, note = _type(forms[text], text)
        rows.append(
            {
                "text": text,
                "form_type": kind,
                "is_verified_type": verified,
                "type_note": note,
                "source_count": len(works[text]) + len(clips[text]),
                "recording_count": len(clips[text]),
                "sample_sources": sorted(set(works[text].values()))[:2],
            }
        )
    return rows


def _writing_links(entry):
    return (
        entry.card_writings
        if hasattr(entry, "card_writings")
        else entry.entry_writings.all()
    )


def display_writings(entry):
    return ranked_writings(
        _writing_links(entry),
        getattr(entry, "public_book_sources", ()),
        getattr(entry, "writing_votes", ()),
    )


def matching_writing(entry, rows, params):
    """Return one attested alternate, never a search-normalized reconstruction."""
    exact = params.get("writing", "").strip()
    query = exact or (params.get("q") or params.get("search") or "").strip()
    if (
        not query
        or len(rows) < 2
        or (not exact and params.get("mode", "all") not in ("all", "literal"))
    ):
        return None
    needle = query.casefold()
    by_text = defaultdict(set)
    for link in _writing_links(entry):
        if link.is_current and link.status != EntryWriting.Status.REJECTED:
            by_text[link.writing.text].add(link.writing.normalized_text.casefold())
    for match in (
        lambda text: text.casefold() == needle,
        lambda text: not exact and needle in by_text[text],
        lambda text: not exact and needle in text.casefold(),
        lambda text: not exact and any(needle in value for value in by_text[text]),
    ):
        for index, row in enumerate(rows):
            if match(row["text"]):
                if index == 0:
                    return None
                return {k: row[k] for k in ("text", "form_type", "is_verified_type")}
    return None
