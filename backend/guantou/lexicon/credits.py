"""Request-local public credits. The archive and Django admin retain real names."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import cached_property
import re

from django.db.models import Exists, OuterRef, Q

from .sources import DICTIONARY, JMCH, LEGACY, LITERARY, SOURCES, UNKNOWN

ANONYMOUS = "网友根据资料整理"
_policy = ContextVar("public_book_policy", default=None)
SHORT_NAMES = {DICTIONARY: "大词典", JMCH: "简明词汇", LITERARY: "文读字汇"}
CREDIT_NOTES = {"exact": "旧站转录", "revised": "旧站校订稿", "unpaired": "旧站整理"}
REFERENCE_DETAIL = r"\d{4}(?:-\d{2}-\d{2}|\s*版)|v\d+(?:\.\d+)*|(?:PDF\s*)?第\s*[0-9０-９一二三四五六七八九十百千]+\s*页|(?:双源)?校对版"


class CreditPolicy:
    def __init__(self, scope):
        self.scope = scope

    @cached_property
    def hidden_by_scope(self):
        from .models import BookDisplay

        return frozenset(
            BookDisplay.objects.filter(anonymous=True).values_list("scope_id", "source")
        )

    @cached_property
    def hidden(self):
        return frozenset(source for _, source in self.hidden_by_scope)

    @cached_property
    def references(self):
        return [
            re.compile(
                r"《?(?:莆仙方言)?"
                + re.escape(SHORT_NAMES[source])
                + r"(?:[（(](?:双源)?校对版[）)])?》?"
                + rf"(?:\s*·?\s*(?:(?:{REFERENCE_DETAIL})|[（(]\s*(?:{REFERENCE_DETAIL})\s*[）)]))*",
                re.IGNORECASE,
            )
            for source in self.hidden
            if source in SHORT_NAMES
        ]


@contextmanager
def public_credits(scope):
    token = _policy.set(CreditPolicy(scope))
    try:
        yield
    finally:
        _policy.reset(token)


def hidden_sources():
    policy = _policy.get()
    return policy.hidden if policy else frozenset()


def is_hidden(source, scope_id=None):
    policy = _policy.get()
    if policy is None:
        return False
    if scope_id is not None:
        return (scope_id, source) in policy.hidden_by_scope
    return source in policy.hidden


def public_fields(value):
    """Scrub identifying references inside public structured text fields."""
    if isinstance(value, list):
        return [public_fields(item) for item in value]
    if isinstance(value, dict):
        return {key: public_fields(item) for key, item in value.items()}
    return public_note(value)


def public_note(value):
    """Format editorial mentions without modifying the original quote in storage."""
    policy = _policy.get()
    if not value or not policy or not isinstance(value, str):
        return value
    for reference in policy.references:
        value = reference.sub(ANONYMOUS, value)
    return value


def book_source(record):
    if record.edition.source == LEGACY and book_match(record):
        return JMCH
    return record.edition.source


def book_match(record):
    if hasattr(record, "credit_match"):
        return record.credit_match
    credit = getattr(record, "book_credit", None)
    return credit.match if credit else None


def public_record(record):
    from .sources import public_locator, public_title

    source = book_source(record)
    # The old site's revised text is not a quotation of the original edition.
    legacy = record.edition.source == LEGACY and source == JMCH
    named = SOURCES[source] if legacy else record.edition.title
    title = public_title(source, named, scope_id=record.edition.scope_id)
    hidden = is_hidden(source, record.edition.scope_id)
    locator = "" if legacy or hidden else public_locator(record.locator)
    value = {"title": title, "locator": locator}
    if legacy and not hidden:
        value["credit_note"] = CREDIT_NOTES[book_match(record)]
    return value


def evidence_credits():
    from .models import LegacyBookCredit

    return LegacyBookCredit.objects.all()


def with_evidence_credit(rows):
    credits = evidence_credits()
    return rows.annotate(
        book_attributed=Exists(credits.filter(proof_id=OuterRef("pk")))
        | Exists(credits.filter(record__evidence_id=OuterRef("pk")))
    )


def evidence_source(evidence):
    metadata = evidence.source_metadata or {}
    key = metadata.get("dictionary_source")
    if key == LEGACY or evidence.citation.startswith("hinghwa-dict-backend:word_word:"):
        attributed = getattr(evidence, "book_attributed", None)
        if attributed is None and evidence.pk:
            attributed = (
                evidence_credits()
                .filter(Q(proof_id=evidence.pk) | Q(record__evidence_id=evidence.pk))
                .exists()
            )
        if attributed:
            return JMCH
    if key:
        return key
    return next(
        (
            code
            for code, title in SOURCES.items()
            if code != UNKNOWN and title in evidence.citation
        ),
        None,
    )


def matching_byline(rows, text):
    """Filtering an anonymous citation must not disclose the original work."""
    hidden = hidden_sources()
    credits = evidence_credits()
    attributed = Q(pk__in=credits.values("proof_id")) | Q(
        pk__in=credits.values("record__evidence_id")
    )
    masked = Q(sourcerecord__edition__source__in=hidden)
    for source in hidden:
        if source in SOURCES:
            masked |= Q(citation__icontains=SOURCES[source])
    if JMCH in hidden:
        masked |= attributed
    match = Q(citation__icontains=text) & ~(masked | attributed)
    if text in ANONYMOUS:
        match |= masked
    if JMCH not in hidden and text in SOURCES[JMCH]:
        match |= attributed
    return rows.filter(match)
