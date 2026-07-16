#  /user/views.py
from datetime import date, timedelta
from django.contrib.auth import authenticate, get_user_model
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django_filters import rest_framework as django_filters
from drf_spectacular.utils import extend_schema
from rest_framework import filters, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.decorators import action
from django.http import HttpResponse
import openpyxl

from vehicle.selectors import (
    get_visible_inspections_queryset,
    get_visible_trackings_queryset,
    get_visible_vehicle_types_queryset,
    get_visible_vehicles_queryset,
)
from missions.models import (
    Mission,
    MissionCompletionReport,
    MissionCompletionReportAction,
    MissionCompletionReportType,
    MissionStatus,
)

from .access import has_driver_profile
from .constants import ALL_PERMISSION_CODES
from .models import AccessGroup, Driver
from .permissions import HasMappedPermissions
from .serializers import (
    AuthSessionSerializer,
    AuthUserSerializer,
    AccessGroupSerializer,
    BootstrapStatusResponseSerializer,
    DashboardSummaryResponseSerializer,
    DriverSerializer,
    MessageResponseSerializer,
    PermissionCodesResponseSerializer,
    RefreshFieldErrorResponseSerializer,
    SignInSerializer,
    SignOutSerializer,
    TokenRefreshRequestSerializer,
    TokenRefreshResponseSerializer,
    UserSerializer,
)

User = get_user_model()


class SearchQueryFilter(filters.SearchFilter):
    def get_search_terms(self, request):
        value = (
            request.query_params.get(self.search_param)
            or request.query_params.get('searchQuery')
            or ''
        )
        value = str(value).replace('\x00', '').replace(',', ' ')
        return value.split()


def shift_month_start(reference: date, months_ago: int) -> date:
    month = reference.month - months_ago
    year = reference.year
    while month <= 0:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    return date(year, month, 1)


def month_range(month_start: date):
    next_month = shift_month_start(month_start, -1)
    return month_start, next_month


VALID_DASHBOARD_PERIODS = {'daily', 'weekly', 'month', 'year'}


def normalize_dashboard_period(value, default='month'):
    value = str(value or default)
    return value if value in VALID_DASHBOARD_PERIODS else default


def period_start(reference: date, period: str) -> date:
    if period == 'daily':
        return reference
    if period == 'weekly':
        return reference - timedelta(days=reference.weekday())
    if period == 'year':
        return date(reference.year, 1, 1)
    return reference.replace(day=1)


def shift_period_start(reference_start: date, period: str, offset: int) -> date:
    if period == 'daily':
        return reference_start + timedelta(days=offset)
    if period == 'weekly':
        return reference_start + timedelta(weeks=offset)
    if period == 'year':
        return date(reference_start.year + offset, 1, 1)
    return shift_month_start(reference_start, -offset)


def period_range(reference: date, period: str):
    start = period_start(reference, period)
    end = shift_period_start(start, period, 1)
    return start, end


def previous_period_range(reference: date, period: str):
    start = period_start(reference, period)
    previous_start = shift_period_start(start, period, -1)
    return previous_start, start


def chart_bucket_count(period: str) -> int:
    return {
        'daily': 7,
        'weekly': 8,
        'month': 6,
        'year': 5,
    }.get(period, 6)


def format_chart_label(bucket_start: date, period: str) -> str:
    return bucket_start.isoformat()


def get_visible_missions_queryset(user):
    queryset = Mission.objects.select_related('driver', 'driver__user', 'vehicle')

    if user.is_superuser:
        return queryset

    if has_driver_profile(user):
        return queryset.filter(driver=user.driver_profile)

    visible_ids = get_visible_scope_ids(user) or []
    if not visible_ids:
        return queryset.none()

    return queryset.filter(
        Q(driver__user_id__in=visible_ids)
        | Q(driver__created_by_id__in=visible_ids)
    ).distinct()


def queryset_in_date_range(queryset, field_name: str, start: date, end: date):
    return queryset.filter(**{
        f'{field_name}__gte': start,
        f'{field_name}__lt': end,
    })


