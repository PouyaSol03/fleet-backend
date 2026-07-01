from django.contrib import admin

from .models import TraccarConfig, Vehicle, VehicleGroup, VehicleInspection, VehicleTracking, VehicleType


@admin.register(VehicleType)
class VehicleTypeAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'created_by')
    search_fields = ('name',)


@admin.register(VehicleGroup)
class VehicleGroupAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'created_by')
    search_fields = ('name',)


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'model',
        'imei',
        'status',
        'capacity',
        'current_kilometer',
        'gas_liters',
        'vehicle_type',
        'group',
        'assigned_driver',
        'driver_count',
        'created_by',
    )
    list_filter = ('status', 'vehicle_type', 'group')
    search_fields = ('model', 'imei', 'plate_number', 'parking_place', 'station_place', 'mission_place')

    def driver_count(self, obj):
        return obj.drivers.count()

    driver_count.short_description = 'Drivers'


@admin.register(VehicleTracking)
class VehicleTrackingAdmin(admin.ModelAdmin):
    list_display = ('id', 'vehicle', 'source', 'reported_at', 'kilometer', 'speed_kmh')
    list_filter = ('vehicle', 'source')
    search_fields = ('vehicle__model', 'notes')


@admin.register(VehicleInspection)
class VehicleInspectionAdmin(admin.ModelAdmin):
    list_display = ('id', 'vehicle', 'inspection_date', 'status', 'inspector_name', 'created_by')
    list_filter = ('status',)
    search_fields = ('vehicle__model', 'inspector_name', 'inspection_report')


@admin.register(TraccarConfig)
class TraccarConfigAdmin(admin.ModelAdmin):
    list_display = ('id', 'api_url', 'username', 'is_active', 'updated_by', 'updated_at')
