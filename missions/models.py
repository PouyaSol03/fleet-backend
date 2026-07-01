# /missions/models
from django.conf import settings
from django.db import models
from django.utils import timezone

from users.models import Driver


class MissionVehicleType(models.TextChoices):
    IN_CITY = 'in_city', 'In city'
    OUT_OF_CITY = 'out_of_city', 'Out of city'


class MissionType(models.TextChoices):
    SINGLE = 'single', 'Single'
    PERIODIC = 'periodic', 'Periodic'


class MissionDirection(models.TextChoices):
    ONE_WAY = 'one_way', 'One way'
    ROUND_TRIP = 'round_trip', 'Round trip'


class MissionStatus(models.TextChoices):
    PLANNED = 'planned', 'Planned'
    ACTIVE = 'active', 'Active'
    DONE = 'done', 'Done'
    CANCELED = 'canceled', 'Canceled'


def filter_driver_visible_missions(queryset):
    today = timezone.localdate()
    return queryset.filter(
        models.Q(end_date__gte=today)
        | models.Q(end_date__isnull=True, start_date__gte=today)
    )


class MissionRequestStatus(models.TextChoices):
    PENDING = 'pending', 'Pending'
    APPROVED = 'approved', 'Approved'
    REJECTED = 'rejected', 'Rejected'


class MissionCompletionReportType(models.TextChoices):
    DRIVER = 'driver', 'Driver'
    MANAGER = 'manager', 'Manager'


class MissionCompletionReportAction(models.TextChoices):
    COMPLETED = 'completed', 'Completed'
    CANCELED = 'canceled', 'Canceled'


class Mission(models.Model):
    title = models.CharField(max_length=150)
    driver = models.ForeignKey(
        Driver,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='missions',
    )
    vehicle = models.ForeignKey(
        'vehicle.Vehicle',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='missions',
    )
    passengers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='assigned_missions',
    )
    vehicle_type = models.CharField(
        max_length=16,
        choices=MissionVehicleType.choices,
        default=MissionVehicleType.IN_CITY,
    )
    mission_type = models.CharField(
        max_length=16,
        choices=MissionType.choices,
        default=MissionType.SINGLE,
    )
    is_special = models.BooleanField(default=False)
    origin = models.CharField(max_length=255, blank=True, default='')
    destination = models.CharField(max_length=255)
    pickup_points = models.JSONField(default=list, blank=True)
    dropoff_points = models.JSONField(default=list, blank=True)
    origin_points = models.JSONField(default=list, blank=True)
    destination_points = models.JSONField(default=list, blank=True)
    direction = models.CharField(
        max_length=16,
        choices=MissionDirection.choices,
        default=MissionDirection.ONE_WAY,
    )
    has_freight = models.BooleanField(default=False)
    freight_description = models.TextField(blank=True)
    driver_wait_minutes = models.PositiveIntegerField(default=0)
    people_count = models.PositiveSmallIntegerField(default=1)
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    first_cost = models.PositiveBigIntegerField(default=0)
    status = models.CharField(
        max_length=16,
        choices=MissionStatus.choices,
        default=MissionStatus.PLANNED,
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_date', '-id']
        indexes = [
            models.Index(fields=['status', 'start_date']),
            models.Index(fields=['driver', 'status']),
            models.Index(fields=['vehicle', 'status']),
        ]

    def __str__(self):
        return f'{self.title} -> {self.destination}'

    @property
    def driver_status(self):
        return {
            MissionStatus.PLANNED: 'pending',
            MissionStatus.ACTIVE: 'accepted',
            MissionStatus.DONE: 'done',
            MissionStatus.CANCELED: 'canceled',
        }[self.status]

    @property
    def available_driver_actions(self):
        if self.status == MissionStatus.PLANNED:
            return ['accept', 'reject']
        if self.status == MissionStatus.ACTIVE:
            return ['done']
        return []


class MissionCompletionReport(models.Model):
    mission = models.ForeignKey(
        Mission,
        on_delete=models.CASCADE,
        related_name='completion_reports',
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='mission_completion_reports',
    )
    report_type = models.CharField(
        max_length=16,
        choices=MissionCompletionReportType.choices,
    )
    action = models.CharField(
        max_length=16,
        choices=MissionCompletionReportAction.choices,
    )
    start_kilometers = models.PositiveIntegerField(null=True, blank=True)
    end_kilometers = models.PositiveIntegerField(null=True, blank=True)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['mission', 'report_type'],
                name='missions_completion_report_unique_type',
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        if not (self.note or '').strip():
            raise ValidationError({'note': 'Report note is required.'})
        if (
            self.report_type == MissionCompletionReportType.DRIVER
            and self.action == MissionCompletionReportAction.COMPLETED
        ):
            if self.start_kilometers is None:
                raise ValidationError({'start_kilometers': 'Start kilometers is required.'})
            if self.end_kilometers is None:
                raise ValidationError({'end_kilometers': 'End kilometers is required.'})
            if self.end_kilometers < self.start_kilometers:
                raise ValidationError({'end_kilometers': 'End kilometers cannot be less than start kilometers.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class MissionRequest(models.Model):
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='mission_requests',
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reviewed_mission_requests',
    )
    converted_mission = models.OneToOneField(
        Mission,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='source_request',
    )
    vehicle = models.ForeignKey(
        'vehicle.Vehicle',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='mission_requests',
    )
    suggested_driver = models.ForeignKey(
        Driver,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='suggested_mission_requests',
    )
    passengers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='mission_request_passengers',
    )
    title = models.CharField(max_length=150)
    vehicle_type = models.CharField(
        max_length=16,
        choices=MissionVehicleType.choices,
        default=MissionVehicleType.IN_CITY,
    )
    mission_type = models.CharField(
        max_length=16,
        choices=MissionType.choices,
        default=MissionType.SINGLE,
    )
    is_special = models.BooleanField(default=False)
    origin = models.CharField(max_length=255)
    destination = models.CharField(max_length=255)
    pickup_points = models.JSONField(default=list, blank=True)
    dropoff_points = models.JSONField(default=list, blank=True)
    origin_points = models.JSONField(default=list, blank=True)
    destination_points = models.JSONField(default=list, blank=True)
    direction = models.CharField(
        max_length=16,
        choices=MissionDirection.choices,
        default=MissionDirection.ONE_WAY,
    )
    has_freight = models.BooleanField(default=False)
    freight_description = models.TextField(blank=True)
    driver_wait_minutes = models.PositiveIntegerField(default=0)
    people_count = models.PositiveSmallIntegerField(default=1)
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    first_cost = models.PositiveBigIntegerField(default=0)
    status = models.CharField(
        max_length=16,
        choices=MissionRequestStatus.choices,
        default=MissionRequestStatus.PENDING,
    )
    notes = models.TextField(blank=True)
    admin_note = models.TextField(blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='deleted_mission_requests',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['status', 'start_date']),
            models.Index(fields=['requested_by', 'status']),
        ]

    def __str__(self):
        return f'{self.title} ({self.requested_by})'
