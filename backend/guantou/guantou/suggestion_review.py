"""Shared, transactional decision trail for private reader suggestions."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from inbox.models import Notification
from .entry_suggestions import public_value
from .models import CurationAction, CuratorGrant, Entry, EntrySuggestion, EntryWriting
from .orthography import shared_form
from .v2_permissions import active_curator_grants, is_regional_curator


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


def record_decision(item, actor, grants, reason, entry_id):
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
    CurationAction.objects.create(
        actor=actor,
        grant=grant,
        authority_snapshot=authority,
        action_type="review",
        target_type="entry" if is_entry else "pronunciation",
        target_id=entry_id if is_entry else item.variant_id,
        target_label=label,
        before_snapshot={**reference, "suggestion_status": "pending"},
        after_snapshot={**reference, "suggestion_status": item.status},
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
    links = entry.entry_writings.select_for_update().filter(is_current=True)
    primary = links.filter(relation_type="primary").exclude(status="rejected").first()
    if primary:
        primary.is_current = False
        primary.save(update_fields=["is_current"])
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
    record_decision(item, reviewer, grants, reason, entry.pk)
    return item
