#  /missions/views
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django_filters import rest_framework as django_filters
from drf_spectacular.utils import extend_schema
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.http import HttpResponse

from users.access import can_review_mission_requests, has_driver_profile
from users.permissions import HasMappedPermissions

from .models import (
    Mission,
    MissionCompletionReport,
    MissionCompletionReportAction,
    MissionCompletionReportType,
    MissionRequest,
    MissionRequestStatus,
    MissionStatus,
    filter_driver_visible_missions,
)
from .notifications import (
    notify_mission_status_changed,
    notify_request_accepted,
    notify_request_created,
    notify_request_rejected,
)
from .serializers import (
    DriverMissionReportResponseSerializer,
    MissionManagerReportSubmitSerializer,
    MissionCompletionReportSubmitSerializer,
    MissionRequestDecisionSerializer,
    MissionRequestSerializer,
    MissionSerializer,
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


class MissionFilter(django_filters.FilterSet):
    driverId = django_filters.NumberFilter(field_name='driver_id')
    vehicleId = django_filters.NumberFilter(field_name='vehicle_id')
    vehicleType = django_filters.CharFilter(field_name='vehicle_type')
    missionType = django_filters.CharFilter(field_name='mission_type')
    tripDirection = django_filters.CharFilter(field_name='direction')
    isSpecial = django_filters.BooleanFilter(field_name='is_special')
    wait_min = django_filters.NumberFilter(field_name='driver_wait_minutes', lookup_expr='gte')
    wait_max = django_filters.NumberFilter(field_name='driver_wait_minutes', lookup_expr='lte')
    start_date_from = django_filters.DateFilter(field_name='start_date', lookup_expr='gte')
    start_date_to = django_filters.DateFilter(field_name='start_date', lookup_expr='lte')
    statusFilter = django_filters.CharFilter(field_name='status')

    class Meta:
        model = Mission
        fields = [
            'driverId',
            'vehicleId',
            'vehicleType',
            'missionType',
            'tripDirection',
            'status',
            'isSpecial',
            'wait_min',
            'wait_max',
            'start_date_from',
            'start_date_to',
            'statusFilter',
        ]


class MissionRequestFilter(django_filters.FilterSet):
    requesterId = django_filters.NumberFilter(field_name='requested_by_id')
    vehicleId = django_filters.NumberFilter(field_name='vehicle_id')
    suggestedDriverId = django_filters.NumberFilter(field_name='suggested_driver_id')
    vehicleType = django_filters.CharFilter(field_name='vehicle_type')
    missionType = django_filters.CharFilter(field_name='mission_type')
    tripDirection = django_filters.CharFilter(field_name='direction')
    isSpecial = django_filters.BooleanFilter(field_name='is_special')
    wait_min = django_filters.NumberFilter(field_name='driver_wait_minutes', lookup_expr='gte')
    wait_max = django_filters.NumberFilter(field_name='driver_wait_minutes', lookup_expr='lte')
    start_date_from = django_filters.DateFilter(field_name='start_date', lookup_expr='gte')
    start_date_to = django_filters.DateFilter(field_name='start_date', lookup_expr='lte')
    statusFilter = django_filters.CharFilter(field_name='status')

    class Meta:
        model = MissionRequest
        fields = [
            'requesterId',
            'vehicleId',
            'suggestedDriverId',
            'vehicleType',
            'missionType',
            'tripDirection',
            'status',
            'isSpecial',
            'wait_min',
            'wait_max',
            'start_date_from',
            'start_date_to',
            'statusFilter',
        ]


class MissionViewSet(viewsets.ModelViewSet):
    queryset = Mission.objects.none()
    serializer_class = MissionSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'missions.view',
        'POST': 'missions.create',
        'PUT': 'missions.update',
        'PATCH': 'missions.update',
        'DELETE': 'missions.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = MissionFilter
    search_fields = ['title', 'origin', 'destination', 'notes', 'driver__name', 'vehicle__model']
    ordering_fields = ['id', 'start_date', 'created_at', 'status', 'driver_wait_minutes']
    ordering = ['-start_date', '-id']

    def get_queryset(self):
        queryset = Mission.objects.select_related(
            'driver',
            'driver__user',
            'vehicle',
        ).prefetch_related('passengers', 'completion_reports')
        user = self.request.user

        if has_driver_profile(user):
            return filter_driver_visible_missions(
                queryset.filter(driver=user.driver_profile)
            )

        if user.is_superuser:
            return queryset

        visible_ids = user.get_subordinate_ids(include_self=True)
        if not visible_ids:
            return queryset.none()

        return queryset.filter(
            Q(driver__user_id__in=visible_ids)
            | Q(driver__created_by_id__in=visible_ids)
        ).distinct()

    @action(detail=False, methods=['get'])
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Missions"
        
        headers = [
            "شناسه",
            "عنوان",
            "راننده",
            "خودرو",
            "نوع خودرو",
            "نوع ماموریت",
            "ویژه",
            "مبدا",
            "مقصد",
            "زمان انتظار راننده (دقیقه)",
            "تعداد نفرات",
            "تاریخ شروع",
            "تاریخ پایان",
            "وضعیت",
        ]
        ws.append(headers)
        
        for mission in queryset:
            ws.append([
                mission.id,
                mission.title,
                mission.driver.name if mission.driver else "",
                f"{mission.vehicle.model} ({mission.vehicle.plate_number})" if mission.vehicle else "",
                mission.vehicle_type,
                mission.mission_type,
                "بله" if mission.is_special else "خیر",
                mission.origin,
                mission.destination,
                mission.driver_wait_minutes,
                mission.people_count,
                mission.start_date.strftime("%Y-%m-%d") if mission.start_date else "",
                mission.end_date.strftime("%Y-%m-%d") if mission.end_date else "",
                mission.status,
            ])
            
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="missions_export.xlsx"'
        wb.save(response)
        return response

    def _ensure_driver_actor(self, mission):
        user = self.request.user

        if not has_driver_profile(user):
            raise PermissionDenied('Only drivers can perform this action.')

        if mission.driver_id != user.driver_profile.id:
            raise PermissionDenied('You cannot modify this mission.')

    def _can_submit_manager_report(self, mission):
        user = self.request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if not user.has_permission_code('missions.update'):
            return False
        driver_user = getattr(mission.driver, 'user', None)
        return bool(driver_user and user.can_access_user(driver_user))

    def _upsert_completion_report(self, mission, report_type, action, submitted_by, payload):
        report, _ = MissionCompletionReport.objects.update_or_create(
            mission=mission,
            report_type=report_type,
            defaults={
                'submitted_by': submitted_by,
                'action': action,
                'start_kilometers': payload.get('startKilometers'),
                'end_kilometers': payload.get('endKilometers'),
                'note': payload.get('note', '').strip(),
            },
        )
        return report

    @extend_schema(
        tags=['missions'],
        request=None,
        responses={200: MissionSerializer},
    )
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def accept(self, request, *args, **kwargs):
        mission = self.get_object()
        self._ensure_driver_actor(mission)

        if mission.status != MissionStatus.PLANNED:
            return Response(
                {'message': 'Only pending missions can be accepted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mission.status = MissionStatus.ACTIVE
        mission.save()
        notify_mission_status_changed(mission, request.user)
        return Response(self.get_serializer(mission).data)

    @extend_schema(
        tags=['missions'],
        request=None,
        responses={200: MissionSerializer},
    )
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def reject(self, request, *args, **kwargs):
        mission = self.get_object()
        self._ensure_driver_actor(mission)

        if mission.status != MissionStatus.PLANNED:
            return Response(
                {'message': 'Only pending missions can be rejected.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MissionCompletionReportSubmitSerializer(
            data=request.data,
            context={'action': MissionCompletionReportAction.CANCELED},
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            self._upsert_completion_report(
                mission,
                MissionCompletionReportType.DRIVER,
                MissionCompletionReportAction.CANCELED,
                request.user,
                serializer.validated_data,
            )
            mission.status = MissionStatus.CANCELED
            mission.save(update_fields=['status', 'updated_at'])

        notify_mission_status_changed(mission, request.user)
        mission = self.get_queryset().get(pk=mission.pk)
        return Response(self.get_serializer(mission).data)

    @extend_schema(
        tags=['missions'],
        request=None,
        responses={200: MissionSerializer},
    )
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated], url_path='done')
    def mark_done(self, request, *args, **kwargs):
        mission = self.get_object()
        self._ensure_driver_actor(mission)

        if mission.status != MissionStatus.ACTIVE:
            return Response(
                {'message': 'Only accepted missions can be marked done.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MissionCompletionReportSubmitSerializer(
            data=request.data,
            context={'action': MissionCompletionReportAction.COMPLETED},
        )
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            self._upsert_completion_report(
                mission,
                MissionCompletionReportType.DRIVER,
                MissionCompletionReportAction.COMPLETED,
                request.user,
                serializer.validated_data,
            )
            if mission.vehicle_id:
                mission.vehicle.current_kilometer = serializer.validated_data['endKilometers']
                mission.vehicle.save(update_fields=['current_kilometer', 'updated_at'])
            mission.status = MissionStatus.DONE
            mission.save(update_fields=['status', 'updated_at'])

        notify_mission_status_changed(mission, request.user)
        mission = self.get_queryset().get(pk=mission.pk)
        return Response(self.get_serializer(mission).data)

    @extend_schema(
        tags=['missions'],
        request=MissionManagerReportSubmitSerializer,
        responses={200: MissionSerializer},
    )
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated], url_path='manager-report')
    def manager_report(self, request, *args, **kwargs):
        mission = self.get_object()
        if not self._can_submit_manager_report(mission):
            raise PermissionDenied('You do not have permission to submit this mission report.')

        driver_report = mission.completion_reports.filter(
            report_type=MissionCompletionReportType.DRIVER,
        ).first()
        if not driver_report:
            return Response(
                {'message': 'Driver report must be submitted first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MissionManagerReportSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        self._upsert_completion_report(
            mission,
            MissionCompletionReportType.MANAGER,
            driver_report.action,
            request.user,
            serializer.validated_data,
        )
        mission = self.get_queryset().get(pk=mission.pk)
        return Response(self.get_serializer(mission).data)


class MissionRequestViewSet(viewsets.ModelViewSet):
    queryset = MissionRequest.objects.none()
    serializer_class = MissionRequestSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'mission_requests.view',
        'POST': 'mission_requests.create',
        'PUT': 'mission_requests.update',
        'PATCH': 'mission_requests.update',
        'DELETE': 'mission_requests.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = MissionRequestFilter
    search_fields = [
        'title',
        'origin',
        'destination',
        'notes',
        'admin_note',
        'requested_by__username',
        'vehicle__model',
        'suggested_driver__name',
    ]
    ordering_fields = ['id', 'start_date', 'created_at', 'status', 'driver_wait_minutes']
    ordering = ['-created_at', '-id']

    def get_queryset(self):
        queryset = MissionRequest.objects.select_related(
            'requested_by',
            'reviewed_by',
            'converted_mission',
            'vehicle',
            'suggested_driver',
        ).prefetch_related('passengers').filter(deleted_at__isnull=True)
        user = self.request.user

        if user.is_superuser:
            return queryset

        visible_ids = user.get_subordinate_ids(include_self=True)
        return queryset.filter(requested_by_id__in=visible_ids)

    def perform_create(self, serializer):
        request_obj = serializer.save(requested_by=self.request.user)
        notify_request_created(request_obj)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != MissionRequestStatus.PENDING:
            return Response(
                {'message': 'Only pending requests can be edited.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != MissionRequestStatus.PENDING:
            return Response(
                {'message': 'Only pending requests can be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        instance.deleted_at = timezone.now()
        instance.deleted_by = request.user
        instance.save(update_fields=['deleted_at', 'deleted_by', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _get_driver_vehicle(self, driver):
        return driver.assigned_vehicles.first() or driver.vehicles.first()

    @extend_schema(
        tags=['missions'],
        request=MissionRequestDecisionSerializer,
        responses={200: MissionRequestSerializer},
    )
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def accept(self, request, *args, **kwargs):
        request_obj = self.get_object()
        if not can_review_mission_requests(request.user):
            raise PermissionDenied('You do not have permission to accept requests.')

        serializer = MissionRequestDecisionSerializer(
            data=request.data,
            context={'request_obj': request_obj},
        )
        serializer.is_valid(raise_exception=True)

        if request_obj.status != MissionRequestStatus.PENDING:
            return Response(
                {'message': 'Only pending requests can be accepted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        driver = serializer.validated_data.get('driver') or request_obj.suggested_driver
        vehicle = serializer.validated_data.get('vehicle') or request_obj.vehicle
        if driver and not vehicle:
            vehicle = self._get_driver_vehicle(driver)
        if not driver:
            return Response(
                {'message': 'Driver is required for mission creation.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not vehicle:
            return Response(
                {'message': 'Vehicle is required for mission creation.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        linked = vehicle.assigned_driver_id == driver.id or vehicle.drivers.filter(id=driver.id).exists()
        if not linked:
            return Response(
                {'message': 'Selected vehicle is not assigned to selected driver.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mission = Mission.objects.create(
            title=request_obj.title,
            driver=driver,
            vehicle=vehicle,
            vehicle_type=request_obj.vehicle_type,
            mission_type=request_obj.mission_type,
            is_special=request_obj.is_special,
            origin=request_obj.origin,
            destination=request_obj.destination,
            pickup_points=request_obj.pickup_points,
            dropoff_points=request_obj.dropoff_points,
            origin_points=request_obj.origin_points,
            destination_points=request_obj.destination_points,
            direction=request_obj.direction,
            has_freight=request_obj.has_freight,
            freight_description=request_obj.freight_description,
            driver_wait_minutes=request_obj.driver_wait_minutes,
            people_count=request_obj.people_count,
            start_date=request_obj.start_date,
            end_date=request_obj.end_date,
            first_cost=serializer.validated_data.get('first_cost', 0),
            status=MissionStatus.PLANNED,
            notes=request_obj.notes,
        )
        mission.passengers.set(request_obj.passengers.all())

        request_obj.status = MissionRequestStatus.APPROVED
        request_obj.reviewed_by = request.user
        request_obj.converted_mission = mission
        request_obj.admin_note = serializer.validated_data.get('admin_note', '')
        request_obj.save(update_fields=['status', 'reviewed_by', 'converted_mission', 'admin_note'])
        notify_request_accepted(request_obj, request.user)

        return Response(self.get_serializer(request_obj).data)

    @extend_schema(
        tags=['missions'],
        request=MissionRequestDecisionSerializer,
        responses={200: MissionRequestSerializer},
    )
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def reject(self, request, *args, **kwargs):
        request_obj = self.get_object()
        if not can_review_mission_requests(request.user):
            raise PermissionDenied('You do not have permission to reject requests.')

        serializer = MissionRequestDecisionSerializer(
            data=request.data,
            context={'request_obj': request_obj},
        )
        serializer.is_valid(raise_exception=True)

        request_obj.status = MissionRequestStatus.REJECTED
        request_obj.reviewed_by = request.user
        request_obj.admin_note = serializer.validated_data.get('admin_note', '')
        request_obj.save(update_fields=['status', 'reviewed_by', 'admin_note'])
        notify_request_rejected(request_obj, request.user)

        return Response(self.get_serializer(request_obj).data)


class DriverMissionReportAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'GET': 'missions.view'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(
        tags=['missions'],
        responses={200: DriverMissionReportResponseSerializer},
    )
    def get(self, request):
        if not has_driver_profile(request.user):
            raise PermissionDenied('Only drivers can view this report.')

        queryset = Mission.objects.select_related('driver', 'driver__user').prefetch_related('completion_reports').filter(
            driver=request.user.driver_profile
        )

        summary = queryset.aggregate(
            total=Count('id'),
            pending=Count('id', filter=Q(status=MissionStatus.PLANNED)),
            accepted=Count('id', filter=Q(status=MissionStatus.ACTIVE)),
            done=Count('id', filter=Q(status=MissionStatus.DONE)),
            rejected=Count('id', filter=Q(status=MissionStatus.CANCELED)),
        )

        missions = queryset.order_by('-start_date', '-id')[:20]

        return Response(
            {
                'summary': {
                    'total': summary['total'],
                    'pending': summary['pending'],
                    'accepted': summary['accepted'],
                    'done': summary['done'],
                    'rejected': summary['rejected'],
                },
                'missions': MissionSerializer(
                    missions,
                    many=True,
                    context={'request': request},
                ).data,
            }
        )
