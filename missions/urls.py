# /missions/urls
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DriverMissionReportAPIView, MissionRequestViewSet, MissionViewSet

router = DefaultRouter()
router.register('requests', MissionRequestViewSet, basename='mission-request')
router.register('', MissionViewSet, basename='mission')


urlpatterns = [
    path('report/', DriverMissionReportAPIView.as_view(), name='driver-mission-report'),
    path('', include(router.urls)),
]