def queryset_in_datetime_date_range(queryset, field_name: str, start: date, end: date):
    return queryset.filter(**{
        f'{field_name}__date__gte': start,
        f'{field_name}__date__lt': end,
    })


def get_mission_distance_km(mission_queryset, start: date, end: date) -> int:
    report_queryset = MissionCompletionReport.objects.filter(
        mission_id__in=mission_queryset.values('id'),
        report_type=MissionCompletionReportType.DRIVER,
        action=MissionCompletionReportAction.COMPLETED,
        created_at__date__gte=start,
        created_at__date__lt=end,
        start_kilometers__isnull=False,
        end_kilometers__isnull=False,
    ).values_list('start_kilometers', 'end_kilometers')

    return sum(max((end_km or 0) - (start_km or 0), 0) for start_km, end_km in report_queryset)


def estimate_fuel_cost_from_km(kilometers: int) -> int:
    return int(max(kilometers, 0) * 1450)


def range_financials(vehicle_queryset, inspection_queryset, mission_queryset, start: date, end: date):
    inspections_count = queryset_in_date_range(
        inspection_queryset,
        'inspection_date',
        start,
        end,
    ).count()
    active_vehicles = vehicle_queryset.filter(
        status='active',
        created_at__date__lt=end,
    ).count()
    inactive_vehicles = vehicle_queryset.filter(
        status='inactive',
        created_at__date__lt=end,
    ).count()
    mission_income = queryset_in_date_range(
        mission_queryset,
        'start_date',
        start,
        end,
    ).aggregate(total=Coalesce(Sum('first_cost'), 0)).get('total') or 0

    income = int(mission_income + (inspections_count * 1500000) + (active_vehicles * 500000))
    cost = int((inspections_count * 700000) + (inactive_vehicles * 300000))

    return income, cost


def build_period_chart(vehicle_queryset, inspection_queryset, mission_queryset, trackings_queryset, period: str, chart_key: str):
    today = date.today()
    current_start = period_start(today, period)
    bucket_count = chart_bucket_count(period)
    bucket_starts = [
        shift_period_start(current_start, period, offset)
        for offset in range(-(bucket_count - 1), 1)
    ]

    categories = []
    primary = []
    secondary = []

    for bucket_start in bucket_starts:
        bucket_end = shift_period_start(bucket_start, period, 1)
        categories.append(format_chart_label(bucket_start, period))

        if chart_key == 'fuelUsage':
            distance_km = get_mission_distance_km(mission_queryset, bucket_start, bucket_end)
            tracking_fuel = queryset_in_datetime_date_range(
                trackings_queryset,
                'reported_at',
                bucket_start,
                bucket_end,
            ).aggregate(total=Sum('gas_liters')).get('total') or 0
            primary.append(int(tracking_fuel))
            secondary.append(estimate_fuel_cost_from_km(distance_km))
        elif chart_key == 'fuelBudget':
            distance_km = get_mission_distance_km(mission_queryset, bucket_start, bucket_end)
            budget = estimate_fuel_cost_from_km(distance_km)
            primary.append(budget)
            secondary.append(int(budget * 1.12))
        elif chart_key == 'maintenanceImpact':
            repairs = queryset_in_date_range(
                inspection_queryset,
                'inspection_date',
                bucket_start,
                bucket_end,
            ).filter(status='needs_repair').count()
            failed = queryset_in_date_range(
                inspection_queryset,
                'inspection_date',
                bucket_start,
                bucket_end,
            ).filter(status='failed').count()
            primary.append(repairs)
            secondary.append((repairs * 700000) + (failed * 1200000))
        elif chart_key == 'routeEfficiency':
            distance_km = get_mission_distance_km(mission_queryset, bucket_start, bucket_end)
            missions_done = queryset_in_date_range(
                mission_queryset,
                'start_date',
                bucket_start,
                bucket_end,
            ).filter(status=MissionStatus.DONE).count()
            primary.append(distance_km)
            secondary.append(missions_done)
        else:
            income, cost = range_financials(
                vehicle_queryset,
                inspection_queryset,
                mission_queryset,
                bucket_start,
                bucket_end,
            )
            primary.append(income)
            secondary.append(cost)

    chart_meta = {
        'fuelUsage': {
            'title': 'Fuel usage',
            'subtitle': 'Estimated fuel usage and fuel cost in selected range',
            'incomeLabel': 'Fuel liters',
            'costLabel': 'Fuel cost',
        },
        'fuelBudget': {
            'title': 'Fuel budget',
            'subtitle': 'Estimated fuel budget and buffered budget in selected range',
            'incomeLabel': 'Fuel budget',
            'costLabel': 'Buffered budget',
        },
        'maintenanceImpact': {
            'title': 'Maintenance impact',
            'subtitle': 'Inspection repair count and estimated maintenance impact',
            'incomeLabel': 'Repair count',
            'costLabel': 'Estimated impact',
        },
        'routeEfficiency': {
            'title': 'Route efficiency',
            'subtitle': 'Completed mission kilometers and mission count',
            'incomeLabel': 'Kilometers',
            'costLabel': 'Done missions',
        },
        'financial': {
            'title': 'Financial trend',
            'subtitle': 'Income and cost comparison in selected range',
            'incomeLabel': 'Income',
            'costLabel': 'Cost',
        },
    }

    meta = chart_meta.get(chart_key, chart_meta['financial'])
    return {
        'categories': categories,
        'income': primary,
        'cost': secondary,
        'title': meta['title'],
        'subtitle': meta['subtitle'],
        'incomeLabel': meta['incomeLabel'],
        'costLabel': meta['costLabel'],
        'activeKey': chart_key,
        'period': period,
    }


