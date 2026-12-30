from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone, translation
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import lock_access
from apps.accounts.emails import language_for
from apps.support.models import SupportPreference
from apps.support.services import update_preferences

from .bell import visible_notifications
from .models import Notification
from .serializers import (
    BellQuerySerializer,
    NotificationPreferenceSerializer,
    NotificationSerializer,
    ReadAllSerializer,
    UnreadSerializer,
)


class NotificationListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    queryset = Notification.objects.none()

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "unread", OpenApiTypes.BOOL, description="true lists unread notifications only."
            )
        ]
    )
    def get(self, request, *args, **kwargs):
        # The text follows the person's saved language, as their mail does.
        with translation.override(language_for(request.user)):
            response = super().get(request, *args, **kwargs)
        return response

    def get_queryset(self):
        query = BellQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        notices = visible_notifications(self.request.user).select_related(
            "event", "event__receipt"
        )
        if query.validated_data["unread"]:
            notices = notices.filter(read_at__isnull=True)
        return notices.order_by("-created_at", "-id")


class NotificationReadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    throttle_scope = "cart"

    @extend_schema(request=None, responses=NotificationSerializer)
    def post(self, request, notification_id, **kwargs):
        with transaction.atomic():
            lock_access(request.user)
            notice = get_object_or_404(
                visible_notifications(request.user)
                .select_for_update(of=("self",))
                .select_related("event", "event__receipt"),
                pk=notification_id,
            )
            if notice.read_at is None:
                notice.read_at = timezone.now()
                notice.save(update_fields=["read_at"])
            with translation.override(language_for(request.user)):
                return Response(NotificationSerializer(notice).data)


class NotificationReadAllView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ReadAllSerializer
    throttle_scope = "cart"

    @extend_schema(responses=UnreadSerializer)
    @transaction.atomic
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lock_access(request.user)
        notices = visible_notifications(request.user).filter(read_at__isnull=True)
        # What arrived after the list was shown stays unread.
        notices.filter(pk__lte=serializer.validated_data["up_to"]).update(read_at=timezone.now())
        return Response({"unread": notices.count()})


class NotificationUnreadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UnreadSerializer

    def get(self, request, **kwargs):
        notices = visible_notifications(request.user)
        return Response({"unread": notices.filter(read_at__isnull=True).count()})


class NotificationPreferenceView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationPreferenceSerializer
    throttle_scope = "cart"

    def get(self, request, **kwargs):
        # Without a saved row every kind is on, which is what the defaults say.
        preference = SupportPreference.objects.filter(
            owner=request.user
        ).first() or SupportPreference(owner=request.user)
        return Response(self.get_serializer(preference).data)

    def patch(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preference = update_preferences(request.user, **serializer.validated_data)
        return Response(self.get_serializer(preference).data)
