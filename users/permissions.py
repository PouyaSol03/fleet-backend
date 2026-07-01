# /user/permissions.py
from collections.abc import Iterable

from rest_framework.permissions import BasePermission


def normalize_permissions(required_permissions):
    if not required_permissions:
        return []
    if isinstance(required_permissions, str):
        return [required_permissions]
    if isinstance(required_permissions, Iterable):
        return [permission for permission in required_permissions if permission]
    return []


def user_has_permissions(user, required_permissions) -> bool:
    permissions = normalize_permissions(required_permissions)
    if not permissions:
        return True
    if not user or not user.is_authenticated:
        return False
    return all(user.has_permission_code(permission) for permission in permissions)


class HasMappedPermissions(BasePermission):
    def has_permission(self, request, view):
        permission_map = getattr(view, 'permission_required_map', {})
        required_permissions = permission_map.get(request.method)
        return user_has_permissions(request.user, required_permissions)
