from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from django_filters import rest_framework as django_filters
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from missions.models import Mission
from users.permissions import HasMappedPermissions

from .models import MissionViolationReport, MissionViolationStatus, Offense, OffenseSource
from .serializers import (
    MissionViolationReportSerializer,
    MissionViolationReviewSerializer,
    OffenseSerializer,
    OperationalReportResponseSerializer,
    ReportFilterSerializer,
)


class SearchQueryFilter(filters.SearchFilter):
    def get_search_terms(self, request):
        value = (
            request.query_params.get(self.search_param)
            or request.query_params.get('searchQuery')
            or ''
        )
        value = str(value).replace('\x00', '').replace(',', ' ')
        return value.split()


def apply_report_filters(offense_queryset, filters_data):
    queryset = offense_queryset
    date_from = filters_data.get('date_from')
    date_to = filters_data.get('date_to')
    driver_id = filters_data.get('driverId')
    vehicle_id = filters_data.get('vehicleId')
    mission_id = filters_data.get('missionId')
    offense_type = filters_data.get('offenseType')
    source = filters_data.get('source')
    severity = filters_data.get('severity')
    lat_min = filters_data.get('lat_min')
    lat_max = filters_data.get('lat_max')
    lng_min = filters_data.get('lng_min')
    lng_max = filters_data.get('lng_max')

    if date_from:
        queryset = queryset.filter(offense_time__gte=date_from)
    if date_to:
        queryset = queryset.filter(offense_time__lte=date_to)
    if driver_id:
        queryset = queryset.filter(driver_id=driver_id)
    if vehicle_id:
        queryset = queryset.filter(vehicle_id=vehicle_id)
    if mission_id:
        queryset = queryset.filter(mission_id=mission_id)
    if offense_type:
        queryset = queryset.filter(offense_type=offense_type)
    if source:
        queryset = queryset.filter(source=source)
    if severity:
        queryset = queryset.filter(severity=severity)
    if lat_min is not None:
        queryset = queryset.filter(latitude__gte=lat_min)
    if lat_max is not None:
        queryset = queryset.filter(latitude__lte=lat_max)
    if lng_min is not None:
        queryset = queryset.filter(longitude__gte=lng_min)
    if lng_max is not None:
        queryset = queryset.filter(longitude__lte=lng_max)

    return queryset


def get_filtered_missions(filters_data):
    queryset = Mission.objects.select_related('driver').all()
    date_from = filters_data.get('date_from')
    date_to = filters_data.get('date_to')
    driver_id = filters_data.get('driverId')
    vehicle_id = filters_data.get('vehicleId')
    mission_id = filters_data.get('missionId')

    if date_from:
        queryset = queryset.filter(start_date__gte=date_from.date())
    if date_to:
        queryset = queryset.filter(start_date__lte=date_to.date())
    if driver_id:
        queryset = queryset.filter(driver_id=driver_id)
    if vehicle_id:
        queryset = queryset.filter(vehicle_id=vehicle_id)
    if mission_id:
        queryset = queryset.filter(id=mission_id)

    return queryset


class OffenseFilter(django_filters.FilterSet):
    driverId = django_filters.NumberFilter(field_name='driver_id')
    missionId = django_filters.NumberFilter(field_name='mission_id')
    offenseType = django_filters.CharFilter(field_name='offense_type')
    source = django_filters.CharFilter(field_name='source')
    date_from = django_filters.DateTimeFilter(field_name='offense_time', lookup_expr='gte')
    date_to = django_filters.DateTimeFilter(field_name='offense_time', lookup_expr='lte')

    class Meta:
        model = Offense
        fields = ['driverId', 'missionId', 'offenseType', 'source', 'severity', 'date_from', 'date_to']


class OffenseViewSet(viewsets.ModelViewSet):
    queryset = Offense.objects.none()
    serializer_class = OffenseSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'reports.operational.view',
        'POST': 'reports.operational.view',
        'PUT': 'reports.operational.view',
        'PATCH': 'reports.operational.view',
        'DELETE': 'reports.operational.view',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = OffenseFilter
    search_fields = ['driver__name', 'mission__title', 'description', 'source']
    ordering_fields = ['id', 'offense_time', 'distance_km', 'severity', 'source']
    ordering = ['-offense_time', '-id']

    def perform_create(self, serializer):
        serializer.save(registered_by=self.request.user)


