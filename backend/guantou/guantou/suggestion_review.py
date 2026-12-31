"""Shared, transactional decision trail for private reader suggestions."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import CharField, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from django.utils import timezone
from inbox.models import Notification
from .entry_suggestions import public_value
from .models import (
    CurationAction,
    CuratorGrant,
    Entry,
    EntrySuggestion,
    EntryWriting,
    PronunciationVariant,
)
from .orthography import shared_form
from .v2_permissions import active_curator_grants, is_regional_curator


def matching_register_targets(rows):
    # Compare JSON IDs as text so PostgreSQL never compares JSONB with bigint.
    return rows.alias(
        saved_region=KeyTextTransform("dialect_id", "reading"),
        saved_entry=KeyTextTransform("entry_id", "reading"),
    ).filter(
        saved_region=Cast("variant__dialect_id", CharField()),
        saved_entry=Cast("variant__entry_id", CharField()),
    )


def station_suggestion_history(rows, request):
    """Keep other history unchanged. Check current and historic station bounds,
    including for a reviewer reading their own decisions or a station superuser.
    """
    scope = getattr(request, "station_scope_ids", None)
    if scope is None:
        return rows
    entries = Entry.objects.filter(usage_dialect_id__in=scope)
    variants = PronunciationVariant.objects.filter(
        entry__in=entries, dialect_id__in=scope
    )
    return rows.alias(
        _suggestion_entry=KeyTextTransform("entry_id", "after_snapshot")
    ).filter(
        ~Q(after_snapshot__has_key="suggestion_kind")
        | Q(
            target_type="entry",
            target_id__in=entries.values("pk"),
            before_snapshot__usage_dialect__id__in=scope,
            after_snapshot__usage_dialect__id__in=scope,
        )
        | Q(
            target_type="pronunciation",
            target_id__in=variants.values("pk"),
            before_snapshot__dialect__id__in=scope,
            after_snapshot__dialect__id__in=scope,
            _suggestion_entry__in=entries.annotate(
                text_id=Cast("pk", CharField())
            ).values("text_id"),
        )
    )


def review_authority(actor, dialects, scope):
    if not actor.is_active or any(
        (scope is not None and (not d or d.pk not in scope))
        or not is_regional_curator(actor, d)
        for d in dialects
    ):
        raise PermissionDenied
    if actor.is_superuser:
        return []
    remaining = {d.pk for d in dialects}
    grants = []
    for grant in (
        active_curator_grants(actor, CuratorGrant.Role.REGIONAL)
        .select_for_update(of=("self",))
        .order_by("pk")
    ):
        covered = remaining.intersection(grant.dialect.descendant_ids())
        if covered:
            remaining -= covered
            grants.append(grant)
        if not remaining:
            return grants
    raise PermissionDenied


def record_decision(item, actor, grants, reason, entry_id, dialect_id):
    is_entry = isinstance(item, EntrySuggestion)
    kind = "entry" if is_entry else "register"
    recipient_id = item.contributor_id if is_entry else item.author_id
    label = "词条修订" if is_entry else "文白读建议"
    decision = "已采纳" if item.status == "accepted" else "已退回"
    now = timezone.now()
    if any(not g.valid_from <= now < g.valid_until for g in grants):
        raise PermissionDenied
    grant = grants[0] if grants else None
    authority = {
        "version": 1,
        "status": "captured",
        "captured_at": now.isoformat(),
        "mode": "grant" if grant else "staff",
        "role": grant.role if grant else "staff",
        "dialect": None,
        "grant_ids": [g.pk for g in grants],
    }
    if grant:
        authority.update(
            grant_id=grant.pk,
            dialect={
                "id": grant.dialect_id,
                "name": grant.dialect.name,
                "code": grant.dialect.code,
            },
            valid_from=grant.valid_from.isoformat(),
            valid_until=grant.valid_until.isoformat(),
            revoked_at=None,
        )
    # Review history can be read more widely than the private proposal.
    reference = {"suggestion_kind": kind, "suggestion_id": item.pk}
    # Store the target's actual scope, never the submitter or the free text.
    context = {
        **reference,
        "entry_id": entry_id,
        ("usage_dialect" if is_entry else "dialect"): (
            {"id": dialect_id} if dialect_id else None
        ),
    }
    CurationAction.objects.create(
        actor=actor,
        grant=grant,
        authority_snapshot=authority,
        action_type="review",
        target_type="entry" if is_entry else "pronunciation",
        target_id=entry_id if is_entry else item.variant_id,
        target_label=label,
        before_snapshot={
            **context,
            "status": "pending",
            "suggestion_status": "pending",
        },
        after_snapshot={
            **context,
            "status": item.status,
            "suggestion_status": item.status,
        },
        reason=label + decision,
    )
    if recipient_id:
        Notification.objects.create(
            recipient_id=recipient_id,
            actor=actor,
            verb=Notification.Verb.CURATION_REVIEW,
            public=False,
            description=f"{label}{decision}。{reason}",
            metadata={
                **reference,
                "title": label + decision,
                "target_type": "entry",
                "target_id": entry_id,
                "target_url": f"/pages/entries/details?id={entry_id}",
                "status": item.status,
                "reason": reason,
            },
        )


def replace_primary(entry, text, actor):
    links = list(
        entry.entry_writings.select_for_update(of=("self",))
        .select_related("writing")
        .filter(is_current=True)
        .order_by("pk")
    )
    primary = next(
        (
            row
            for row in links
            if row.relation_type == "primary" and row.status != "rejected"
        ),
        None,
    )
    candidates = [row for row in links if row.writing.text == text]
    if len(candidates) > 1 or any(
        row.relation_type != "alternate" or row.status not in ("draft", "reviewed")
        for row in candidates
    ):
        raise ValidationError("已有争议、不采用或重复的写法关系，请先人工核对")
    if primary:
        if primary.verified_form_type or primary.type_note.strip():
            # Changing the preferred spelling must not erase an independent
            # etymological judgement or overwrite an existing alternate.
            if any(
                row != primary and row.writing.text == primary.writing.text
                for row in links
            ):
                raise ValidationError("原主写法有多条考据关系，请先人工核对")
            primary.relation_type = "alternate"
            primary.save(update_fields=["relation_type"])
        else:
            primary.is_current = False
            primary.save(update_fields=["is_current"])
    if candidates:
        alternate = candidates[0]
        if alternate.status != "reviewed" and (
            alternate.verified_form_type or alternate.type_note.strip()
        ):
            raise ValidationError("候选写法含未经审定的考据，请先人工核对")
        alternate.relation_type = "primary"
        alternate.status = "reviewed"
        alternate.save(update_fields=["relation_type", "status"])
        return
    # Never mutate a shared glyph or transfer an old etymological judgement.
    EntryWriting.objects.create(
        entry=entry,
        writing=shared_form(text),
        relation_type="primary",
        status="reviewed",
        created_by=actor,
    )


@transaction.atomic
def review_entry(pk, reviewer, accept, reason, scope=None):
    from .v2_views import visible_entries_for_user

    item = EntrySuggestion.objects.select_for_update().get(pk=pk)
    entry = Entry.objects.select_for_update().get(pk=item.entry_id)
    grants = review_authority(reviewer, (entry.usage_dialect, item.dialect), scope)
    if item.status != "pending":
        raise ValidationError("该建议已处理")
    if (
        entry.status == Entry.Status.REDIRECTED
        or not visible_entries_for_user(None).filter(pk=entry.pk).exists()
    ):
        raise ValidationError("关联词条已不可见")
    if accept:
        if (
            entry.updated_at != item.entry_version
            or public_value(entry, item.field) != item.original_value
        ):
            raise ValidationError("词条已更新，不能直接采纳旧建议，请核对后退回")
        if item.field == "summary":
            # The public snapshot may omit source credits or editorial marks.
            # Never overwrite text that was absent from the reviewer's diff.
            if entry.summary != item.original_value:
                raise ValidationError("公开大意与存档原文不同，请退回并转人工核对")
            entry.summary = item.proposed_value
            entry.save(update_fields=["summary", "updated_at"])
        else:
            replace_primary(entry, item.proposed_value, reviewer)
            entry.save(update_fields=["updated_at"])
    item.status = "accepted" if accept else "returned"
    item.review_reason = reason
    item.reviewed_at = timezone.now()
    item.reviewer = reviewer
    item.save(update_fields=["status", "review_reason", "reviewed_at", "reviewer"])
    record_decision(item, reviewer, grants, reason, entry.pk, entry.usage_dialect_id)
    return item
