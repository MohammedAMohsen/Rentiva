from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated

from .models import Notification


class NotificationSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.CharField(source="event.kind")
    resource_id = serializers.UUIDField(source="event.resource_ref")
    occurrence_id = serializers.UUIDField(source="event.occurrence_ref", allow_null=True)
    created_at = serializers.DateTimeField()
    read_at = serializers.DateTimeField(allow_null=True)


class NotificationListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    queryset = Notification.objects.none()

    def get_queryset(self):
        return (
            Notification.objects.filter(recipient=self.request.user)
            .select_related("event")
            .order_by("-created_at", "-id")
        )
