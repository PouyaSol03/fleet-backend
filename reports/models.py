# /reports/models.py 
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from users.models import Driver
from missions.models import Mission, MissionStatus


class OffenseType(models.TextChoices):
    OVERSPEED = 'overspeed', 'Overspeed'
    HARSH_DRIVING = 'harsh_driving', 'Harsh driving'
    DANGEROUS_CORNERING = 'dangerous_cornering', 'Dangerous cornering'
    SPEEDING = 'speeding', 'Speeding'
    ROUTE_DEVIATION = 'route_deviation', 'Route deviation'
    UNAUTHORIZED_STOP = 'unauthorized_stop', 'Unauthorized stop'
    FUEL_ANOMALY = 'fuel_anomaly', 'Fuel anomaly'
    OTHER = 'other', 'Other'


class OffenseSeverity(models.TextChoices):
    LOW = 'low', 'Low'
    MEDIUM = 'medium', 'Medium'
    HIGH = 'high', 'High'
    CRITICAL = 'critical', 'Critical'


class OffenseSource(models.TextChoices):
    AUTOMATIC = 'automatic', 'Automatic'
    INSPECTION = 'inspection', 'Inspection'
    STAFF = 'staff', 'Staff'


AUTOMATIC_OFFENSE_TYPES = {
    OffenseType.OVERSPEED,
    OffenseType.HARSH_DRIVING,
    OffenseType.DANGEROUS_CORNERING,
}


class Offense(models.Model):
    driver = models.ForeignKey(
        Driver,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='offenses',
    )
    mission = models.ForeignKey(
        Mission,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='offenses',
    )
    offense_type = models.CharField(
        max_length=32,
        choices=OffenseType.choices,
        default=OffenseType.OTHER,
    )
    source = models.CharField(
        max_length=16,
        choices=OffenseSource.choices,
        default=OffenseSource.STAFF,
    )
    severity = models.CharField(
        max_length=16,
        choices=OffenseSeverity.choices,
        default=OffenseSeverity.MEDIUM,
    )
    vehicle = models.ForeignKey(
        'vehicle.Vehicle',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='offenses',
    )
    distance_km = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    offense_time = models.DateTimeField(default=timezone.now)
    description = models.TextField(blank=True)
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='registered_offenses',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-offense_time', '-id']
        indexes = [
            models.Index(fields=['offense_time']),
            models.Index(fields=['latitude', 'longitude']),
            models.Index(fields=['source', 'offense_type']),
            models.Index(fields=['mission', 'offense_time']),
        ]

    def clean(self):
        if self.source == OffenseSource.AUTOMATIC and self.offense_type not in AUTOMATIC_OFFENSE_TYPES:
            raise ValidationError(
                {'offense_type': 'Automatic offenses must be overspeed, harsh_driving, or dangerous_cornering.'}
            )

    def __str__(self):
        return f'{self.get_offense_type_display()} - {self.offense_time:%Y-%m-%d %H:%M}'


class MissionViolationStatus(models.TextChoices):
    PENDING = 'pending', 'Pending'
    ACCEPTED = 'accepted', 'Accepted'
    REJECTED = 'rejected', 'Rejected'


class MissionViolationReport(models.Model):
    mission = models.ForeignKey(
        Mission,
        on_delete=models.CASCADE,
        related_name='violation_reports',
    )
    driver = models.ForeignKey(
        Driver,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='mission_violation_reports',
    )
    vehicle = models.ForeignKey(
        'vehicle.Vehicle',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='mission_violation_reports',
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='mission_violation_reports',
    )
    offense_type = models.CharField(
        max_length=32,
        choices=OffenseType.choices,
        default=OffenseType.OTHER,
    )
    severity = models.CharField(
        max_length=16,
        choices=OffenseSeverity.choices,
        default=OffenseSeverity.MEDIUM,
    )
    occurred_at = models.DateTimeField(default=timezone.now)
    description = models.TextField()
    status = models.CharField(
        max_length=16,
        choices=MissionViolationStatus.choices,
        default=MissionViolationStatus.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reviewed_mission_violation_reports',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    accepted_offense = models.OneToOneField(
        Offense,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='source_violation_report',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['mission', 'status']),
            models.Index(fields=['driver', 'status']),
            models.Index(fields=['reported_by', 'status']),
            models.Index(fields=['status', 'created_at']),
        ]

    def clean(self):
        if self.mission_id and self.mission.status not in {
            MissionStatus.DONE,
            MissionStatus.CANCELED,
        }:
            raise ValidationError({'mission': 'Violation reports can only be submitted after mission end.'})
        if not (self.description or '').strip():
            raise ValidationError({'description': 'Description is required.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.get_offense_type_display()} report for mission #{self.mission_id}'
