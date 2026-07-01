#  /vehicle/serializers.py
from decimal import Decimal

from rest_framework import serializers

from users.models import Driver

from .models import Vehicle, VehicleGroup, VehicleInspection, VehicleTracking, VehicleType
from .models import TraccarConfig
from .traccar import build_vehicle_live_status


class VehicleTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleType
        fields = ['id', 'name', 'description']


class VehicleGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleGroup
        fields = ['id', 'name', 'description']


class VehicleSerializer(serializers.ModelSerializer):
    _UNSET = object()

    typeId = serializers.PrimaryKeyRelatedField(
        source='vehicle_type',
        queryset=VehicleType.objects.all(),
        required=False,
        allow_null=True,
    )
    groupId = serializers.PrimaryKeyRelatedField(
        source='group',
        queryset=VehicleGroup.objects.all(),
        required=False,
        allow_null=True,
    )
    typeName = serializers.CharField(source='vehicle_type.name', read_only=True)
    groupName = serializers.CharField(source='group.name', read_only=True)
    driverId = serializers.PrimaryKeyRelatedField(
        source='assigned_driver',
        queryset=Driver.objects.all(),
        required=False,
        allow_null=True,
    )
    driverName = serializers.CharField(source='assigned_driver.name', read_only=True)
    driverIds = serializers.PrimaryKeyRelatedField(
        source='drivers',
        queryset=Driver.objects.all(),
        many=True,
        required=False,
    )
    driverNames = serializers.SerializerMethodField()
    plateNumber = serializers.CharField(source='plate_number', required=False, allow_blank=True)
    numberOfPeople = serializers.IntegerField(source='capacity', min_value=1)
    parkingPlace = serializers.CharField(source='parking_place', required=False, allow_blank=True)
    stationPlace = serializers.CharField(source='station_place', required=False, allow_blank=True)
    missionPlace = serializers.CharField(source='mission_place', required=False, allow_blank=True)
    firstKilometer = serializers.IntegerField(source='first_kilometer', min_value=0)
    currentKilometer = serializers.IntegerField(source='current_kilometer', min_value=0)
    location = serializers.JSONField(required=False, allow_null=True)
    gas = serializers.DecimalField(
        source='gas_liters',
        max_digits=7,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    serviceReport = serializers.CharField(
        source='service_and_maintenance_report',
        required=False,
        allow_blank=True,
    )
    technicalServiceReport = serializers.CharField(
        source='periodic_technical_service_report',
        required=False,
        allow_blank=True,
    )
    insuranceProvider = serializers.CharField(
        source='insurance_provider',
        required=False,
        allow_blank=True,
    )
    insurancePolicyNumber = serializers.CharField(
        source='insurance_policy_number',
        required=False,
        allow_blank=True,
    )
    insuranceExpiryDate = serializers.DateField(
        source='insurance_expiry_date',
        required=False,
        allow_null=True,
    )
    replacedParts = serializers.JSONField(source='replaced_parts', required=False)
    imei = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    traccarDeviceId = serializers.IntegerField(source='traccar_device_id', read_only=True)
    traccarLastUpdate = serializers.DateTimeField(source='traccar_last_update', read_only=True)

    class Meta:
        model = Vehicle
        fields = [
            'id',
            'typeId',
            'groupId',
            'typeName',
            'groupName',
            'driverId',
            'driverName',
            'driverIds',
            'driverNames',
            'model',
            'plateNumber',
            'numberOfPeople',
            'status',
            'parkingPlace',
            'stationPlace',
            'missionPlace',
            'firstKilometer',
            'currentKilometer',
            'location',
            'gas',
            'imei',
            'traccarDeviceId',
            'traccarLastUpdate',
            'serviceReport',
            'technicalServiceReport',
            'insuranceProvider',
            'insurancePolicyNumber',
            'insuranceExpiryDate',
            'replacedParts',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']

    def validate(self, attrs):
        imei = attrs.get('imei', getattr(self.instance, 'imei', None))
        normalized_imei = (imei or '').strip() or None
        attrs['imei'] = normalized_imei

        if normalized_imei:
            queryset = Vehicle.objects.filter(imei=normalized_imei)
            if self.instance:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError({'imei': 'This IMEI is already assigned to another vehicle.'})

        first = attrs.get('first_kilometer', getattr(self.instance, 'first_kilometer', 0))
        current = attrs.get(
            'current_kilometer',
            getattr(self.instance, 'current_kilometer', first),
        )
        if current < first:
            raise serializers.ValidationError(
                {'currentKilometer': 'Current kilometer cannot be less than first kilometer.'}
            )
        return attrs

    def get_driverNames(self, obj):
        return [driver.name for driver in obj.drivers.all()]

    def validate_location(self, value):
        if value in (None, {}):
            return value
        if not isinstance(value, dict):
            raise serializers.ValidationError('location must be an object.')
        if 'lat' not in value or 'lng' not in value:
            raise serializers.ValidationError('location requires lat and lng.')
        return value

    def validate_replaced_parts(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError('replacedParts must be a list.')
        return value

    def _extract_location(self, validated_data):
        location = validated_data.pop('location', None)
        if location in (None, {}):
            return
        validated_data['latitude'] = location['lat']
        validated_data['longitude'] = location['lng']

    def _pop_driver_payload(self, validated_data):
        drivers = validated_data.pop('drivers', self._UNSET)
        assigned_driver = validated_data.pop('assigned_driver', self._UNSET)
        return drivers, assigned_driver

    def _apply_driver_payload(self, vehicle, drivers, assigned_driver):
        if drivers is not self._UNSET:
            vehicle.drivers.set(drivers)

        if assigned_driver is not self._UNSET:
            if vehicle.assigned_driver_id != (assigned_driver.id if assigned_driver else None):
                vehicle.assigned_driver = assigned_driver
                vehicle.save(update_fields=['assigned_driver'])
            if assigned_driver:
                vehicle.drivers.add(assigned_driver)
            return

        if drivers is not self._UNSET:
            first_driver = drivers[0] if drivers else None
            first_driver_id = first_driver.id if first_driver else None
            if vehicle.assigned_driver_id != first_driver_id:
                vehicle.assigned_driver = first_driver
                vehicle.save(update_fields=['assigned_driver'])

    def create(self, validated_data):
        drivers, assigned_driver = self._pop_driver_payload(validated_data)
        self._extract_location(validated_data)
        vehicle = super().create(validated_data)
        self._apply_driver_payload(vehicle, drivers, assigned_driver)
        return vehicle

    def update(self, instance, validated_data):
        drivers, assigned_driver = self._pop_driver_payload(validated_data)
        self._extract_location(validated_data)
        vehicle = super().update(instance, validated_data)
        self._apply_driver_payload(vehicle, drivers, assigned_driver)
        return vehicle

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.latitude is None or instance.longitude is None:
            data['location'] = None
        else:
            data['location'] = {
                'lat': float(instance.latitude),
                'lng': float(instance.longitude),
            }
        return data


class VehicleTrackingSerializer(serializers.ModelSerializer):
    vehicleId = serializers.PrimaryKeyRelatedField(source='vehicle', queryset=Vehicle.objects.all())
    vehicleModel = serializers.CharField(source='vehicle.model', read_only=True)
    speedKmh = serializers.IntegerField(source='speed_kmh', min_value=0, required=False)
    reportedAt = serializers.DateTimeField(source='reported_at', required=False)
    gas = serializers.DecimalField(
        source='gas_liters',
        max_digits=7,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
        allow_null=True,
    )
    motion = serializers.BooleanField(required=False, allow_null=True)
    ignition = serializers.BooleanField(required=False, allow_null=True)
    source = serializers.CharField(read_only=True)

    class Meta:
        model = VehicleTracking
        fields = [
            'id',
            'vehicleId',
            'vehicleModel',
            'latitude',
            'longitude',
            'speedKmh',
            'kilometer',
            'gas',
            'source',
            'motion',
            'ignition',
            'reportedAt',
            'notes',
        ]

    def validate(self, attrs):
        vehicle = attrs.get('vehicle', getattr(self.instance, 'vehicle', None))
        kilometer = attrs.get('kilometer', getattr(self.instance, 'kilometer', 0))
        if vehicle and kilometer < vehicle.first_kilometer:
            raise serializers.ValidationError(
                {'kilometer': 'Tracking kilometer cannot be less than vehicle first kilometer.'}
            )
        return attrs


class VehicleInspectionSerializer(serializers.ModelSerializer):
    vehicleId = serializers.PrimaryKeyRelatedField(source='vehicle', queryset=Vehicle.objects.all())
    vehicleModel = serializers.CharField(source='vehicle.model', read_only=True)
    inspectionDate = serializers.DateField(source='inspection_date')
    inspectorName = serializers.CharField(source='inspector_name')
    inspectionReport = serializers.CharField(source='inspection_report', allow_blank=True)
    nextInspectionDate = serializers.DateField(
        source='next_inspection_date',
        required=False,
        allow_null=True,
    )

    class Meta:
        model = VehicleInspection
        fields = [
            'id',
            'vehicleId',
            'vehicleModel',
            'inspectionDate',
            'status',
            'inspectorName',
            'inspectionReport',
            'nextInspectionDate',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']


class TraccarConfigSerializer(serializers.ModelSerializer):
    isConfigured = serializers.SerializerMethodField()

    class Meta:
        model = TraccarConfig
        fields = [
            'api_url',
            'username',
            'password',
            'is_active',
            'isConfigured',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at', 'isConfigured']

    def get_isConfigured(self, obj):
        return bool(obj.api_url and obj.username and obj.password)


class TraccarSyncResponseSerializer(serializers.Serializer):
    syncedCount = serializers.IntegerField()
    missingCount = serializers.IntegerField()
    vehicleCount = serializers.IntegerField()


class VehicleLiveSerializer(VehicleSerializer):
    trackingStatus = serializers.SerializerMethodField()
    traccarOnline = serializers.SerializerMethodField()
    traccarMotion = serializers.SerializerMethodField()
    traccarIgnition = serializers.SerializerMethodField()
    traccarSpeedKmh = serializers.SerializerMethodField()
    lastReportedAt = serializers.SerializerMethodField()

    class Meta(VehicleSerializer.Meta):
        fields = VehicleSerializer.Meta.fields + [
            'trackingStatus',
            'traccarOnline',
            'traccarMotion',
            'traccarIgnition',
            'traccarSpeedKmh',
            'lastReportedAt',
        ]

    def _status_payload(self, obj):
        cache_attr = '_traccar_live_status_cache'
        if not hasattr(obj, cache_attr):
            setattr(obj, cache_attr, build_vehicle_live_status(obj))
        return getattr(obj, cache_attr)

    def get_trackingStatus(self, obj):
        return self._status_payload(obj)['trackingStatus']

    def get_traccarOnline(self, obj):
        return self._status_payload(obj)['traccarOnline']

    def get_traccarMotion(self, obj):
        return self._status_payload(obj)['traccarMotion']

    def get_traccarIgnition(self, obj):
        return self._status_payload(obj)['traccarIgnition']

    def get_traccarSpeedKmh(self, obj):
        return self._status_payload(obj)['traccarSpeedKmh']

    def get_lastReportedAt(self, obj):
        return self._status_payload(obj)['lastReportedAt']
