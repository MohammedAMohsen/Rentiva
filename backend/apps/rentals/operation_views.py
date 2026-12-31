from datetime import time, timedelta

from django.db.models import Exists, F, Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.operating import current_operating_version
from apps.accounts.permissions import CanCloseEmergency, CanOperate
from apps.files.serializers import CatalogPreviewSerializer

from .calendar import RentalCalendar
from .changes import EXTENDABLE_BOOKINGS, OPEN_BOOKINGS
from .closures import (
    cancel_emergency_closure,
    closed_periods,
    current_closures,
    overlaps_saved_pickup,
    overlaps_saved_return,
    record_emergency_closure,
    saved_pickup_window,
)
from .inspection_photos import download_inspection_photo, inspection_photo_descriptor
from .models import Allocation, Booking, CapacityDemand, EmergencyClosure, OperationalIssue, Unit
from .operation_serializers import (
    BookingSearchSerializer,
    CalendarQuerySerializer,
    ClosureCancelSerializer,
    ClosureSerializer,
    ClosureWriteSerializer,
    HandoverSerializer,
    InspectionWriteSerializer,
    OperationalBookingSerializer,
    PickupCodeRequestSerializer,
    PickupCodeSerializer,
    PrepareSerializer,
    ReturnSerializer,
    StaffBookingListSerializer,
    StaffInspectionSerializer,
    StaffOperationalBookingSerializer,
)
from .operations import prepare_booking
from .pickup import handover_booking, issue_pickup_code
from .returns import inspect_return, receive_unit


def operations_schedule():
    now = timezone.now()
    version = current_operating_version()
    calendar = RentalCalendar.from_configuration(version.configuration if version else {})
    return now, calendar


def local_days(calendar, first, last):
    """Bound whole local days. Opening hours can change while older bookings remain."""
    return calendar.instant(first, time.min), calendar.instant(last + timedelta(days=1), time.min)


def threatened_bookings(now):
    """Bookings whose model lost capacity. The assignment service still proves feasibility."""
    unavailable = (
        Unit.objects.filter(
            Q(physical_state=Unit.State.MAINTENANCE)
            | Q(physical_state=Unit.State.INSPECTION, available_after__lte=now)
            | Q(physical_state=Unit.State.INSPECTION, available_after__isnull=True)
        )
        .order_by()
        .values("model_id")
    )
    late = (
        Allocation.objects.filter(
            active=True,
            handed_over_at__isnull=False,
            due_at__lte=now,
        )
        .order_by()
        .values("unit__model_id")
    )
    future = CapacityDemand.objects.filter(active=True, period__endswith__gt=now).order_by()
    return (
        future.filter(Q(model_id__in=unavailable) | Q(model_id__in=late))
        .values(
            "booking_id",
        )
        .union(
            future.filter(model__units__available_after__gt=F("period__startswith")).values(
                "booking_id",
            ),
            future.filter(
                model__units__blocks__cancelled_at__isnull=True,
                model__units__blocks__period__overlap=F("period"),
            ).values("booking_id"),
            future.filter(
                model__units__physical_state=Unit.State.RETIRED,
                model__units__retired_at__gte=F("booking__created_at"),
            ).values("booking_id"),
            all=True,
        )
    )


def closed_at_pickup():
    # The uncorrelated guard is explained in scheduled_bookings.
    return Exists(current_closures()) & overlaps_saved_pickup(current_closures())


def threatened_pickups(now):
    """Bookings not picked up yet that may not get their equipment."""
    return (
        Booking.objects.filter(state__in=OPEN_BOOKINGS, no_show_at__gt=now)
        .select_related("current_revision")
        .alias(saved_pickup_window=saved_pickup_window())
        .filter(Q(pk__in=threatened_bookings(now)) | closed_at_pickup())
        .order_by("current_revision__pickup_at", "pk")
    )


def scheduled_bookings(now):
    issues = OperationalIssue.objects.filter(closed_at__isnull=True).order_by().values("booking_id")
    # An uncorrelated guard avoids checking an empty closure table for every booking.
    # Keep it in the same SQL statement so a new closure is never hidden by a cached read.
    closure_risk = Exists(closed_periods()) & (
        (Q(state__in=OPEN_BOOKINGS) & overlaps_saved_pickup(closed_periods()))
        | (Q(state__in=(*OPEN_BOOKINGS, *EXTENDABLE_BOOKINGS)) & overlaps_saved_return())
    )
    return (
        Booking.objects.filter(current_revision__isnull=False)
        .select_related("current_revision")
        .alias(saved_pickup_window=saved_pickup_window())
        .annotate(
            at_risk=(
                Q(pk__in=threatened_bookings(now))
                | Q(pk__in=issues)
                | closure_risk
            )
        )
        .order_by("current_revision__pickup_at", "pk")
    )


class StaffBookingViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated, CanOperate]
    serializer_class = StaffOperationalBookingSerializer
    queryset = Booking.objects.select_related("current_revision").filter(
        current_revision__isnull=False
    )
    lookup_value_regex = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"

    def get_serializer_class(self):
        if self.action == "list":
            return StaffBookingListSerializer
        return StaffOperationalBookingSerializer

    def get_queryset(self):
        if self.action != "list":
            return super().get_queryset()
        search = BookingSearchSerializer(data=self.request.query_params)
        search.is_valid(raise_exception=True)
        return scheduled_bookings(timezone.now()).filter(**search.validated_data)

    @extend_schema(parameters=[BookingSearchSerializer])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(request=PrepareSerializer, responses=StaffOperationalBookingSerializer)
    @action(detail=True, methods=["post"])
    def prepare(self, request, pk, **kwargs):
        serializer = PrepareSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = prepare_booking(
            request.user, pk, serializer.validated_data["revision"], serializer.preparation()
        )
        return Response(self.get_serializer(booking).data)

    @extend_schema(request=HandoverSerializer, responses=StaffOperationalBookingSerializer)
    @action(detail=True, methods=["post"])
    def handover(self, request, pk, **kwargs):
        serializer = HandoverSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = handover_booking(
            request.user,
            pk,
            serializer.validated_data["revision"],
            serializer.validated_data["code"],
            serializer.validated_data["recipient_name"],
            serializer.validated_data["identity_checked"],
        )
        return Response(self.get_serializer(booking).data)

    @extend_schema(
        request=None,
        responses={200: ReturnSerializer, 201: ReturnSerializer},
        parameters=[OpenApiParameter("allocation_id", int, OpenApiParameter.PATH)],
    )
    @action(detail=True, methods=["post"], url_path=r"units/(?P<allocation_id>[0-9]{1,18})/return")
    def return_unit(self, request, pk, allocation_id, **kwargs):
        returned, created = receive_unit(request.user, pk, int(allocation_id))
        return Response(ReturnSerializer(returned).data, status=201 if created else 200)

    @extend_schema(
        request=InspectionWriteSerializer,
        responses={201: StaffInspectionSerializer},
        parameters=[OpenApiParameter("allocation_id", int, OpenApiParameter.PATH)],
    )
    @action(detail=True, methods=["post"], url_path=r"units/(?P<allocation_id>[0-9]{1,18})/inspect")
    def inspect(self, request, pk, allocation_id, **kwargs):
        serializer = InspectionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        inspected = inspect_return(request.user, pk, int(allocation_id), serializer.validated_data)
        return Response(StaffInspectionSerializer(inspected).data, status=201)


class OwnerOperationsView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = OperationalBookingSerializer
    lookup_url_kwarg = "booking_id"

    def get_queryset(self):
        return Booking.objects.select_related("current_revision").filter(customer=self.request.user)


class PickupCodeView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PickupCodeRequestSerializer
    throttle_scope = "booking_confirm"

    @extend_schema(responses={201: PickupCodeSerializer})
    def post(self, request, booking_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = issue_pickup_code(
            request.user,
            booking_id,
            serializer.validated_data["revision"],
            serializer.validated_data["prepared_at"],
            serializer.validated_data["acknowledge_condition"],
            recipient_name=serializer.validated_data.get("recipient_name", ""),
        )
        return Response(PickupCodeSerializer(code).data, status=201)


class StaffTodayView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, CanOperate]
    serializer_class = StaffBookingListSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Booking.objects.none()
        now, calendar = operations_schedule()
        day = now.astimezone(calendar.zone).date()
        start, end = local_days(calendar, day, day)
        return scheduled_bookings(now).filter(
            Q(current_revision__pickup_at__gte=start, current_revision__pickup_at__lt=end)
            | Q(current_revision__due_at__gte=start, current_revision__due_at__lt=end)
            | Q(at_risk=True)
        )


class StaffCalendarView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, CanOperate]
    serializer_class = StaffBookingListSerializer

    @extend_schema(parameters=[CalendarQuerySerializer])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Booking.objects.none()
        serializer = CalendarQuerySerializer(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        now, calendar = operations_schedule()
        dates = serializer.validated_data
        start, end = local_days(calendar, dates["start_date"], dates["end_date"])
        return scheduled_bookings(now).filter(
            current_revision__pickup_at__lt=end, current_revision__due_at__gte=start
        )


class EmergencyClosureView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, CanCloseEmergency]
    serializer_class = ClosureSerializer
    queryset = EmergencyClosure.objects.select_related("actor", "cancelled_by")

    @extend_schema(request=ClosureWriteSerializer, responses={201: ClosureSerializer})
    def post(self, request, **kwargs):
        serializer = ClosureWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        closure = record_emergency_closure(request.user, **serializer.validated_data)
        return Response(ClosureSerializer(closure).data, status=201)


class EmergencyClosureCancelView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanCloseEmergency]
    serializer_class = ClosureCancelSerializer

    @extend_schema(
        responses=ClosureSerializer,
        description=(
            "Withdraw a closure recorded by mistake, until the time it was to end. New "
            "bookings and handovers no longer see it. Hours that already passed stay "
            "closed for late fees and no-show. A closure that ended answers 409 "
            "closure_ended."
        ),
    )
    def post(self, request, closure_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        closure = cancel_emergency_closure(
            request.user, closure_id, serializer.validated_data["reason"]
        )
        return Response(ClosureSerializer(closure).data)


class InspectionPhotoReferenceView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CatalogPreviewSerializer

    def get(self, request, file_id, **kwargs):
        descriptor = inspection_photo_descriptor(request.user, file_id, request.version)
        return Response(self.get_serializer(descriptor).data)


class InspectionPhotoDownloadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CatalogPreviewSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("X-File-Reference", str, OpenApiParameter.HEADER, required=True)
        ],
        responses={(200, "image/png"): bytes},
    )
    def get(self, request, file_id, **kwargs):
        return download_inspection_photo(
            request.user,
            file_id,
            request.headers.get("X-File-Reference", ""),
        )
