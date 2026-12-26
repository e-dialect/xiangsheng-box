from .models import Notification

from user.dto.user_simple import user_simple


def _clean_text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _extract_review(metadata: dict):
    raw_review = (
        metadata.get("review") if isinstance(metadata.get("review"), dict) else {}
    )
    status = _clean_text(metadata.get("status")) or _clean_text(
        raw_review.get("status")
    )
    reason = (
        _clean_text(metadata.get("reason"))
        or _clean_text(metadata.get("review_reason"))
        or _clean_text(raw_review.get("reason"))
    )
    action_type = _clean_text(metadata.get("action_type")) or _clean_text(
        raw_review.get("action_type")
    )
    if not (status or reason or action_type):
        return None
    review = {
        "status": status,
        "reason": reason,
    }
    if action_type:
        review["action_type"] = action_type
    return review


def notification_normal(notification: Notification) -> dict:
    metadata = notification.metadata if isinstance(notification.metadata, dict) else {}
    target = {
        "type": _clean_text(metadata.get("target_type")),
        "id": metadata.get("target_id"),
        "url": _clean_text(metadata.get("target_url"))
        or _clean_text(metadata.get("url")),
        "comment_id": metadata.get("comment_id"),
        "parent_comment_id": metadata.get("parent_comment_id"),
    }
    return {
        "id": notification.id,
        "from": user_simple(notification.actor),
        "to": user_simple(notification.recipient),
        "time": notification.timestamp.__format__("%Y-%m-%d %H:%M:%S"),
        "title": _clean_text(metadata.get("title")) or notification.display_title,
        "verb": notification.verb,
        "unread": notification.unread,
        "content": notification.description,
        "public": notification.public,
        "target": target,
        "review": _extract_review(metadata),
    }
