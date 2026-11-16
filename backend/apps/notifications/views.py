from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.support.models import SupportPreference
from apps.support.services import update_preference

from .models import Notification
from .serializers import NotificationPreferenceSerializer, UnreadSerializer


class NotificationSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    kind = serializers.CharField(source="event.kind", read_only=True)
    resource_id = serializers.UUIDField(source="event.resource_ref", read_only=True)
    occurrence_id = serializers.UUIDField(
        source="event.occurrence_ref", allow_null=True, read_only=True
    )
    created_at = serializers.DateTimeField(read_only=True)
    read_at = serializers.DateTimeField(allow_null=True, read_only=True)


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
    throttle_scope = "cart"

    @extend_schema(request=None, responses=NotificationSerializer)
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


class NotificationUnreadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UnreadSerializer

    def get(self, request, **kwargs):
        return Response(
            {
                "unread": Notification.objects.filter(
                    recipient=request.user, read_at__isnull=True
                ).count()
            }
        )


class NotificationPreferenceView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationPreferenceSerializer
    throttle_scope = "cart"

    def get(self, request, **kwargs):
        enabled = SupportPreference.objects.filter(owner=request.user, email_enabled=True).exists()
        return Response({"support_email": enabled})

    def patch(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preference = update_preference(request.user, serializer.validated_data["support_email"])
        return Response({"support_email": preference.email_enabled})
