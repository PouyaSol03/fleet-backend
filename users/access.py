from .constants import DRIVER_AUTHORITY, SUPERADMIN_AUTHORITY, USER_AUTHORITY


MISSION_REQUEST_REVIEW_PERMISSIONS = (
    'missions.create',
    'mission_requests.update',
)

def has_driver_profile(user) -> bool:
    return bool(
        user
        and getattr(user, 'is_authenticated', False)
        and hasattr(user, 'driver_profile')
    )


def is_driver_user(user) -> bool:
    return bool(
        user
        and getattr(user, 'is_authenticated', False)
        and hasattr(user, 'driver_profile')
    )


def get_user_type(user) -> str:
    if user and getattr(user, 'is_superuser', False):
        return SUPERADMIN_AUTHORITY
    if is_driver_user(user):
        return DRIVER_AUTHORITY
    return USER_AUTHORITY


def can_review_mission_requests(user) -> bool:
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    return all(user.has_permission_code(code) for code in MISSION_REQUEST_REVIEW_PERMISSIONS)
