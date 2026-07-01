from rest_framework import serializers

from users.models import Driver
from missions.models import Mission, MissionStatus, MissionType, MissionVehicleType

from .models import (
    AUTOMATIC_OFFENSE_TYPES,
    Offense,
    OffenseSeverity,
    OffenseSource,
    OffenseType,
    MissionViolationReport,
    MissionViolationStatus,
)

class OffenseSerializer(serializers.ModelSerializer):
    driverId = serializers.PrimaryKeyRelatedField(
        source='driver',
        queryset=Driver.objects.all(),
        required=False,
        allow_null=True,
    )
    missionId = serializers.PrimaryKeyRelatedField(
        source='mission',
        queryset=Mission.objects.all(),
        required=False,
        allow_null=True,
    )
    driverName = serializers.CharField(source='driver.name', read_only=True)
    missionTitle = serializers.CharField(source='mission.title', read_only=True)
    vehicleId = serializers.IntegerField(source='vehicle_id', read_only=True)
    vehicleModel = serializers.CharField(source='vehicle.model', read_only=True)
    offenseType = serializers.ChoiceField(
        source='offense_type',
        choices=OffenseType.choices,
    )
    source = serializers.ChoiceField(
        choices=OffenseSource.choices,
        required=False,
    )
    offenseTime = serializers.DateTimeField(source='offense_time', required=False)
    registeredById = serializers.IntegerField(source='registered_by_id', read_only=True)
    registeredByName = serializers.CharField(source='registered_by.username', read_only=True)

    class Meta:
        model = Offense
        fields = [
            'id',
            'driverId',
            'driverName',
            'missionId',
            'missionTitle',
            'vehicleId',
            'vehicleModel',
            'offenseType',
            'source',
            'severity',
            'distance_km',
            'latitude',
            'longitude',
            'offenseTime',
            'description',
            'registeredById',
            'registeredByName',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']

    def validate(self, attrs):
        source = attrs.get('source', getattr(self.instance, 'source', OffenseSource.STAFF))
        offense_type = attrs.get('offense_type', getattr(self.instance, 'offense_type', OffenseType.OTHER))
        if source == OffenseSource.AUTOMATIC and offense_type not in AUTOMATIC_OFFENSE_TYPES:
            raise serializers.ValidationError(
                {'offenseType': 'Automatic offenses must be overspeed, harsh_driving, or dangerous_cornering.'}
            )
        return attrs


class MissionViolationReportSerializer(serializers.ModelSerializer):
    missionId = serializers.PrimaryKeyRelatedField(
        source='mission',
        queryset=Mission.objects.select_related('driver', 'vehicle').prefetch_related('passengers'),
        required=True,
    )
    missionTitle = serializers.CharField(source='mission.title', read_only=True)
    driverId = serializers.IntegerField(source='driver_id', read_only=True)
    driverName = serializers.CharField(source='driver.name', read_only=True)
    vehicleId = serializers.IntegerField(source='vehicle_id', read_only=True)
    vehicleModel = serializers.CharField(source='vehicle.model', read_only=True)
    reportedById = serializers.IntegerField(source='reported_by_id', read_only=True)
    reportedByName = serializers.SerializerMethodField()
    violationType = serializers.ChoiceField(source='offense_type', choices=OffenseType.choices)
    occurredAt = serializers.DateTimeField(source='occurred_at', required=False)
    reviewedById = serializers.IntegerField(source='reviewed_by_id', read_only=True)
    reviewedByName = serializers.SerializerMethodField()
    reviewedAt = serializers.DateTimeField(source='reviewed_at', read_only=True)
    reviewNote = serializers.CharField(source='review_note', read_only=True)
    acceptedOffenseId = serializers.IntegerField(source='accepted_offense_id', read_only=True)

    class Meta:
        model = MissionViolationReport
        fields = [
            'id',
            'missionId',
            'missionTitle',
            'driverId',
            'driverName',
            'vehicleId',
            'vehicleModel',
            'reportedById',
            'reportedByName',
            'violationType',
            'severity',
            'occurredAt',
            'description',
            'status',
            'reviewedById',
            'reviewedByName',
            'reviewedAt',
            'reviewNote',
            'acceptedOffenseId',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'missionTitle',
            'driverId',
            'driverName',
            'vehicleId',
            'vehicleModel',
            'reportedById',
            'reportedByName',
            'status',
            'reviewedById',
            'reviewedByName',
            'reviewedAt',
            'reviewNote',
            'acceptedOffenseId',
            'created_at',
            'updated_at',
        ]

    def get_reportedByName(self, obj):
        return obj.reported_by.get_full_name() or obj.reported_by.username

    def get_reviewedByName(self, obj):
        if not obj.reviewed_by:
            return ''
        return obj.reviewed_by.get_full_name() or obj.reviewed_by.username

    def validate(self, attrs):
        request = self.context.get('request')
        mission = attrs.get('mission', getattr(self.instance, 'mission', None))
        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError('Authentication is required.')
        if not mission:
            return attrs
        if mission.status not in {MissionStatus.DONE, MissionStatus.CANCELED}:
            raise serializers.ValidationError(
                {'missionId': 'Violation reports can only be submitted after mission end.'}
            )
        user = request.user
        is_passenger = mission.passengers.filter(pk=user.pk).exists()
        try:
            source_request = mission.source_request
        except Mission.source_request.RelatedObjectDoesNotExist:
            source_request = None
        requester = getattr(source_request, 'requested_by', None)
        is_requester = bool(requester and requester.pk == user.pk)
        if not (is_passenger or is_requester):
            raise serializers.ValidationError(
                {'missionId': 'Only mission passengers or the requester can report violations.'}
            )
        return attrs

    def create(self, validated_data):
        mission = validated_data['mission']
        return MissionViolationReport.objects.create(
            **validated_data,
            driver=mission.driver,
            vehicle=mission.vehicle,
            reported_by=self.context['request'].user,
            status=MissionViolationStatus.PENDING,
        )


class MissionViolationReviewSerializer(serializers.Serializer):
    reviewNote = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)


