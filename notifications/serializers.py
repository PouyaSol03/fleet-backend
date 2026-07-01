from rest_framework import serializers

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    actorId = serializers.IntegerField(source='actor_id', read_only=True)
    actorName = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    readAt = serializers.DateTimeField(source='read_at', read_only=True)
    isRead = serializers.BooleanField(source='is_read', read_only=True)

    class Meta:
        model = Notification
        fields = [
            'id',
            'category',
            'title',
            'message',
            'payload',
            'actorId',
            'actorName',
            'createdAt',
            'readAt',
            'isRead',
        ]

    def get_actorName(self, obj):
        if not obj.actor_id:
            return ''
        return obj.actor.get_full_name() or obj.actor.username
