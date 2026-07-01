from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .models import Notification
from .serializers import NotificationSerializer


def notification_group_name(user_id: int) -> str:
    return f'notifications.user.{user_id}'


def _normalize_recipients(recipients):
    if recipients is None:
        return []
    if hasattr(recipients, 'all'):
        recipients = recipients.all()

    normalized = []
    seen_ids = set()
    for recipient in recipients:
        if not recipient or not getattr(recipient, 'pk', None):
            continue
        if recipient.pk in seen_ids or not recipient.is_active:
            continue
        seen_ids.add(recipient.pk)
        normalized.append(recipient)
    return normalized


def serialize_notification(notification: Notification):
    return NotificationSerializer(notification).data


def push_notification(notification: Notification):
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    async_to_sync(channel_layer.group_send)(
        notification_group_name(notification.recipient_id),
        {
            'type': 'notification.message',
            'notification': serialize_notification(notification),
        },
    )


def create_notification(
    *,
    recipient,
    title: str,
    message: str,
    category: str,
    actor=None,
    payload=None,
):
    if recipient is None or not getattr(recipient, 'is_active', False):
        return None

    notification = Notification.objects.create(
        recipient=recipient,
        actor=actor,
        category=category,
        title=title,
        message=message,
        payload=payload or {},
    )
    push_notification(notification)
    return notification


def create_notifications(
    *,
    recipients,
    title: str,
    message: str,
    category: str,
    actor=None,
    payload=None,
    skip_actor: bool = True,
):
    notifications = []
    for recipient in _normalize_recipients(recipients):
        if skip_actor and actor and recipient.pk == actor.pk:
            continue
        notification = Notification.objects.create(
            recipient=recipient,
            actor=actor,
            category=category,
            title=title,
            message=message,
            payload=payload or {},
        )
        notifications.append(notification)

    for notification in notifications:
        push_notification(notification)

    return notifications
