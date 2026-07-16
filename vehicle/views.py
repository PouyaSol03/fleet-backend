#  /vehicle/views.py
import logging
from decimal import Decimal, InvalidOperation

from django_filters import rest_framework as django_filters
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import filters, viewsets
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.http import HttpResponse

from users.permissions import HasMappedPermissions

from .models import Vehicle, VehicleGroup, VehicleInspection, VehicleTracking, VehicleType
from .models import TraccarConfig
from .serializers import (
    TraccarConfigSerializer,
    TraccarSyncResponseSerializer,
    VehicleGroupSerializer,
    VehicleInspectionSerializer,
    VehicleLiveSerializer,
    VehicleSerializer,
    VehicleTrackingSerializer,
    VehicleTypeSerializer,
)
from .selectors import (
    get_visible_inspections_queryset,
    get_visible_trackings_queryset,
    get_visible_vehicle_groups_queryset,
    get_visible_vehicle_types_queryset,
    get_visible_vehicles_queryset,
)
from .traccar import TraccarAPIError, sync_vehicle_queryset_with_traccar

logger = logging.getLogger('fleet.traccar')


class SearchQueryFilter(filters.SearchFilter):
    def get_search_terms(self, request):
        value = (
            request.query_params.get(self.search_param)
            or request.query_params.get('searchQuery')
            or ''
        )
        value = str(value).replace('\x00', '').replace(',', ' ')
        return value.split()


class VehicleSearchFilter(SearchQueryFilter):
    text_search_fields = [
        'model',
        'imei',
        'plate_number',
        'vehicle_type__name',
        'group__name',
        'assigned_driver__name',
        'assigned_driver__phone',
        'assigned_driver__user__username',
        'assigned_driver__user__phone',
        'drivers__name',
        'drivers__phone',
        'drivers__user__username',
        'drivers__user__phone',
        'status',
        'parking_place',
        'station_place',
        'mission_place',
        'insurance_provider',
        'insurance_policy_number',
        'service_and_maintenance_report',
        'periodic_technical_service_report',
    ]

    numeric_search_fields = [
        'id',
        'capacity',
        'first_kilometer',
        'current_kilometer',
        'traccar_device_id',
    ]

    decimal_search_fields = ['gas_liters']

    def filter_queryset(self, request, queryset, view):
        search_terms = self.get_search_terms(request)
        if not search_terms:
            return queryset

        for term in search_terms:
            term_query = Q()

            for field_name in self.text_search_fields:
                term_query |= Q(**{f'{field_name}__icontains': term})

            if term.isdigit():
                numeric_value = int(term)
                for field_name in self.numeric_search_fields:
                    term_query |= Q(**{field_name: numeric_value})

            try:
                decimal_value = Decimal(term)
            except InvalidOperation:
                decimal_value = None

            if decimal_value is not None:
                for field_name in self.decimal_search_fields:
                    term_query |= Q(**{field_name: decimal_value})

            queryset = queryset.filter(term_query)

        return queryset.distinct()


class VehicleFilter(django_filters.FilterSet):
    typeId = django_filters.NumberFilter(field_name='vehicle_type_id')
    groupId = django_filters.NumberFilter(field_name='group_id')
    driverId = django_filters.NumberFilter(method='filter_driver')
    min_kilometer = django_filters.NumberFilter(field_name='current_kilometer', lookup_expr='gte')
    max_kilometer = django_filters.NumberFilter(field_name='current_kilometer', lookup_expr='lte')
    has_location = django_filters.BooleanFilter(method='filter_has_location')
    statusFilter = django_filters.CharFilter(field_name='status')

    class Meta:
        model = Vehicle
        fields = ['status', 'typeId', 'groupId', 'driverId', 'min_kilometer', 'max_kilometer', 'has_location', 'statusFilter']

    def filter_has_location(self, queryset, name, value):
        if value:
            return queryset.filter(latitude__isnull=False, longitude__isnull=False)
        return queryset

    def filter_driver(self, queryset, name, value):
        return queryset.filter(
            Q(assigned_driver_id=value) | Q(drivers__id=value)
        ).distinct()


