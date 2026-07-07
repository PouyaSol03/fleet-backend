# /user/urls.py

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AccessGroupViewSet,
    BootstrapStatusView,
    DashboardSummaryAPIView,
    CurrentUserView,
    DriverViewSet,
    ForgotPasswordView,
    ResetPasswordView,
    SignInView,
    SignOutView,
    SignUpView,
    TokenRefreshView,
    UserViewSet,
)

router = DefaultRouter()
router.register('access-groups', AccessGroupViewSet, basename='access-group')
router.register('', UserViewSet, basename='user')

urlpatterns = [
    path('export/', UserViewSet.as_view({'get': 'export'}), name='user-export'),
    path('sign-in/', SignInView.as_view(), name='sign-in'),
    path('sign-up/', SignUpView.as_view(), name='sign-up'),
    path('bootstrap-status/', BootstrapStatusView.as_view(), name='bootstrap-status'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('sign-out/', SignOutView.as_view(), name='sign-out'),
    path('forgot-password/', ForgotPasswordView.as_view(), name='forgot-password'),
    path('reset-password/', ResetPasswordView.as_view(), name='reset-password'),
    path('me/', CurrentUserView.as_view(), name='current-user'),
    path(
        'drivers/export/',
        DriverViewSet.as_view({'get': 'export'}),
        name='driver-export',
    ),
    path(
        'drivers/',
        DriverViewSet.as_view({'get': 'list', 'post': 'create'}),
        name='driver-list',
    ),
    path(
        'drivers/<int:pk>/',
        DriverViewSet.as_view(
            {
                'get': 'retrieve',
                'put': 'update',
                'patch': 'partial_update',
                'delete': 'destroy',
            }
        ),
        name='driver-detail',
    ),
    path(
        'dashboard/summary/',
        DashboardSummaryAPIView.as_view(),
        name='dashboard-summary',
    ),
    path('', include(router.urls)),
]