class MissionViolationReportFilter(django_filters.FilterSet):
    missionId = django_filters.NumberFilter(field_name='mission_id')
    driverId = django_filters.NumberFilter(field_name='driver_id')
    violationType = django_filters.CharFilter(field_name='offense_type')
    occurred_from = django_filters.DateTimeFilter(field_name='occurred_at', lookup_expr='gte')
    occurred_to = django_filters.DateTimeFilter(field_name='occurred_at', lookup_expr='lte')

    class Meta:
        model = MissionViolationReport
        fields = ['missionId', 'driverId', 'violationType', 'severity', 'status', 'occurred_from', 'occurred_to']


class MissionViolationReportViewSet(viewsets.ModelViewSet):
    queryset = MissionViolationReport.objects.none()
    serializer_class = MissionViolationReportSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'head', 'options']
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = MissionViolationReportFilter
    search_fields = ['mission__title', 'driver__name', 'description', 'reported_by__username']
    ordering_fields = ['id', 'created_at', 'occurred_at', 'status', 'severity']
    ordering = ['-created_at', '-id']

    def get_queryset(self):
        queryset = MissionViolationReport.objects.select_related(
            'mission',
            'driver',
            'driver__user',
            'vehicle',
            'reported_by',
            'reviewed_by',
            'accepted_offense',
        )
        user = self.request.user
        if user.is_superuser:
            return queryset

        own_queryset = queryset.filter(reported_by=user)
        if not user.has_permission_code('reports.operational.view'):
            return own_queryset

        visible_ids = user.get_subordinate_ids(include_self=True)
        review_queryset = queryset.none()
        if visible_ids:
            review_queryset = queryset.filter(
                Q(driver__user_id__in=visible_ids)
                | Q(driver__created_by_id__in=visible_ids)
            )
        return (own_queryset | review_queryset).distinct()

    def _get_reviewable_report(self):
        report = self.get_object()
        user = self.request.user
        if user.is_superuser:
            return report
        if not user.has_permission_code('reports.operational.view'):
            raise PermissionDenied('You do not have permission to review mission violation reports.')
        driver_user = getattr(report.driver, 'user', None)
        if driver_user and user.can_access_user(driver_user):
            return report
        if report.driver and report.driver.created_by_id in user.get_subordinate_ids(include_self=True):
            return report
        raise PermissionDenied('You cannot review this mission violation report.')

    @extend_schema(
        tags=['reports'],
        request=MissionViolationReviewSerializer,
        responses={200: MissionViolationReportSerializer},
    )
    @action(detail=True, methods=['post'])
    def approve(self, request, *args, **kwargs):
        report = self._get_reviewable_report()
        if report.status != MissionViolationStatus.PENDING:
            return Response(
                {'message': 'Only pending violation reports can be approved.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MissionViolationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            offense = Offense.objects.create(
                driver=report.driver,
                mission=report.mission,
                vehicle=report.vehicle,
                offense_type=report.offense_type,
                source=OffenseSource.STAFF,
                severity=report.severity,
                offense_time=report.occurred_at,
                description=report.description,
                registered_by=request.user,
            )
            report.status = MissionViolationStatus.ACCEPTED
            report.reviewed_by = request.user
            report.review_note = serializer.validated_data.get('reviewNote', '')
            report.reviewed_at = timezone.now()
            report.accepted_offense = offense
            report.save(
                update_fields=[
                    'status',
                    'reviewed_by',
                    'review_note',
                    'reviewed_at',
                    'accepted_offense',
                    'updated_at',
                ]
            )

        return Response(self.get_serializer(report).data)

    @extend_schema(
        tags=['reports'],
        request=MissionViolationReviewSerializer,
        responses={200: MissionViolationReportSerializer},
    )
    @action(detail=True, methods=['post'])
    def reject(self, request, *args, **kwargs):
        report = self._get_reviewable_report()
        if report.status != MissionViolationStatus.PENDING:
            return Response(
                {'message': 'Only pending violation reports can be rejected.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MissionViolationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        report.status = MissionViolationStatus.REJECTED
        report.reviewed_by = request.user
        report.review_note = serializer.validated_data.get('reviewNote', '')
        report.reviewed_at = timezone.now()
        report.save(update_fields=['status', 'reviewed_by', 'review_note', 'reviewed_at', 'updated_at'])
        return Response(self.get_serializer(report).data)


class OperationalReportAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'GET': 'reports.operational.view'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(
        tags=['reports'],
        parameters=[ReportFilterSerializer],
        responses={200: OperationalReportResponseSerializer},
    )
    def get(self, request):
        filter_serializer = ReportFilterSerializer(data=request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        filters_data = filter_serializer.validated_data

        offense_queryset = apply_report_filters(
            Offense.objects.select_related('driver', 'mission'),
            filters_data,
        )
        mission_queryset = get_filtered_missions(filters_data)

        total_offenses = offense_queryset.count()
        total_missions = mission_queryset.count()
        total_distance = offense_queryset.aggregate(
            total=Coalesce(Sum('distance_km'), Decimal('0'))
        ).get('total') or Decimal('0')
        unique_drivers = offense_queryset.exclude(driver_id__isnull=True).values('driver_id').distinct().count()

        severity_counts = {
            item['severity']: item['count']
            for item in offense_queryset.values('severity').annotate(count=Count('id'))
        }
        source_counts = {
            item['source']: item['count']
            for item in offense_queryset.values('source').annotate(count=Count('id'))
        }
        top_drivers = list(
            offense_queryset.values('driver_id', 'driver__name')
            .exclude(driver_id__isnull=True)
            .annotate(
                offense_count=Count('id'),
                total_distance=Coalesce(Sum('distance_km'), Decimal('0')),
            )
            .order_by('-offense_count', '-total_distance')[:10]
        )

        mission_summary = list(
            mission_queryset.values(
                'id',
                'title',
                'driver_id',
                'driver__name',
                'vehicle_type',
                'mission_type',
                'destination',
                'start_date',
                'end_date',
                'status',
            )
            .annotate(
                offense_count=Count('offenses'),
                offense_distance=Coalesce(Sum('offenses__distance_km'), Decimal('0')),
            )
            .order_by('-start_date', '-id')
        )

        return Response(
            {
                'summary': {
                    'totalMissions': total_missions,
                    'totalOffenses': total_offenses,
                    'totalDistanceKm': total_distance,
                    'uniqueDrivers': unique_drivers,
                    'severity': {
                        'low': severity_counts.get('low', 0),
                        'medium': severity_counts.get('medium', 0),
                        'high': severity_counts.get('high', 0),
                        'critical': severity_counts.get('critical', 0),
                    },
                    'sources': {
                        'automatic': source_counts.get('automatic', 0),
                        'inspection': source_counts.get('inspection', 0),
                        'staff': source_counts.get('staff', 0),
                    },
                },
                'topDrivers': top_drivers,
                'missions': mission_summary,
                'offenses': OffenseSerializer(offense_queryset[:500], many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class OperationalReportExportXlsxAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'GET': 'reports.operational.view'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(
        tags=['reports'],
        parameters=[ReportFilterSerializer],
        responses={
            200: OpenApiResponse(
                response=OpenApiTypes.BINARY,
                description='Operational report in XLSX format.',
            )
        },
    )
    def get(self, request):
        filter_serializer = ReportFilterSerializer(data=request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        filters_data = filter_serializer.validated_data

        offense_queryset = apply_report_filters(
            Offense.objects.select_related('driver', 'mission', 'registered_by'),
            filters_data,
        )
        mission_queryset = get_filtered_missions(filters_data)

        total_offenses = offense_queryset.count()
        total_missions = mission_queryset.count()
        total_distance = offense_queryset.aggregate(
            total=Coalesce(Sum('distance_km'), Decimal('0'))
        ).get('total') or Decimal('0')

        top_drivers = list(
            offense_queryset.values('driver_id', 'driver__name')
            .exclude(driver_id__isnull=True)
            .annotate(
                offense_count=Count('id'),
                total_distance=Coalesce(Sum('distance_km'), Decimal('0')),
            )
            .order_by('-offense_count', '-total_distance')[:10]
        )

        user = request.user
        violation_qs = MissionViolationReport.objects.select_related('mission', 'driver', 'reported_by').filter(status=MissionViolationStatus.PENDING)
        if not user.is_superuser:
            own_qs = violation_qs.filter(reported_by=user)
            visible_ids = user.get_subordinate_ids(include_self=True)
            review_qs = violation_qs.none()
            if visible_ids:
                review_qs = violation_qs.filter(
                    Q(driver__user_id__in=visible_ids) | Q(driver__created_by_id__in=visible_ids)
                )
            violation_qs = (own_qs | review_qs).distinct()

        from openpyxl import Workbook

        workbook = Workbook()
        
        # Sheet 1: Summary
        summary_sheet = workbook.active
        summary_sheet.title = 'خلاصه وضعیت'
        summary_sheet.append(['شاخص', 'مقدار'])
        summary_sheet.append(['کل ماموریت ها', total_missions])
        summary_sheet.append(['کل تخلفات', total_offenses])
        summary_sheet.append(['مسافت تخلف (کیلومتر)', float(total_distance)])

        # Sheet 2: Top Drivers
        top_drivers_sheet = workbook.create_sheet('رانندگان پرریسک')
        top_drivers_sheet.append(['راننده', 'تعداد تخلف', 'مسافت کل تخلف (کیلومتر)'])
        for driver in top_drivers:
            top_drivers_sheet.append([
                driver['driver__name'],
                driver['offense_count'],
                float(driver['total_distance'])
            ])

        # Sheet 3: Missions
        mission_sheet = workbook.create_sheet('ماموریت ها')
        mission_sheet.append([
            'شناسه', 'عنوان', 'راننده', 'نوع وسیله نقلیه', 'نوع ماموریت', 
            'ویژه', 'مقصد', 'تاریخ شروع', 'تاریخ پایان', 'وضعیت'
        ])
        for mission in mission_queryset:
            mission_sheet.append([
                mission.id,
                mission.title,
                mission.driver.name if mission.driver else '',
                mission.vehicle_type,
                mission.mission_type,
                'بله' if mission.is_special else 'خیر',
                mission.destination,
                mission.start_date.strftime('%Y-%m-%d') if mission.start_date else '',
                mission.end_date.strftime('%Y-%m-%d') if mission.end_date else '',
                mission.status,
            ])

        # Sheet 4: Pending Violations
        violations_sheet = workbook.create_sheet('تخلفات در انتظار بررسی')
        violations_sheet.append([
            'شناسه', 'گزارش‌دهنده', 'راننده', 'ماموریت', 'نوع تخلف', 
            'شدت', 'زمان وقوع', 'شرح'
        ])
        for violation in violation_qs:
            violations_sheet.append([
                violation.id,
                violation.reported_by.username if violation.reported_by else '',
                violation.driver.name if violation.driver else '',
                violation.mission.title if violation.mission else '',
                violation.offense_type,
                violation.severity,
                violation.occurred_at.strftime('%Y-%m-%d %H:%M:%S') if violation.occurred_at else '',
                violation.description,
            ])

        # Sheet 5: Offenses
        offense_sheet = workbook.create_sheet('تخلفات ثبت شده')
        offense_sheet.append([
            'شناسه', 'راننده', 'ماموریت', 'نوع تخلف', 'شدت', 
            'منبع', 'مسافت (کیلومتر)', 'عرض جغرافیایی', 'طول جغرافیایی', 
            'زمان وقوع', 'ثبت‌کننده', 'شرح'
        ])
        for offense in offense_queryset:
            offense_sheet.append([
                offense.id,
                offense.driver.name if offense.driver else '',
                offense.mission.title if offense.mission else '',
                offense.offense_type,
                offense.severity,
                offense.source,
                float(offense.distance_km),
                float(offense.latitude) if offense.latitude is not None else '',
                float(offense.longitude) if offense.longitude is not None else '',
                offense.offense_time.strftime('%Y-%m-%d %H:%M:%S') if offense.offense_time else '',
                offense.registered_by.username if offense.registered_by else '',
                offense.description,
            ])

        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="operational_report.xlsx"'
        workbook.save(response)
        return response
