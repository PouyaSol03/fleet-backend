from django.contrib.auth import get_user_model
from rest_framework import serializers

from users.access import has_driver_profile
from users.models import Driver
from vehicle.models import Vehicle

from .models import (
    Mission,
    MissionCompletionReport,
    MissionCompletionReportAction,
    MissionCompletionReportType,
    MissionDirection,
    MissionRequest,
    MissionRequestStatus,
    MissionStatus,
    MissionType,
    MissionVehicleType,
)

User = get_user_model()


class StopListField(serializers.ListField):
    child = serializers.CharField(allow_blank=False, max_length=255)

    def to_internal_value(self, data):
        values = super().to_internal_value(data)
        return [value.strip() for value in values if value and value.strip()]


class RoutePointSerializer(serializers.Serializer):
    address = serializers.CharField(max_length=255)
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)
    time = serializers.DateTimeField(required=False, allow_null=True)


class MissionRouteMixin:
    def _clean_stop_list(self, values):
        return [str(value).strip() for value in (values or []) if str(value).strip()]

    def _normalize_points(self, points, field_name):
        normalized = []
        for point in points or []:
            address = str(point.get('address', '')).strip()
            if not address:
                continue
            lat = point.get('lat')
            lng = point.get('lng')
            if (lat is None) ^ (lng is None):
                raise serializers.ValidationError(
                    {field_name: 'Each point must include both lat and lng or neither.'}
                )
            row = {'address': address}
            if lat is not None and lng is not None:
                row['lat'] = float(lat)
                row['lng'] = float(lng)
            point_time = point.get('time')
            if point_time:
                row['time'] = (
                    point_time.isoformat()
                    if hasattr(point_time, 'isoformat')
                    else str(point_time)
                )
            normalized.append(row)
        return normalized

    def _validate_route_fields(self, attrs):
        origin = str(attrs.get('origin', getattr(self.instance, 'origin', '')) or '').strip()
        destination = str(
            attrs.get('destination', getattr(self.instance, 'destination', '')) or ''
        ).strip()
        pickup_points = self._clean_stop_list(
            attrs.get('pickup_points', getattr(self.instance, 'pickup_points', []))
        )
        dropoff_points = self._clean_stop_list(
            attrs.get('dropoff_points', getattr(self.instance, 'dropoff_points', []))
        )
        origin_points = self._normalize_points(
            attrs.get('origin_points', getattr(self.instance, 'origin_points', [])),
            'originPoints',
        )
        destination_points = self._normalize_points(
            attrs.get('destination_points', getattr(self.instance, 'destination_points', [])),
            'destinationPoints',
        )

        if not origin_points:
            if pickup_points:
                origin_points = [{'address': item} for item in pickup_points]
            elif origin:
                origin_points = [{'address': origin}]

        if not destination_points:
            if dropoff_points:
                destination_points = [{'address': item} for item in dropoff_points]
            elif destination:
                destination_points = [{'address': destination}]

        if not origin_points:
            raise serializers.ValidationError({'originPoints': 'At least one origin point is required.'})
        if not destination_points:
            raise serializers.ValidationError(
                {'destinationPoints': 'At least one destination point is required.'}
            )

        attrs['origin_points'] = origin_points
        attrs['destination_points'] = destination_points
        attrs['pickup_points'] = [item['address'] for item in origin_points]
        attrs['dropoff_points'] = [item['address'] for item in destination_points]
        attrs['origin'] = origin or origin_points[0]['address']
        attrs['destination'] = destination or destination_points[-1]['address']

    def _validate_common_fields(self, attrs):
        start_date = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end_date = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        passengers = attrs.get('passengers')
        people_count = attrs.get('people_count', getattr(self.instance, 'people_count', 1))
        mission_type = attrs.get('mission_type', getattr(self.instance, 'mission_type', MissionType.SINGLE))
        has_freight = attrs.get('has_freight', getattr(self.instance, 'has_freight', False))
        freight_description = str(
            attrs.get(
                'freight_description',
                getattr(self.instance, 'freight_description', ''),
            )
            or ''
        ).strip()

        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError({'endDate': 'End date cannot be earlier than start date.'})
        if passengers is not None and len(passengers) > people_count:
            raise serializers.ValidationError(
                {'passengerIds': 'Assigned passengers cannot exceed people count.'}
            )
        if mission_type not in {MissionType.SINGLE, MissionType.PERIODIC}:
            raise serializers.ValidationError({'missionType': 'Invalid mission type.'})
        if has_freight and not freight_description:
            raise serializers.ValidationError({'freightDescription': 'Freight description is required.'})
        attrs['freight_description'] = freight_description if has_freight else ''

    def _validate_vehicle_driver_link(self, attrs):
        driver = attrs.get('driver', getattr(self.instance, 'driver', None))
        vehicle = attrs.get('vehicle', getattr(self.instance, 'vehicle', None))

        if not driver:
            raise serializers.ValidationError({'driverId': 'Driver is required for missions.'})
        if not vehicle:
            raise serializers.ValidationError({'vehicleId': 'Vehicle is required for missions.'})

        linked = vehicle.assigned_driver_id == driver.id or vehicle.drivers.filter(id=driver.id).exists()
        if not linked:
            raise serializers.ValidationError(
                {'vehicleId': 'Selected vehicle is not assigned to the selected driver.'}
            )


