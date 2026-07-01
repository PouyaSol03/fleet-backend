#  /vehicle/urls.py
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    MapVehiclesAPIView,
    TraccarConfigAPIView,
    TraccarLiveVehiclesAPIView,
    TraccarSyncAPIView,
    VehicleGroupViewSet,
    VehicleInspectionViewSet,
    VehicleTrackingViewSet,
    VehicleTypeViewSet,
    VehicleViewSet,
)

router = DefaultRouter()
router.register('types', VehicleTypeViewSet, basename='vehicle-type')
router.register('groups', VehicleGroupViewSet, basename='vehicle-group')
router.register('vehicles', VehicleViewSet, basename='vehicle')
router.register('trackings', VehicleTrackingViewSet, basename='vehicle-tracking')
router.register('inspections', VehicleInspectionViewSet, basename='vehicle-inspection')

urlpatterns = [
    path('map/vehicles/', MapVehiclesAPIView.as_view(), name='map-vehicles'),
    path('traccar/config/', TraccarConfigAPIView.as_view(), name='traccar-config'),
    path('traccar/live/', TraccarLiveVehiclesAPIView.as_view(), name='traccar-live'),
    path('traccar/sync/', TraccarSyncAPIView.as_view(), name='traccar-sync'),
    path('', include(router.urls)),
]