def percent_change(current: int, previous: int) -> float:
    if previous == 0:
        return 100.0 if current > 0 else 0.0
    return float(round(((current - previous) / previous) * 100, 1))


def get_visible_scope_ids(user):
    if user.is_superuser:
        return None
    return user.get_subordinate_ids(include_self=True)


def get_visible_drivers_queryset(user):
    queryset = Driver.objects.select_related('user')

    if user.is_superuser:
        return queryset

    if has_driver_profile(user):
        return queryset.filter(pk=user.driver_profile.pk)

    visible_ids = get_visible_scope_ids(user) or []
    return queryset.filter(
        Q(created_by_id__in=visible_ids) | Q(user_id__in=visible_ids)
    ).distinct()


def get_visible_access_groups_queryset(user):
    queryset = AccessGroup.objects.select_related('parent')

    if user.is_superuser:
        return queryset

    manageable_ids = user.get_manageable_access_group_ids(include_self=True)
    if not manageable_ids:
        return queryset.none()
    return queryset.filter(id__in=manageable_ids)


def build_auth_payload(user):
    Token.objects.get_or_create(user=user)
    refresh = RefreshToken.for_user(user)
    access = str(refresh.access_token)
    return {
        'access': access,
        'token': access,
        'refresh': str(refresh),
        'user': AuthUserSerializer(user).data,
    }


def build_refresh_payload(validated_data):
    payload = {
        'access': validated_data['access'],
        'token': validated_data['access'],
    }
    if 'refresh' in validated_data:
        payload['refresh'] = validated_data['refresh']
    return payload


class DriverFilter(django_filters.FilterSet):
    start_date_after = django_filters.DateFilter(
        field_name='start_date', lookup_expr='gte'
    )
    start_date_before = django_filters.DateFilter(
        field_name='start_date', lookup_expr='lte'
    )
    score_min = django_filters.NumberFilter(field_name='score', lookup_expr='gte')
    score_max = django_filters.NumberFilter(field_name='score', lookup_expr='lte')
    
    statusFilter = django_filters.CharFilter(field_name='status')
    dateFrom = django_filters.DateFilter(field_name='start_date', lookup_expr='gte')
    dateTo = django_filters.DateFilter(field_name='start_date', lookup_expr='lte')
    scoreFrom = django_filters.NumberFilter(field_name='score', lookup_expr='gte')
    scoreTo = django_filters.NumberFilter(field_name='score', lookup_expr='lte')

    class Meta:
        model = Driver
        fields = [
            'status', 'start_date_after', 'start_date_before', 'score_min', 'score_max',
            'statusFilter', 'dateFrom', 'dateTo', 'scoreFrom', 'scoreTo'
        ]