class VehicleTrackingFilter(django_filters.FilterSet):
    vehicleId = django_filters.NumberFilter(field_name='vehicle_id')
    date_from = django_filters.DateTimeFilter(field_name='reported_at', lookup_expr='gte')
    date_to = django_filters.DateTimeFilter(field_name='reported_at', lookup_expr='lte')

    class Meta:
        model = VehicleTracking
        fields = ['vehicleId', 'date_from', 'date_to']


class VehicleInspectionFilter(django_filters.FilterSet):
    vehicleId = django_filters.NumberFilter(field_name='vehicle_id')
    date_from = django_filters.DateFilter(field_name='inspection_date', lookup_expr='gte')
    date_to = django_filters.DateFilter(field_name='inspection_date', lookup_expr='lte')
    statusFilter = django_filters.CharFilter(field_name='status')

    class Meta:
        model = VehicleInspection
        fields = ['status', 'vehicleId', 'date_from', 'date_to', 'statusFilter']


class VehicleTypeViewSet(viewsets.ModelViewSet):
    queryset = VehicleType.objects.none()
    serializer_class = VehicleTypeSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'vehicle_types.view',
        'POST': 'vehicle_types.create',
        'PUT': 'vehicle_types.update',
        'PATCH': 'vehicle_types.update',
        'DELETE': 'vehicle_types.delete',
    }
    pagination_class = None
    filter_backends = [SearchQueryFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering_fields = ['id', 'name']
    ordering = ['id']

    def get_queryset(self):
        return get_visible_vehicle_types_queryset(self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class VehicleGroupViewSet(viewsets.ModelViewSet):
    queryset = VehicleGroup.objects.none()
    serializer_class = VehicleGroupSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'vehicle_groups.view',
        'POST': 'vehicle_groups.create',
        'PUT': 'vehicle_groups.update',
        'PATCH': 'vehicle_groups.update',
        'DELETE': 'vehicle_groups.delete',
    }
    pagination_class = None
    filter_backends = [SearchQueryFilter, filters.OrderingFilter]
    search_fields = ['name', 'description']
    ordering_fields = ['id', 'name']
    ordering = ['id']

    def get_queryset(self):
        return get_visible_vehicle_groups_queryset(self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class VehicleViewSet(viewsets.ModelViewSet):
    queryset = Vehicle.objects.none()
    serializer_class = VehicleSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'vehicles.view',
        'POST': 'vehicles.create',
        'PUT': 'vehicles.update',
        'PATCH': 'vehicles.update',
        'DELETE': 'vehicles.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        VehicleSearchFilter,
        filters.OrderingFilter,
    ]
    filterset_class = VehicleFilter
    ordering_fields = ['id', 'model', 'current_kilometer', 'gas_liters']
    ordering = ['id']

    def get_queryset(self):
        return get_visible_vehicles_queryset(self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=['get'])
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Vehicles"
        
        # Define headers
        headers = [
            "شناسه",
            "گروه",
            "نوع",
            "مدل",
            "پلاک",
            "شماره VIN",
            "وضعیت",
            "کیلومتر کارکرد",
            "بنزین (لیتر)"
        ]
        ws.append(headers)
        
        for vehicle in queryset:
            ws.append([
                vehicle.id,
                vehicle.group.name if vehicle.group else "",
                vehicle.vehicle_type.name if vehicle.vehicle_type else "",
                vehicle.model,
                vehicle.plate_number,
                getattr(vehicle, 'vin_number', ""),
                vehicle.status,
                vehicle.current_kilometer,
                vehicle.gas_liters,
            ])
            
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename="vehicles_export.xlsx"'
        wb.save(response)
        return response


class VehicleTrackingViewSet(viewsets.ModelViewSet):
    queryset = VehicleTracking.objects.none()
    serializer_class = VehicleTrackingSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'map.view',
        'POST': 'vehicles.update',
        'PUT': 'vehicles.update',
        'PATCH': 'vehicles.update',
        'DELETE': 'vehicles.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = VehicleTrackingFilter
    search_fields = ['vehicle__model', 'notes']
    ordering_fields = ['id', 'reported_at', 'kilometer', 'speed_kmh']
    ordering = ['-reported_at', '-id']

    def get_queryset(self):
        return get_visible_trackings_queryset(self.request.user)

    def _sync_vehicle_snapshot(self, tracking):
        vehicle = tracking.vehicle
        update_fields = []

        if vehicle.latitude != tracking.latitude:
            vehicle.latitude = tracking.latitude
            update_fields.append('latitude')
        if vehicle.longitude != tracking.longitude:
            vehicle.longitude = tracking.longitude
            update_fields.append('longitude')
        if tracking.kilometer > vehicle.current_kilometer:
            vehicle.current_kilometer = tracking.kilometer
            update_fields.append('current_kilometer')
        if tracking.gas_liters is not None and vehicle.gas_liters != tracking.gas_liters:
            vehicle.gas_liters = tracking.gas_liters
            update_fields.append('gas_liters')

        if update_fields:
            vehicle.save(update_fields=update_fields)

    def perform_create(self, serializer):
        tracking = serializer.save()
        self._sync_vehicle_snapshot(tracking)

    def perform_update(self, serializer):
        tracking = serializer.save()
        self._sync_vehicle_snapshot(tracking)


class VehicleInspectionViewSet(viewsets.ModelViewSet):
    queryset = VehicleInspection.objects.none()
    serializer_class = VehicleInspectionSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'inspections.view',
        'POST': 'inspections.create',
        'PUT': 'inspections.update',
        'PATCH': 'inspections.update',
        'DELETE': 'inspections.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = VehicleInspectionFilter
    search_fields = ['vehicle__model', 'inspector_name', 'inspection_report']
    ordering_fields = ['id', 'inspection_date', 'created_at']
    ordering = ['-inspection_date', '-id']

    def get_queryset(self):
        return get_visible_inspections_queryset(self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class MapVehiclesAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'GET': 'map.view'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(
        tags=['vehicle'],
        responses={200: VehicleSerializer(many=True)},
    )
    def get(self, request):
        queryset = get_visible_vehicles_queryset(request.user).filter(
            latitude__isnull=False, longitude__isnull=False
        )
        serializer = VehicleSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)


class TraccarConfigAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'system.configure',
        'PATCH': 'system.configure',
        'PUT': 'system.configure',
    }

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    def get_object(self):
        return TraccarConfig.get_solo()

    @extend_schema(tags=['vehicle'], responses={200: TraccarConfigSerializer})
    def get(self, request):
        serializer = TraccarConfigSerializer(self.get_object(), context={'request': request})
        return Response(serializer.data)

    @extend_schema(tags=['vehicle'], request=TraccarConfigSerializer, responses={200: TraccarConfigSerializer})
    def patch(self, request):
        instance = self.get_object()
        serializer = TraccarConfigSerializer(
            instance,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        config = serializer.save(updated_by=request.user)
        return Response(TraccarConfigSerializer(config, context={'request': request}).data)

    def put(self, request):
        return self.patch(request)


class TraccarSyncAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'POST': 'vehicles.update'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(tags=['vehicle'], responses={200: TraccarSyncResponseSerializer})
    def post(self, request):
        queryset = get_visible_vehicles_queryset(request.user)
        logger.info('Received Traccar sync request. user_id=%s', request.user.id)
        try:
            payload = sync_vehicle_queryset_with_traccar(queryset)
        except TraccarAPIError as exc:
            logger.exception('Traccar sync failed with API error.')
            raise ValidationError({'traccar': [str(exc)]}) from exc
        except Exception as exc:
            logger.exception('Traccar sync failed with unexpected error.')
            raise ValidationError({'traccar': [str(exc)]}) from exc
        return Response(payload, status=status.HTTP_200_OK)


class TraccarLiveVehiclesAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'GET': 'map.view'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(tags=['vehicle'], responses={200: VehicleLiveSerializer(many=True)})
    def get(self, request):
        queryset = get_visible_vehicles_queryset(request.user).prefetch_related('trackings')
        serializer = VehicleLiveSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data)
