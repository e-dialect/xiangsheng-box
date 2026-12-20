from django.contrib.auth.models import User
from django.db.models import Q
from user.public_identity import public_name

from .models import Notification


def send_event_notification(
    *,
    actor,
    recipient,
    verb,
    description="",
    action_object=None,
    metadata=None,
):
    if recipient is None or actor is None or recipient.id == actor.id:
        return None
    return Notification.objects.create(
        actor=actor,
        recipient=recipient,
        verb=verb,
        description=description,
        related_object=action_object,
        metadata=metadata or {},
    )


def send_notification(
    sender, recipients, content, target=None, action_object=None, title=None
):
    if recipients is None:
        recipients = User.objects.filter(is_superuser=True, is_active=True)
        if sender is not None:
            recipients = recipients.exclude(id=sender.id)
        if not recipients.exists():
            return []
    if sender is None:
        sender = User.objects.filter(is_superuser=True).order_by("id").first()
    if title is None:
        title = f"【通知】{public_name(sender)} 回复了你"
    try:
        len(recipients)
    except TypeError:
        recipients = [recipients]
    notifications = [
        Notification.objects.create(
            actor=sender,
            recipient=recipient,
            verb=Notification.Verb.SYSTEM,
            description=content,
            target=target if isinstance(target, Notification) else None,
            related_object=action_object,
            metadata={"title": title},
        )
        for recipient in recipients
    ]
    return [notification.id for notification in notifications]


def mark_notification_read(notification):
    if isinstance(notification.target, Notification):
        notification.target.unread = False
        notification.target.save()
        Notification.objects.filter(Q(target=notification.target)).update(unread=False)
    else:
        notification.unread = False
        notification.save()
