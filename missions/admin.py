from django.contrib import admin

from .models import Mission, MissionCompletionReport, MissionRequest


@admin.register(Mission)
class MissionAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'title',
        'driver',
        'vehicle',
        'vehicle_type',
        'mission_type',
        'direction',
        'driver_wait_minutes',
        'destination',
        'start_date',
        'status',
        'is_special',
    )
    list_filter = ('vehicle_type', 'mission_type', 'direction', 'status', 'is_special')
    search_fields = ('title', 'destination', 'driver__name', 'vehicle__model', 'notes')


@admin.register(MissionRequest)
class MissionRequestAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'title',
        'requested_by',
        'suggested_driver',
        'vehicle',
        'vehicle_type',
        'mission_type',
        'direction',
        'driver_wait_minutes',
        'status',
        'created_at',
    )
    list_filter = ('vehicle_type', 'mission_type', 'direction', 'status', 'is_special')
    search_fields = ('title', 'requested_by__username', 'origin', 'destination', 'notes')


@admin.register(MissionCompletionReport)
class MissionCompletionReportAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'mission',
        'report_type',
        'action',
        'start_kilometers',
        'end_kilometers',
        'submitted_by',
        'created_at',
    )
    list_filter = ('report_type', 'action')
    search_fields = ('mission__title', 'submitted_by__username', 'note')