class ReportFilterSerializer(serializers.Serializer):
    date_from = serializers.DateTimeField(required=False)
    date_to = serializers.DateTimeField(required=False)
    driverId = serializers.IntegerField(required=False)
    vehicleId = serializers.IntegerField(required=False)
    missionId = serializers.IntegerField(required=False)
    offenseType = serializers.ChoiceField(
        choices=OffenseType.choices,
        required=False,
    )
    source = serializers.ChoiceField(
        choices=OffenseSource.choices,
        required=False,
    )
    severity = serializers.ChoiceField(
        choices=OffenseSeverity.choices,
        required=False,
    )
    lat_min = serializers.FloatField(required=False, min_value=-90, max_value=90)
    lat_max = serializers.FloatField(required=False, min_value=-90, max_value=90)
    lng_min = serializers.FloatField(required=False, min_value=-180, max_value=180)
    lng_max = serializers.FloatField(required=False, min_value=-180, max_value=180)

    def validate(self, attrs):
        date_from = attrs.get('date_from')
        date_to = attrs.get('date_to')
        lat_min = attrs.get('lat_min')
        lat_max = attrs.get('lat_max')
        lng_min = attrs.get('lng_min')
        lng_max = attrs.get('lng_max')

        if date_from and date_to and date_to < date_from:
            raise serializers.ValidationError(
                {'date_to': 'date_to cannot be earlier than date_from.'}
            )
        if lat_min is not None and lat_max is not None and lat_max < lat_min:
            raise serializers.ValidationError(
                {'lat_max': 'lat_max cannot be smaller than lat_min.'}
            )
        if lng_min is not None and lng_max is not None and lng_max < lng_min:
            raise serializers.ValidationError(
                {'lng_max': 'lng_max cannot be smaller than lng_min.'}
            )
        return attrs


class OperationalReportSeveritySerializer(serializers.Serializer):
    low = serializers.IntegerField()
    medium = serializers.IntegerField()
    high = serializers.IntegerField()
    critical = serializers.IntegerField()


class OperationalReportSourceSerializer(serializers.Serializer):
    automatic = serializers.IntegerField()
    inspection = serializers.IntegerField()
    staff = serializers.IntegerField()


class OperationalReportSummarySerializer(serializers.Serializer):
    totalMissions = serializers.IntegerField()
    totalOffenses = serializers.IntegerField()
    totalDistanceKm = serializers.DecimalField(max_digits=12, decimal_places=2)
    uniqueDrivers = serializers.IntegerField()
    severity = OperationalReportSeveritySerializer()
    sources = OperationalReportSourceSerializer()


class OperationalReportTopDriverSerializer(serializers.Serializer):
    driver_id = serializers.IntegerField()
    driver__name = serializers.CharField()
    offense_count = serializers.IntegerField()
    total_distance = serializers.DecimalField(max_digits=12, decimal_places=2)


class OperationalReportMissionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    driver_id = serializers.IntegerField(allow_null=True)
    driver__name = serializers.CharField(allow_blank=True, allow_null=True)
    vehicle_type = serializers.CharField()
    mission_type = serializers.CharField()
    destination = serializers.CharField()
    start_date = serializers.DateField()
    end_date = serializers.DateField(allow_null=True)
    status = serializers.CharField()
    offense_count = serializers.IntegerField()
    offense_distance = serializers.DecimalField(max_digits=12, decimal_places=2)


class OperationalReportResponseSerializer(serializers.Serializer):
    summary = OperationalReportSummarySerializer()
    topDrivers = OperationalReportTopDriverSerializer(many=True)
    missions = OperationalReportMissionSerializer(many=True)
    offenses = OffenseSerializer(many=True)


class MissionPerformanceFilterSerializer(ReportFilterSerializer):
    missionStatus = serializers.ChoiceField(
        choices=MissionStatus.choices,
        required=False,
    )
    missionType = serializers.ChoiceField(
        choices=MissionType.choices,
        required=False,
    )
    vehicleType = serializers.ChoiceField(
        choices=MissionVehicleType.choices,
        required=False,
    )
    outcome = serializers.ChoiceField(
        choices=[
            ('planned', 'Planned'),
            ('in_progress', 'In progress'),
            ('successful', 'Successful'),
            ('failed', 'Failed'),
        ],
        required=False,
    )
    distance_km_min = serializers.FloatField(required=False, min_value=0)
    distance_km_max = serializers.FloatField(required=False, min_value=0)
    duration_min_minutes = serializers.IntegerField(required=False, min_value=0)
    duration_max_minutes = serializers.IntegerField(required=False, min_value=0)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        distance_km_min = attrs.get('distance_km_min')
        distance_km_max = attrs.get('distance_km_max')
        duration_min_minutes = attrs.get('duration_min_minutes')
        duration_max_minutes = attrs.get('duration_max_minutes')

        if (
            distance_km_min is not None
            and distance_km_max is not None
            and distance_km_max < distance_km_min
        ):
            raise serializers.ValidationError(
                {'distance_km_max': 'distance_km_max cannot be smaller than distance_km_min.'}
            )
        if (
            duration_min_minutes is not None
            and duration_max_minutes is not None
            and duration_max_minutes < duration_min_minutes
        ):
            raise serializers.ValidationError(
                {'duration_max_minutes': 'duration_max_minutes cannot be smaller than duration_min_minutes.'}
            )
        return attrs