class AccessGroupFilter(django_filters.FilterSet):
    parentId = django_filters.NumberFilter(field_name='parent_id')
    isDefault = django_filters.BooleanFilter(field_name='is_default')
    isActive = django_filters.BooleanFilter(field_name='is_active')
    activeFilter = django_filters.BooleanFilter(field_name='is_active')

    class Meta:
        model = AccessGroup
        fields = ['parentId', 'isDefault', 'isActive', 'activeFilter']


class DriverViewSet(viewsets.ModelViewSet):
    queryset = Driver.objects.none()
    serializer_class = DriverSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'drivers.view',
        'POST': 'drivers.create',
        'PUT': 'drivers.update',
        'PATCH': 'drivers.update',
        'DELETE': 'drivers.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = DriverFilter
    search_fields = ['id', 'user__id', 'name', 'phone', 'user__username']
    ordering_fields = ['id', 'name', 'start_date', 'score']
    ordering = ['id']

    def get_queryset(self):
        return get_visible_drivers_queryset(self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=['get'])
    @extend_schema(
        tags=['users'],
        responses={200: None},
        description="Export drivers to Excel"
    )
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "رانندگان"
        
        headers = ['شناسه', 'شناسه کاربر', 'نام', 'تلفن', 'وضعیت', 'تاریخ شروع', 'امتیاز']
        ws.append(headers)
        
        for driver in queryset:
            ws.append([
                driver.id,
                driver.user_id if driver.user_id else '',
                driver.name,
                driver.phone,
                'فعال' if driver.status == 'active' else 'غیرفعال',
                driver.start_date.strftime('%Y-%m-%d') if driver.start_date else '',
                float(driver.score) if driver.score is not None else 0.0
            ])
            
        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="drivers_export.xlsx"'
        wb.save(response)
        return response


class DashboardSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {'GET': 'dashboard.view'}

    def get_permissions(self):
        return [permission() for permission in self.permission_classes]

    @extend_schema(
        tags=['users'],
        responses={200: DashboardSummaryResponseSerializer},
    )
    def get(self, request):
        driver_queryset = get_visible_drivers_queryset(request.user)
        vehicle_queryset = get_visible_vehicles_queryset(request.user)
        inspection_queryset = get_visible_inspections_queryset(request.user)
        tracking_queryset = get_visible_trackings_queryset(request.user)
        mission_queryset = get_visible_missions_queryset(request.user)
        user_queryset = User.objects.all()

        if not request.user.is_superuser:
            visible_ids = request.user.get_subordinate_ids(include_self=True)
            user_queryset = user_queryset.filter(id__in=visible_ids)

        chart_period = normalize_dashboard_period(request.query_params.get('chartPeriod'))
        chart_key = str(request.query_params.get('chartKey') or 'financial')
        if chart_key not in {'financial', 'fuelUsage', 'fuelBudget', 'maintenanceImpact', 'routeEfficiency'}:
            chart_key = 'financial'

        fuel_periods = {
            'fuelUsage': normalize_dashboard_period(request.query_params.get('fuelUsagePeriod')),
            'fuelBudget': normalize_dashboard_period(request.query_params.get('fuelBudgetPeriod')),
            'maintenanceImpact': normalize_dashboard_period(request.query_params.get('maintenanceImpactPeriod')),
            'routeEfficiency': normalize_dashboard_period(request.query_params.get('routeEfficiencyPeriod')),
        }

        total_users = user_queryset.count()
        total_drivers = driver_queryset.count()
        active_drivers = driver_queryset.filter(status='active').count()
        inactive_drivers = driver_queryset.filter(status='inactive').count()
        total_vehicles = vehicle_queryset.count()
        active_vehicles = vehicle_queryset.filter(status='active').count()
        inspections_total = inspection_queryset.count()

        today = date.today()
        current_month_start = today.replace(day=1)
        previous_month_end = current_month_start - timedelta(days=1)
        previous_month_start = previous_month_end.replace(day=1)

        prev_active_drivers = driver_queryset.filter(
            status='active',
            created_at__date__gte=previous_month_start,
            created_at__date__lte=previous_month_end,
        ).count()
        curr_active_drivers = driver_queryset.filter(
            status='active', created_at__date__gte=current_month_start
        ).count()
        prev_inactive_drivers = driver_queryset.filter(
            status='inactive',
            created_at__date__gte=previous_month_start,
            created_at__date__lte=previous_month_end,
        ).count()
        curr_inactive_drivers = driver_queryset.filter(
            status='inactive', created_at__date__gte=current_month_start
        ).count()

        chart = build_period_chart(
            vehicle_queryset,
            inspection_queryset,
            mission_queryset,
            tracking_queryset,
            chart_period,
            chart_key,
        )

        def fuel_card_payload(key, title, desc, percent_fallback):
            period = fuel_periods[key]
            range_start, range_end = period_range(today, period)
            previous_start, previous_end = previous_period_range(today, period)

            distance_km = get_mission_distance_km(mission_queryset, range_start, range_end)
            previous_distance_km = get_mission_distance_km(mission_queryset, previous_start, previous_end)
            fuel_cost = estimate_fuel_cost_from_km(distance_km)
            previous_fuel_cost = estimate_fuel_cost_from_km(previous_distance_km)

            if key == 'fuelUsage':
                value = queryset_in_datetime_date_range(
                    tracking_queryset,
                    'reported_at',
                    range_start,
                    range_end,
                ).aggregate(total=Sum('gas_liters')).get('total') or 0
                previous_value = queryset_in_datetime_date_range(
                    tracking_queryset,
                    'reported_at',
                    previous_start,
                    previous_end,
                ).aggregate(total=Sum('gas_liters')).get('total') or 0
                price = int(value) if value else fuel_cost
                previous_price = int(previous_value) if previous_value else previous_fuel_cost
            elif key == 'fuelBudget':
                price = int(fuel_cost * 1.12)
                previous_price = int(previous_fuel_cost * 1.12)
            elif key == 'maintenanceImpact':
                current_repairs = queryset_in_date_range(
                    inspection_queryset,
                    'inspection_date',
                    range_start,
                    range_end,
                ).filter(status__in=['needs_repair', 'failed']).count()
                previous_repairs = queryset_in_date_range(
                    inspection_queryset,
                    'inspection_date',
                    previous_start,
                    previous_end,
                ).filter(status__in=['needs_repair', 'failed']).count()
                price = int(current_repairs * 850000)
                previous_price = int(previous_repairs * 850000)
            else:
                done_missions = queryset_in_date_range(
                    mission_queryset,
                    'start_date',
                    range_start,
                    range_end,
                ).filter(status=MissionStatus.DONE).count()
                price = int(distance_km or done_missions)
                previous_done_missions = queryset_in_date_range(
                    mission_queryset,
                    'start_date',
                    previous_start,
                    previous_end,
                ).filter(status=MissionStatus.DONE).count()
                previous_price = int(previous_distance_km or previous_done_missions)

            return {
                'key': key,
                'title': title,
                'desc': desc,
                'price': price,
                'percent': percent_change(price, previous_price) if previous_price or price else percent_fallback,
                'defaultValue': period,
            }

        data = {
            'cards': [
                {'key': 'users', 'value': total_users},
                {'key': 'drivers', 'value': total_drivers},
                {'key': 'vehicles', 'value': total_vehicles},
                {'key': 'activeVehicles', 'value': active_vehicles},
                {'key': 'inspections', 'value': inspections_total},
            ],
            'driverCards': [
                {
                    'key': 'active',
                    'value': active_drivers,
                    'percent': percent_change(curr_active_drivers, prev_active_drivers),
                },
                {
                    'key': 'inactive',
                    'value': inactive_drivers,
                    'percent': percent_change(curr_inactive_drivers, prev_inactive_drivers),
                },
            ],
            'fuelCards': [
                fuel_card_payload('fuelUsage', 'Fuel usage', 'Estimated fuel usage in selected range', 0),
                fuel_card_payload('fuelBudget', 'Fuel budget', 'Estimated budget by vehicle mileage', 0),
                fuel_card_payload('maintenanceImpact', 'Maintenance impact', 'Cost impact from maintenance-related idle time', 0),
                fuel_card_payload('routeEfficiency', 'Route efficiency', 'Fuel savings from route optimization', 0),
            ],
            'chart': {
                **chart,
                'details': [
                    {'key': 'reservations', 'value': inspections_total, 'unit': 'count'},
                    {'key': 'income', 'value': sum(chart['income']), 'unit': 'IRR'},
                    {'key': 'cost', 'value': sum(chart['cost']), 'unit': 'IRR'},
                    {
                        'key': 'vehicleTypes',
                        'value': get_visible_vehicle_types_queryset(request.user).count(),
                        'unit': 'count',
                    },
                ],
            },
            'announcements': [
                'Fleet API connected successfully',
                'Driver, vehicle, and inspection data are now live',
                'You can extend CRUD actions from current table UI',
            ],
        }

        return Response(data)


