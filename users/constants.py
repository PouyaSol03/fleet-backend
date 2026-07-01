# /user/constants.py
SUPERADMIN_AUTHORITY = 'superadmin'
USER_AUTHORITY = 'user'
DRIVER_AUTHORITY = 'driver'


ALL_PERMISSION_CODES = sorted(
    {
        'dashboard.view',
        'reports.financial.view',
        'reports.operational.view',
        'system.configure',
        'users.view',
        'users.create',
        'users.update',
        'users.delete',
        'access_groups.view',
        'access_groups.create',
        'access_groups.update',
        'access_groups.delete',
        'drivers.view',
        'drivers.create',
        'drivers.update',
        'drivers.delete',
        'vehicles.view',
        'vehicles.create',
        'vehicles.update',
        'vehicles.delete',
        'vehicle_types.view',
        'vehicle_types.create',
        'vehicle_types.update',
        'vehicle_types.delete',
        'vehicle_groups.view',
        'vehicle_groups.create',
        'vehicle_groups.update',
        'vehicle_groups.delete',
        'inspections.view',
        'inspections.create',
        'inspections.update',
        'inspections.delete',
        'map.view',
        'missions.view',
        'missions.create',
        'missions.update',
        'missions.delete',
        'mission_requests.view',
        'mission_requests.create',
        'mission_requests.update',
        'mission_requests.delete',
    }
)


DRIVER_PERMISSION_CODES = sorted(
    {
        'drivers.view',
        'vehicles.view',
        'inspections.view',
        'missions.view',
        'map.view',
    }
)
