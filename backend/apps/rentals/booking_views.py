from django.db.models import F
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import CanOperate

from .booking import booking_result, confirm_booking
from .booking_serializers import (
    BookingConfirmSerializer,
    BookingConflictSerializer,
    BookingOperationQuerySerializer,
    BookingSerializer,
    BookingSummarySerializer,
    PhoneQuoteCreateSerializer,
    PhoneQuoteReceiptSerializer,
)
from .cart_serializers import QuoteConflictSerializer, QuoteSummarySerializer
from .models import Quote, Revision
from .quotes import create_phone_quote


class PhoneQuoteView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanOperate]
    throttle_scope = "quote"
    serializer_class = PhoneQuoteCreateSerializer

    @extend_schema(responses={201: PhoneQuoteReceiptSerializer, 409: QuoteConflictSerializer})
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote = create_phone_quote(request.user, **serializer.validated_data)
        return Response(PhoneQuoteReceiptSerializer(quote).data, status=status.HTTP_201_CREATED)


class QuoteListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = QuoteSummarySerializer
    queryset = Quote.objects.none()

    def get_queryset(self):
        return (
            Quote.objects.filter(customer=self.request.user)
            .defer("agreement", "phone_lines")
            .order_by("-created_at", "-pk")
        )


def current_bookings(customer):
    return Revision.objects.filter(
        booking__customer=customer, booking__current_revision=F("pk")
    ).select_related("booking")


class BookingListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = BookingSummarySerializer
    queryset = Revision.objects.none()

    def get_queryset(self):
        return (
            current_bookings(self.request.user)
            .defer("agreement")
            .order_by("-booking__created_at", "-booking_id")
        )

    def get_throttles(self):
        if self.request.method == "POST":
            self.throttle_scope = "booking_confirm"
        return super().get_throttles()

    @extend_schema(
        request=BookingConfirmSerializer,
        parameters=[
            OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)
        ],
        responses={200: BookingSerializer, 201: BookingSerializer, 409: BookingConflictSerializer},
    )
    def post(self, request, **kwargs):
        serializer = BookingConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result, created = confirm_booking(
            request.user, **serializer.validated_data, key=request.headers.get("Idempotency-Key")
        )
        return Response(BookingSerializer(result).data, status=201 if created else 200)


class BookingDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = BookingSerializer
    queryset = Revision.objects.none()
    lookup_field = "booking_id"

    def get_queryset(self):
        return current_bookings(self.request.user).select_related("quote")


class BookingOperationView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = BookingSerializer

    @extend_schema(parameters=[BookingOperationQuerySerializer], responses=BookingSerializer)
    def get(self, request, key, **kwargs):
        query = BookingOperationQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(self.get_serializer(booking_result(request.user, key)).data)
