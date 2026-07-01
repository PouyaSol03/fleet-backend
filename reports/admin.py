from django.contrib import admin

from .models import MissionViolationReport, Offense


@admin.register(Offense)
class OffenseAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'driver',
        'mission',
        'offense_type',
        'source',
        'severity',
        'distance_km',
        'offense_time',
        'registered_by',
    )
    list_filter = ('offense_type', 'source', 'severity')
    search_fields = ('driver__name', 'mission__title', 'description', 'registered_by__username')


@admin.register(MissionViolationReport)
class MissionViolationReportAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'mission',
        'driver',
        'offense_type',
        'severity',
        'status',
        'reported_by',
        'reviewed_by',
        'accepted_offense',
        'created_at',
    )
    list_filter = ('offense_type', 'severity', 'status')
    search_fields = (
        'mission__title',
        'driver__name',
        'description',
        'reported_by__username',
        'reviewed_by__username',
    )
