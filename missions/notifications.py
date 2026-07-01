from django.contrib.auth import get_user_model

from notifications.models import NotificationCategory
from notifications.services import create_notification, create_notifications
from users.access import can_review_mission_requests

User = get_user_model()


def _dedupe_users(users):
    seen_ids = set()
    normalized = []
    for user in users:
        if not user or not getattr(user, 'pk', None):
            continue
        if user.pk in seen_ids:
            continue
        seen_ids.add(user.pk)
        normalized.append(user)
    return normalized


def get_request_reviewers(exclude_user_id=None):
    reviewers = []
    queryset = User.objects.select_related('access_group').filter(is_active=True)
    for user in queryset:
        if exclude_user_id and user.pk == exclude_user_id:
            continue
        if can_review_mission_requests(user):
            reviewers.append(user)
    return reviewers


def get_mission_watchers(mission):
    watchers = []
    source_request = getattr(mission, 'source_request', None)
    if source_request and source_request.requested_by_id:
        watchers.append(source_request.requested_by)
    watchers.extend(mission.passengers.all())
    if mission.driver and mission.driver.user_id:
        watchers.append(mission.driver.user)
    return _dedupe_users(watchers)


def notify_request_created(request_obj):
    create_notifications(
        recipients=get_request_reviewers(exclude_user_id=request_obj.requested_by_id),
        actor=request_obj.requested_by,
        category=NotificationCategory.MISSION_REQUEST,
        title='درخواست ماموریت جدید',
        message=f'درخواست "{request_obj.title}" برای بررسی ثبت شد.',
        payload={
            'requestId': request_obj.id,
            'status': request_obj.status,
            'event': 'mission_request.created',
        },
    )


def notify_request_accepted(request_obj, actor):
    create_notification(
        recipient=request_obj.requested_by,
        actor=actor,
        category=NotificationCategory.MISSION_REQUEST,
        title='درخواست ماموریت تایید شد',
        message=f'درخواست "{request_obj.title}" تایید و به ماموریت تبدیل شد.',
        payload={
            'requestId': request_obj.id,
            'missionId': request_obj.converted_mission_id,
            'status': request_obj.status,
            'event': 'mission_request.accepted',
        },
    )


def notify_request_rejected(request_obj, actor):
    create_notification(
        recipient=request_obj.requested_by,
        actor=actor,
        category=NotificationCategory.MISSION_REQUEST,
        title='درخواست ماموریت رد شد',
        message=f'درخواست "{request_obj.title}" رد شد.',
        payload={
            'requestId': request_obj.id,
            'status': request_obj.status,
            'event': 'mission_request.rejected',
        },
    )


def notify_mission_status_changed(mission, actor):
    create_notifications(
        recipients=get_mission_watchers(mission),
        actor=actor,
        category=NotificationCategory.MISSION,
        title='وضعیت ماموریت تغییر کرد',
        message=f'ماموریت "{mission.title}" اکنون در وضعیت "{mission.status}" است.',
        payload={
            'missionId': mission.id,
            'status': mission.status,
            'event': 'mission.status_changed',
        },
    )
