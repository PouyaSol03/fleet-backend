from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    MissionViolationReportViewSet,
    OffenseViewSet,
    OperationalReportAPIView,
    OperationalReportExportXlsxAPIView,
)

router = DefaultRouter()
router.register('offenses', OffenseViewSet, basename='report-offense')
router.register('mission-violations', MissionViolationReportViewSet, basename='mission-violation-report')

urlpatterns = [
    path('', include(router.urls)),
    path('operational/', OperationalReportAPIView.as_view(), name='reports-operational'),
    path(
        'operational/export/xlsx/',
        OperationalReportExportXlsxAPIView.as_view(),
        name='reports-operational-export-xlsx',
    ),
]