class SignInView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        request=SignInSerializer,
        responses={
            200: AuthSessionSerializer,
            401: MessageResponseSerializer,
        },
        auth=[],
    )
    def post(self, request):
        serializer = SignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data['userName'].strip()
        password = serializer.validated_data['password']

        user = authenticate(request, username=username, password=password)
        if not user:
            return Response(
                {'message': 'نام کاربری یا رمز عبور نامعتبر است.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        return Response(build_auth_payload(user))


class SignUpView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        request=SignInSerializer,
        responses={
            200: AuthSessionSerializer,
            403: MessageResponseSerializer,
        },
        auth=[],
    )
    def post(self, request):
        if User.objects.exists():
            return Response(
                {'message': 'ثبت نام عمومی غیرفعال است. لطفا با مدیر سیستم تماس بگیرید.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = UserSerializer(
            data={
                'userName': request.data.get('userName', ''),
                'password': request.data.get('password', ''),
                'firstName': request.data.get('firstName', ''),
                'lastName': request.data.get('lastName', ''),
                'phone': request.data.get('phone', ''),
                'nationalCode': request.data.get('nationalCode', ''),
                'isSuperuser': True,
                'isActive': True,
            },
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save(is_staff=True, is_superuser=True)
        return Response(build_auth_payload(user))


class BootstrapStatusView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        responses={200: BootstrapStatusResponseSerializer},
        auth=[],
    )
    def get(self, request):
        return Response({'requiresSetup': not User.objects.exists()})


class TokenRefreshView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        request=TokenRefreshRequestSerializer,
        responses={200: TokenRefreshResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = TokenRefreshSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise AuthenticationFailed(str(exc)) from exc
        return Response(build_refresh_payload(serializer.validated_data))


class SignOutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['Auth'],
        request=SignOutSerializer,
        responses={
            204: None,
            400: RefreshFieldErrorResponseSerializer,
        },
    )
    def post(self, request):
        serializer = SignOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            refresh = RefreshToken(serializer.validated_data['refresh'])
            refresh.blacklist()
        except TokenError as exc:
            raise ValidationError({'refresh': [str(exc)]}) from exc

        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['Auth'],
        responses={200: AuthUserSerializer},
    )
    def get(self, request):
        return Response(AuthUserSerializer(request.user).data)


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        request=None,
        responses={400: MessageResponseSerializer},
        auth=[],
    )

    def post(self, request):
        return Response(
            {'message': 'بازیابی رمز عبور در این نسخه فعال نشده است.'},
            status=status.HTTP_400_BAD_REQUEST,
        )


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        request=None,
        responses={400: MessageResponseSerializer},
        auth=[],
    )

    def post(self, request):
        return Response(
            {'message': 'تنظیم مجدد رمز عبور در این نسخه فعال نشده است.'},
            status=status.HTTP_400_BAD_REQUEST,
        )


