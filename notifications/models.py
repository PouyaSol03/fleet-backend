from django.conf import settings
from django.db import models


class NotificationCategory(models.TextChoices):
    SYSTEM = 'system', 'System'
    MISSION = 'mission', 'Mission'
    MISSION_REQUEST = 'mission_request', 'Mission Request'


class Notification(models.Model):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_notifications',
    )
    category = models.CharField(
        max_length=32,
        choices=NotificationCategory.choices,
        default=NotificationCategory.SYSTEM,
    )
    title = models.CharField(max_length=150)
    message = models.TextField()
    payload = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['recipient', 'read_at', 'created_at']),
        ]

    def __str__(self):
        return f'{self.recipient} - {self.title}'

    @property
    def is_read(self):
        return self.read_at is not None
