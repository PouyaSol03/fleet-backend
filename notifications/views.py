from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Notification
from .serializers import NotificationSerializer


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Notification.objects.none()
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None
    ordering = ['-created_at', '-id']

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related('actor')

    @extend_schema(
        tags=['notifications'],
        responses={200: NotificationSerializer},
    )
    @action(detail=True, methods=['post'], url_path='read')
    def mark_read(self, request, *args, **kwargs):
        notification = self.get_object()
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=['read_at'])
        return Response(self.get_serializer(notification).data)

    @extend_schema(tags=['notifications'])
    @action(detail=False, methods=['post'], url_path='read-all')
    def mark_all_read(self, request, *args, **kwargs):
        unread_queryset = self.get_queryset().filter(read_at__isnull=True)
        updated = unread_queryset.update(read_at=timezone.now())
        return Response({'updated': updated}, status=status.HTTP_200_OK)
