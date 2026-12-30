from django.db import transaction
from django.db.models import Count, Min, Q
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import has_grant, lock_access

from .models import Delivery, DeliveryReconciliation
from .review import match_delivery, resend_delivery
from .serializers import (
    DeliveryDetailSerializer,
    DeliverySerializer,
    DeliveryStatusSerializer,
    MatchSerializer,
    ReconciliationSerializer,
    ResendSerializer,
)


class DeliveryListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeliverySerializer
    queryset = Delivery.objects.none()

    def get_queryset(self):
        if not has_grant(self.request.user, "notifications.review"):
            raise PermissionDenied("An explicit delivery-review grant is required.")
        return Delivery.objects.select_related("notification__event").order_by("-due_at", "-pk")


class DeliveryDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeliveryDetailSerializer
    lookup_url_kwarg = "delivery_id"
    queryset = Delivery.objects.none()

    def get_queryset(self):
        if not has_grant(self.request.user, "notifications.review"):
            raise PermissionDenied("An explicit delivery-review grant is required.")
        return Delivery.objects.select_related("notification__event").prefetch_related("history")


class DeliveryMatchesView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ReconciliationSerializer
    queryset = DeliveryReconciliation.objects.none()

    def get_queryset(self):
        if not has_grant(self.request.user, "notifications.review"):
            raise PermissionDenied("An explicit delivery-review grant is required.")
        return DeliveryReconciliation.objects.filter(
            attempt__delivery_id=self.kwargs["delivery_id"]
        ).order_by("-created_at", "-pk")


class DeliveryMatchView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MatchSerializer
    throttle_scope = "cart"

    @extend_schema(responses=DeliverySerializer)
    def post(self, request, delivery_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delivery = match_delivery(request.user, delivery_id, **serializer.validated_data)
        return Response(DeliverySerializer(delivery).data)


class DeliveryResendView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ResendSerializer
    throttle_scope = "cart"

    @extend_schema(responses=DeliverySerializer)
    def post(self, request, delivery_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delivery = resend_delivery(request.user, delivery_id, serializer.validated_data["reason"])
        return Response(DeliverySerializer(delivery).data)


class DeliveryStatusView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DeliveryStatusSerializer

    def get(self, request, **kwargs):
        with transaction.atomic():
            lock_access(request.user, "notifications.review")
            values = Delivery.objects.aggregate(
                pending=Count("pk", filter=Q(state__in=["pending", "queued"])),
                unknown=Count("pk", filter=Q(state="unknown")),
                needs_review=Count("pk", filter=Q(state="needs_review")),
                oldest_due_at=Min("due_at", filter=Q(state__in=["pending", "queued"])),
            )
        return Response(values)
