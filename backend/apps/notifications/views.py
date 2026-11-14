from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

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


class NotificationReadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    def post(self, request, notification_id, **kwargs):
        from django.db import transaction
        from django.shortcuts import get_object_or_404
        from django.utils import timezone

        from apps.accounts.access import lock_access

        with transaction.atomic():
            lock_access(request.user)
            notice = get_object_or_404(
                Notification.objects.select_for_update().select_related("event"),
                pk=notification_id,
                recipient=request.user,
            )
            if notice.read_at is None:
                notice.read_at = timezone.now()
                notice.save(update_fields=["read_at"])
            return Response(NotificationSerializer(notice).data)
