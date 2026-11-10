from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import CanOperate

from .booking_serializers import BookingResultSerializer
from .change_serializers import (
    BookingChangePreviewSerializer,
    ChangeCommitSerializer,
    ChangeConflictSerializer,
    ChangePreviewRequestSerializer,
    CompanyInabilityResultSerializer,
    CompanyInabilitySerializer,
    CopiedBookingSerializer,
    CopyBookingConflictSerializer,
    CopyBookingSerializer,
)
from .changes import commit_change, company_inability, preview_change
from .copy_booking import copy_booking

IDEMPOTENCY_KEY = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)


class BookingPreviewView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "quote"
    serializer_class = ChangePreviewRequestSerializer

    @extend_schema(responses={200: BookingChangePreviewSerializer, 409: ChangeConflictSerializer})
    def post(self, request, booking_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preview = preview_change(
            request.user,
            booking_id,
            serializer.validated_data["revision"],
            serializer.validated_data["action"],
            serializer.requested(),
        )
        return Response(BookingChangePreviewSerializer(preview).data)


class BookingChangeView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "booking_confirm"
    serializer_class = ChangeCommitSerializer

    @extend_schema(
        parameters=[IDEMPOTENCY_KEY],
        responses={
            200: BookingResultSerializer,
            201: BookingResultSerializer,
            409: ChangeConflictSerializer,
        },
    )
    def post(self, request, booking_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result, created = commit_change(
            request.user,
            booking_id,
            serializer.validated_data["preview_id"],
            request.headers.get("Idempotency-Key"),
        )
        return Response(BookingResultSerializer(result).data, status=201 if created else 200)


class CompanyInabilityView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanOperate]
    throttle_scope = "booking_confirm"
    serializer_class = CompanyInabilitySerializer

    @extend_schema(
        parameters=[IDEMPOTENCY_KEY],
        responses={
            200: CompanyInabilityResultSerializer,
            201: CompanyInabilityResultSerializer,
            409: ChangeConflictSerializer,
        },
    )
    def post(self, request, booking_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result, created = company_inability(
            request.user,
            booking_id,
            serializer.validated_data["revision"],
            serializer.requested(),
            request.headers.get("Idempotency-Key"),
        )
        return Response(
            CompanyInabilityResultSerializer(result).data, status=201 if created else 200
        )


class CopyBookingView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "cart"
    serializer_class = CopyBookingSerializer

    @extend_schema(responses={200: CopiedBookingSerializer, 409: CopyBookingConflictSerializer})
    def post(self, request, booking_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = copy_booking(
            request.user,
            booking_id,
            data["cart_revision"],
            data.get("start_date"),
            data.get("end_date"),
        )
        return Response(CopiedBookingSerializer(result).data)
