# /vhicle/models.py 
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator


class VehicleStatus(models.TextChoices):
    ACTIVE = 'active', 'Active'
    INACTIVE = 'inactive', 'Inactive'
    MAINTENANCE = 'maintenance', 'Maintenance'
    ON_MISSION = 'on_mission', 'On mission'


class InspectionStatus(models.TextChoices):
    PASSED = 'passed', 'Passed'
    NEEDS_REPAIR = 'needs_repair', 'Needs repair'
    FAILED = 'failed', 'Failed'


class VehicleType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='vehicle_vehicletype_created',
    )

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.name


class VehicleGroup(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='vehicle_vehiclegroup_created',
    )

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.name


class Vehicle(models.Model):
    vehicle_type = models.ForeignKey(
        VehicleType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='vehicles',
    )
    group = models.ForeignKey(
        VehicleGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='vehicles',
    )
    model = models.CharField(max_length=120)
    plate_number = models.CharField(max_length=32, blank=True)
    capacity = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(
        max_length=16,
        choices=VehicleStatus.choices,
        default=VehicleStatus.ACTIVE,
    )
    assigned_driver = models.ForeignKey(
        'users.Driver',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_vehicles',
    )
    drivers = models.ManyToManyField(
        'users.Driver',
        blank=True,
        related_name='vehicles',
    )
    vehicle = models.ForeignKey(
        'vehicle.Vehicle',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='related_vehicles',
    )
    parking_place = models.CharField(max_length=200, blank=True)
    station_place = models.CharField(max_length=200, blank=True)
    mission_place = models.CharField(max_length=200, blank=True)
    first_kilometer = models.PositiveIntegerField(default=0)
    current_kilometer = models.PositiveIntegerField(
        default=0,
        validators=[MinValueValidator(0)]
    )
    gas_liters = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    service_and_maintenance_report = models.TextField(blank=True)
    periodic_technical_service_report = models.TextField(blank=True)
    insurance_provider = models.CharField(max_length=120, blank=True)
    insurance_policy_number = models.CharField(max_length=120, blank=True)
    insurance_expiry_date = models.DateField(null=True, blank=True)
    replaced_parts = models.JSONField(default=list, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    imei = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    traccar_device_id = models.BigIntegerField(null=True, blank=True)
    traccar_last_update = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='vehicle_vehicle_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        if self.plate_number:
            return f'{self.model} ({self.plate_number})'
        return self.model

    def clean(self):
        if self.current_kilometer < self.first_kilometer:
            raise ValidationError(
                {'current_kilometer': 'Current kilometer cannot be less than first kilometer.'}
            )
        if self.imei:
            conflict = Vehicle.objects.filter(imei=self.imei).exclude(pk=self.pk)
            if conflict.exists():
                raise ValidationError({'imei': 'This IMEI is already assigned to another vehicle.'})
    
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class VehicleTracking(models.Model):
    class TrackingSource(models.TextChoices):
        MANUAL = 'manual', 'Manual'
        TRACCAR = 'traccar', 'Traccar'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='trackings')
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    speed_kmh = models.PositiveSmallIntegerField(default=0)
    kilometer = models.PositiveIntegerField(default=0)
    gas_liters = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    reported_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)
    mission = models.ForeignKey(
        'missions.Mission',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='trackings',
    )
    source = models.CharField(
        max_length=16,
        choices=TrackingSource.choices,
        default=TrackingSource.MANUAL,
    )
    motion = models.BooleanField(null=True, blank=True)
    ignition = models.BooleanField(null=True, blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-reported_at', '-id']

    def __str__(self):
        return f'{self.vehicle.model} @ {self.reported_at:%Y-%m-%d %H:%M}'


class VehicleInspection(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='inspections')
    inspection_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=16,
        choices=InspectionStatus.choices,
        default=InspectionStatus.PASSED,
    )
    inspector_name = models.CharField(max_length=120)
    inspection_report = models.TextField(blank=True)
    next_inspection_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='vehicle_vehicleinspection_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-inspection_date', '-id']

    def __str__(self):
        return f'{self.vehicle.model} inspection on {self.inspection_date}'


class TraccarConfig(models.Model):
    api_url = models.URLField(blank=True)
    username = models.CharField(max_length=120, blank=True)
    password = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=False)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='vehicle_traccarconfig_updated',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'Traccar configuration'
        verbose_name_plural = 'Traccar configuration'

    def __str__(self):
        return self.api_url or 'Traccar configuration'

    def clean(self):
        if self.is_active and not (self.api_url and self.username and self.password):
            raise ValidationError('Active Traccar configuration requires API URL, username, and password.')

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        return cls.objects.order_by('id').first() or cls()