class UserFilter(django_filters.FilterSet):
    accessGroupId = django_filters.NumberFilter(field_name='access_group_id')
    isActive = django_filters.BooleanFilter(field_name='is_active')
    isSuperuser = django_filters.BooleanFilter(field_name='is_superuser')
    parentId = django_filters.NumberFilter(field_name='parent_id')
    accessGroupFilter = django_filters.NumberFilter(field_name='access_group_id')
    statusFilter = django_filters.BooleanFilter(field_name='is_active')
    superadminFilter = django_filters.BooleanFilter(field_name='is_superuser')

    class Meta:
        model = User
        fields = [
            'is_active',
            'parent',
            'access_group',
            'accessGroupId',
            'isActive',
            'isSuperuser',
            'parentId',
            'accessGroupFilter',
            'statusFilter',
            'superadminFilter',
        ]


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.none()
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'users.view',
        'POST': 'users.create',
        'PUT': 'users.update',
        'PATCH': 'users.update',
        'DELETE': 'users.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = UserFilter
    search_fields = [
        'username',
        'first_name',
        'last_name',
        'phone',
        'national_code',
    ]
    ordering_fields = ['id', 'username', 'is_active', 'access_group']
    ordering = ['id']

    def get_queryset(self):
        user = self.request.user
        queryset = User.objects.select_related('parent', 'access_group').annotate(
            subordinate_count=Count('children')
        )

        if user.is_superuser:
            return queryset

        visible_ids = user.get_subordinate_ids(include_self=True)
        return queryset.filter(id__in=visible_ids)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.pk == request.user.pk:
            return Response(
                {'message': 'امکان حذف کاربر فعلی وجود ندارد.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=['get'])
    @extend_schema(
        tags=['users'],
        responses={200: None},
        description="Export users to Excel"
    )
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "کاربران"
        
        headers = ['شناسه', 'نام کاربری', 'نام', 'نام خانوادگی', 'تلفن', 'کد ملی', 'وضعیت', 'دسترسی', 'والد']
        ws.append(headers)
        
        for u in queryset:
            access = ''
            if u.is_superuser:
                access = 'سوپر ادمین'
            elif getattr(u, 'access_group', None):
                access = u.access_group.name
            elif getattr(u, 'is_driver', False):
                access = 'راننده'
            else:
                access = 'بدون گروه'
                
            parent_name = ''
            if getattr(u, 'parent', None):
                parent_name = u.parent.get_full_name() or u.parent.username

            ws.append([
                u.id,
                u.username,
                u.first_name,
                u.last_name,
                u.phone or '',
                u.national_code or '',
                'فعال' if u.is_active else 'غیرفعال',
                access,
                parent_name
            ])
            
        response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="users_export.xlsx"'
        wb.save(response)
        return response


class AccessGroupViewSet(viewsets.ModelViewSet):
    queryset = AccessGroup.objects.none()
    serializer_class = AccessGroupSerializer
    permission_classes = [IsAuthenticated, HasMappedPermissions]
    permission_required_map = {
        'GET': 'access_groups.view',
        'POST': 'access_groups.create',
        'PUT': 'access_groups.update',
        'PATCH': 'access_groups.update',
        'DELETE': 'access_groups.delete',
    }
    pagination_class = None
    filter_backends = [
        django_filters.DjangoFilterBackend,
        SearchQueryFilter,
        filters.OrderingFilter,
    ]
    filterset_class = AccessGroupFilter
    search_fields = ['name', 'code', 'parent__name']
    ordering_fields = ['id', 'name', 'code', 'created_at']
    ordering = ['id']

    def get_queryset(self):
        return get_visible_access_groups_queryset(self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        instance = self.get_object()
        if instance.is_default and not self.request.user.is_superuser:
            raise ValidationError('Default access groups can only be edited by admins.')
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.is_default:
            return Response(
                {'message': 'Default access groups cannot be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.users.exists():
            return Response(
                {'message': 'This access group is assigned to users and cannot be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.children_groups.exists():
            return Response(
                {'message': 'This access group has child groups and cannot be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=['get'], url_path='permission-codes')
    @extend_schema(
        tags=['users'],
        responses={200: PermissionCodesResponseSerializer},
    )
    def permission_codes(self, request):
        return Response({'permissionCodes': ALL_PERMISSION_CODES})

