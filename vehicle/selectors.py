# /vehicle/selectors.py
from django.db.models import Q

from users.access import has_driver_profile

from .models import Vehicle, VehicleGroup, VehicleInspection, VehicleTracking, VehicleType


def get_visible_scope_ids(user):
    if user.is_superuser:
        return None
    return user.get_subordinate_ids(include_self=True)


def get_visible_vehicle_types_queryset(user):
    queryset = VehicleType.objects.all()
    if user.is_superuser:
        return queryset
    visible_ids = get_visible_scope_ids(user) or []
    return queryset.filter(created_by_id__in=visible_ids)


def get_visible_vehicle_groups_queryset(user):
    queryset = VehicleGroup.objects.all()
    if user.is_superuser:
        return queryset
    visible_ids = get_visible_scope_ids(user) or []
    return queryset.filter(created_by_id__in=visible_ids)


def get_visible_vehicles_queryset(user):
    queryset = Vehicle.objects.select_related(
        'vehicle_type', 'group', 'assigned_driver', 'assigned_driver__user'
    ).prefetch_related('drivers', 'drivers__user')

    if user.is_superuser:
        return queryset

    if has_driver_profile(user):
        return queryset.filter(
            Q(assigned_driver=user.driver_profile) | Q(drivers=user.driver_profile)
        ).distinct()

    visible_ids = get_visible_scope_ids(user) or []
    return queryset.filter(
        Q(created_by_id__in=visible_ids)
        | Q(assigned_driver__user_id__in=visible_ids)
        | Q(drivers__user_id__in=visible_ids)
    ).distinct()


def get_visible_trackings_queryset(user):
    queryset = VehicleTracking.objects.select_related('vehicle')
    visible_vehicle_ids = get_visible_vehicles_queryset(user).values_list('id', flat=True)
    return queryset.filter(vehicle_id__in=visible_vehicle_ids)


def get_visible_inspections_queryset(user):
    queryset = VehicleInspection.objects.select_related(
        'vehicle', 'vehicle__assigned_driver', 'vehicle__assigned_driver__user'
    ).prefetch_related('vehicle__drivers', 'vehicle__drivers__user')

    if user.is_superuser:
        return queryset

    if has_driver_profile(user):
        return queryset.filter(
            Q(vehicle__assigned_driver=user.driver_profile)
            | Q(vehicle__drivers=user.driver_profile)
        ).distinct()

    visible_ids = get_visible_scope_ids(user) or []
    return queryset.filter(
        Q(created_by_id__in=visible_ids)
        | Q(vehicle__created_by_id__in=visible_ids)
        | Q(vehicle__assigned_driver__user_id__in=visible_ids)
        | Q(vehicle__drivers__user_id__in=visible_ids)
    ).distinct()