class MissionSerializer(MissionRouteMixin, serializers.ModelSerializer):
    driverId = serializers.PrimaryKeyRelatedField(
        source='driver',
        queryset=Driver.objects.all(),
        required=False,
        allow_null=True,
    )
    driverName = serializers.CharField(source='driver.name', read_only=True)
    vehicleId = serializers.PrimaryKeyRelatedField(
        source='vehicle',
        queryset=Vehicle.objects.all(),
        required=False,
        allow_null=True,
    )
    vehicleModel = serializers.CharField(source='vehicle.model', read_only=True)
    passengerIds = serializers.PrimaryKeyRelatedField(
        source='passengers',
        queryset=User.objects.all(),
        many=True,
        required=False,
    )
    passengerNames = serializers.SerializerMethodField()
    vehicleType = serializers.ChoiceField(
        source='vehicle_type',
        choices=MissionVehicleType.choices,
    )
    missionType = serializers.ChoiceField(
        source='mission_type',
        choices=MissionType.choices,
        required=False,
    )
    scheduleType = serializers.SerializerMethodField()
    isSpecial = serializers.BooleanField(source='is_special', required=False)
    pickupPoints = StopListField(source='pickup_points', required=False)
    dropoffPoints = StopListField(source='dropoff_points', required=False)
    originPoints = RoutePointSerializer(source='origin_points', many=True, required=False)
    destinationPoints = RoutePointSerializer(
        source='destination_points',
        many=True,
        required=False,
    )
    tripDirection = serializers.ChoiceField(
        source='direction',
        choices=MissionDirection.choices,
        required=False,
    )
    hasFreight = serializers.BooleanField(source='has_freight', required=False)
    freightDescription = serializers.CharField(
        source='freight_description',
        required=False,
        allow_blank=True,
    )
    waitMinutes = serializers.IntegerField(
        source='driver_wait_minutes',
        min_value=0,
        required=False,
    )
    peopleCount = serializers.IntegerField(source='people_count', min_value=1)
    startDate = serializers.DateField(source='start_date')
    endDate = serializers.DateField(source='end_date', required=False, allow_null=True)
    firstCost = serializers.IntegerField(source='first_cost', min_value=0, required=False)
    driverStatus = serializers.CharField(source='driver_status', read_only=True)
    availableActions = serializers.SerializerMethodField()
    driverReport = serializers.SerializerMethodField()
    managerReport = serializers.SerializerMethodField()
    needsDriverReport = serializers.SerializerMethodField()
    needsManagerReport = serializers.SerializerMethodField()

    class Meta:
        model = Mission
        fields = [
            'id',
            'title',
            'driverId',
            'driverName',
            'vehicleId',
            'vehicleModel',
            'passengerIds',
            'passengerNames',
            'vehicleType',
            'missionType',
            'scheduleType',
            'isSpecial',
            'origin',
            'destination',
            'pickupPoints',
            'dropoffPoints',
            'originPoints',
            'destinationPoints',
            'tripDirection',
            'hasFreight',
            'freightDescription',
            'waitMinutes',
            'peopleCount',
            'startDate',
            'endDate',
            'firstCost',
            'status',
            'driverStatus',
            'availableActions',
            'driverReport',
            'managerReport',
            'needsDriverReport',
            'needsManagerReport',
            'notes',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_passengerNames(self, obj):
        return [passenger.get_full_name() or passenger.username for passenger in obj.passengers.all()]

    def get_scheduleType(self, obj):
        return 'periodic' if obj.mission_type == MissionType.PERIODIC else 'fixed'

    def validate(self, attrs):
        schedule_type = self.initial_data.get('scheduleType')
        if schedule_type == 'fixed':
            attrs['mission_type'] = MissionType.SINGLE
        elif schedule_type == 'periodic':
            attrs['mission_type'] = MissionType.PERIODIC

        self._validate_route_fields(attrs)
        self._validate_common_fields(attrs)
        self._validate_vehicle_driver_link(attrs)
        return attrs

    def _save_passengers(self, instance, validated_data):
        passengers = validated_data.pop('passengers', None)
        instance = (
            super().create(validated_data)
            if self.instance is None
            else super().update(instance, validated_data)
        )
        if passengers is not None:
            instance.passengers.set(passengers)
        return instance

    def create(self, validated_data):
        return self._save_passengers(None, validated_data)

    def update(self, instance, validated_data):
        return self._save_passengers(instance, validated_data)

    def get_availableActions(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return []
        if not has_driver_profile(request.user):
            return []
        if obj.driver_id != request.user.driver_profile.id:
            return []
        return obj.available_driver_actions

    def _get_report(self, obj, report_type):
        reports = getattr(obj, '_prefetched_objects_cache', {}).get('completion_reports')
        if reports is not None:
            return next((report for report in reports if report.report_type == report_type), None)
        return obj.completion_reports.filter(report_type=report_type).first()

    def get_driverReport(self, obj):
        report = self._get_report(obj, MissionCompletionReportType.DRIVER)
        return MissionCompletionReportSerializer(report).data if report else None

    def get_managerReport(self, obj):
        report = self._get_report(obj, MissionCompletionReportType.MANAGER)
        return MissionCompletionReportSerializer(report).data if report else None

    def get_needsDriverReport(self, obj):
        return obj.status in {MissionStatus.ACTIVE, MissionStatus.PLANNED} and not self._get_report(
            obj,
            MissionCompletionReportType.DRIVER,
        )

    def get_needsManagerReport(self, obj):
        return bool(
            self._get_report(obj, MissionCompletionReportType.DRIVER)
            and not self._get_report(obj, MissionCompletionReportType.MANAGER)
        )


class MissionCompletionReportSerializer(serializers.ModelSerializer):
    reportType = serializers.CharField(source='report_type')
    startKilometers = serializers.IntegerField(source='start_kilometers', allow_null=True)
    endKilometers = serializers.IntegerField(source='end_kilometers', allow_null=True)
    submittedById = serializers.IntegerField(source='submitted_by_id', read_only=True)
    submittedByName = serializers.SerializerMethodField()

    class Meta:
        model = MissionCompletionReport
        fields = [
            'id',
            'reportType',
            'action',
            'startKilometers',
            'endKilometers',
            'note',
            'submittedById',
            'submittedByName',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_submittedByName(self, obj):
        if not obj.submitted_by:
            return ''
        return obj.submitted_by.get_full_name() or obj.submitted_by.username


class MissionCompletionReportSubmitSerializer(serializers.Serializer):
    startKilometers = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    endKilometers = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    note = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)

    def validate(self, attrs):
        action = self.context.get('action')
        start = attrs.get('startKilometers')
        end = attrs.get('endKilometers')

        if action == MissionCompletionReportAction.COMPLETED:
            errors = {}
            if start is None:
                errors['startKilometers'] = 'Start kilometers is required.'
            if end is None:
                errors['endKilometers'] = 'End kilometers is required.'
            if start is not None and end is not None and end < start:
                errors['endKilometers'] = 'End kilometers cannot be less than start kilometers.'
            if errors:
                raise serializers.ValidationError(errors)

        return attrs


class MissionManagerReportSubmitSerializer(serializers.Serializer):
    note = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)


class MissionRequestSerializer(MissionRouteMixin, serializers.ModelSerializer):
    requesterId = serializers.IntegerField(source='requested_by_id', read_only=True)
    requesterName = serializers.SerializerMethodField()
    reviewedById = serializers.IntegerField(source='reviewed_by_id', read_only=True)
    reviewedByName = serializers.SerializerMethodField()
    missionId = serializers.IntegerField(source='converted_mission_id', read_only=True)
    vehicleId = serializers.PrimaryKeyRelatedField(
        source='vehicle',
        queryset=Vehicle.objects.all(),
        required=False,
        allow_null=True,
    )
    vehicleModel = serializers.CharField(source='vehicle.model', read_only=True)
    suggestedDriverId = serializers.PrimaryKeyRelatedField(
        source='suggested_driver',
        queryset=Driver.objects.all(),
        required=False,
        allow_null=True,
    )
    suggestedDriverName = serializers.CharField(source='suggested_driver.name', read_only=True)
    passengerIds = serializers.PrimaryKeyRelatedField(
        source='passengers',
        queryset=User.objects.all(),
        many=True,
        required=False,
    )
    passengerNames = serializers.SerializerMethodField()
    vehicleType = serializers.ChoiceField(source='vehicle_type', choices=MissionVehicleType.choices)
    missionType = serializers.ChoiceField(source='mission_type', choices=MissionType.choices, required=False)
    scheduleType = serializers.SerializerMethodField()
    isSpecial = serializers.BooleanField(source='is_special', required=False)
    pickupPoints = StopListField(source='pickup_points', required=False)
    dropoffPoints = StopListField(source='dropoff_points', required=False)
    originPoints = RoutePointSerializer(source='origin_points', many=True, required=False)
    destinationPoints = RoutePointSerializer(
        source='destination_points',
        many=True,
        required=False,
    )
    tripDirection = serializers.ChoiceField(
        source='direction',
        choices=MissionDirection.choices,
        required=False,
    )
    hasFreight = serializers.BooleanField(source='has_freight', required=False)
    freightDescription = serializers.CharField(
        source='freight_description',
        required=False,
        allow_blank=True,
    )
    waitMinutes = serializers.IntegerField(source='driver_wait_minutes', min_value=0, required=False)
    peopleCount = serializers.IntegerField(source='people_count', min_value=1)
    startDate = serializers.DateField(source='start_date')
    endDate = serializers.DateField(source='end_date', required=False, allow_null=True)
    firstCost = serializers.IntegerField(source='first_cost', min_value=0, required=False)
    missionFirstCost = serializers.IntegerField(source='converted_mission.first_cost', read_only=True)
    adminNote = serializers.CharField(source='admin_note', required=False, allow_blank=True)

    class Meta:
        model = MissionRequest
        fields = [
            'id',
            'requesterId',
            'requesterName',
            'reviewedById',
            'reviewedByName',
            'missionId',
            'title',
            'vehicleId',
            'vehicleModel',
            'suggestedDriverId',
            'suggestedDriverName',
            'passengerIds',
            'passengerNames',
            'vehicleType',
            'missionType',
            'scheduleType',
            'isSpecial',
            'origin',
            'destination',
            'pickupPoints',
            'dropoffPoints',
            'originPoints',
            'destinationPoints',
            'tripDirection',
            'hasFreight',
            'freightDescription',
            'waitMinutes',
            'peopleCount',
            'startDate',
            'endDate',
            'firstCost',
            'missionFirstCost',
            'status',
            'notes',
            'adminNote',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'requesterId',
            'requesterName',
            'reviewedById',
            'reviewedByName',
            'missionId',
            'status',
            'created_at',
            'updated_at',
        ]

    def get_requesterName(self, obj):
        return obj.requested_by.get_full_name() or obj.requested_by.username

    def get_reviewedByName(self, obj):
        if not obj.reviewed_by:
            return ''
        return obj.reviewed_by.get_full_name() or obj.reviewed_by.username

    def get_passengerNames(self, obj):
        return [passenger.get_full_name() or passenger.username for passenger in obj.passengers.all()]

    def get_scheduleType(self, obj):
        return 'periodic' if obj.mission_type == MissionType.PERIODIC else 'fixed'

    def validate(self, attrs):
        schedule_type = self.initial_data.get('scheduleType')
        if schedule_type == 'fixed':
            attrs['mission_type'] = MissionType.SINGLE
        elif schedule_type == 'periodic':
            attrs['mission_type'] = MissionType.PERIODIC

        self._validate_route_fields(attrs)
        self._validate_common_fields(attrs)

        suggested_driver = attrs.get(
            'suggested_driver',
            getattr(self.instance, 'suggested_driver', None),
        )
        vehicle = attrs.get('vehicle', getattr(self.instance, 'vehicle', None))
        if suggested_driver and vehicle:
            linked = (
                vehicle.assigned_driver_id == suggested_driver.id
                or vehicle.drivers.filter(id=suggested_driver.id).exists()
            )
            if not linked:
                raise serializers.ValidationError(
                    {'vehicleId': 'Selected vehicle is not assigned to the suggested driver.'}
                )

        return attrs

    def _save_passengers(self, instance, validated_data):
        passengers = validated_data.pop('passengers', None)
        instance = (
            super().create(validated_data)
            if self.instance is None
            else super().update(instance, validated_data)
        )
        if passengers is not None:
            instance.passengers.set(passengers)
        return instance

    def create(self, validated_data):
        return self._save_passengers(None, validated_data)

    def update(self, instance, validated_data):
        return self._save_passengers(instance, validated_data)


class MissionRequestDecisionSerializer(serializers.Serializer):
    adminNote = serializers.CharField(required=False, allow_blank=True)
    firstCost = serializers.IntegerField(source='first_cost', min_value=0, required=False)
    driverId = serializers.PrimaryKeyRelatedField(
        source='driver',
        queryset=Driver.objects.all(),
        required=False,
        allow_null=True,
    )
    vehicleId = serializers.PrimaryKeyRelatedField(
        source='vehicle',
        queryset=Vehicle.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs):
        request_obj = self.context.get('request_obj')
        if request_obj and request_obj.status != MissionRequestStatus.PENDING:
            raise serializers.ValidationError('Only pending requests can be updated.')

        driver = attrs.get('driver')
        vehicle = attrs.get('vehicle')
        if driver and vehicle:
            linked = vehicle.assigned_driver_id == driver.id or vehicle.drivers.filter(id=driver.id).exists()
            if not linked:
                raise serializers.ValidationError(
                    {'vehicleId': 'Selected vehicle is not assigned to selected driver.'}
                )
        return attrs


class DriverMissionReportSummarySerializer(serializers.Serializer):
    total = serializers.IntegerField()
    pending = serializers.IntegerField()
    accepted = serializers.IntegerField()
    done = serializers.IntegerField()
    rejected = serializers.IntegerField()


class DriverMissionReportResponseSerializer(serializers.Serializer):
    summary = DriverMissionReportSummarySerializer()
    missions = MissionSerializer(many=True)
