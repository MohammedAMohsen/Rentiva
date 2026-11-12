from django.contrib.postgres.expressions import ArraySubquery
from django.db.models import BigIntegerField, F, OuterRef, Prefetch, Subquery, Sum
from django.db.models.functions import Coalesce, JSONObject
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import CanManageFinance
from apps.rentals.models import InspectionPhoto

from .models import (
    DisputeReview,
    FundAllocation,
    LedgerEntry,
    SettlementLine,
    SettlementMovement,
    SettlementRevision,
)
from .settlement_serializers import (
    DecisionInputSerializer,
    DecisionSerializer,
    DisputeInputSerializer,
    DisputeSerializer,
    PublishSettlementSerializer,
    SettlementDetailSerializer,
    SettlementOperationQuerySerializer,
    SettlementOperationSerializer,
    SettlementSummarySerializer,
)
from .settlements import (
    decide_settlement,
    dispute_settlement,
    publish_settlement,
    settlement_result,
)

KEY_HEADER = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)


def settlement_details(queryset):
    evidence = (
        InspectionPhoto.objects.filter(settlementline=OuterRef("pk"))
        .order_by("pk")
        .values(descriptor=JSONObject(file_id="file__public_id", inspection_id="inspection_id"))
    )
    lines = SettlementLine.objects.annotate(evidence_rows=ArraySubquery(evidence))
    original = (
        FundAllocation.objects.filter(
            entry__kind=LedgerEntry.Kind.HOLD,
            segment__slot_id=OuterRef("case__allocation__slot_id"),
        )
        .values("segment__slot_id")
        .annotate(total=Sum("amount_minor"))
        .values("total")
    )
    consumed = (
        FundAllocation.objects.filter(
            original_allocation__entry__kind=LedgerEntry.Kind.HOLD,
            original_allocation__segment__slot_id=OuterRef("case__allocation__slot_id"),
        )
        .values("original_allocation__segment__slot_id")
        .annotate(total=Sum("amount_minor"))
        .values("total")
    )
    collected = (
        LedgerEntry.objects.filter(
            settlementmovement__revision__case_id=OuterRef("case_id"),
            kind__in=[LedgerEntry.Kind.SETTLEMENT, LedgerEntry.Kind.SETTLEMENT_REFUND],
        )
        .order_by()
        .values("settlementmovement__revision__case_id")
        .annotate(total=-Sum("delta_held") - Sum("delta_available"))
        .values("total")
    )
    queryset = queryset.annotate(
        current_held_minor=Coalesce(Subquery(original), 0, output_field=BigIntegerField())
        - Coalesce(Subquery(consumed), 0, output_field=BigIntegerField()),
        collected_minor=Coalesce(Subquery(collected), 0, output_field=BigIntegerField()),
    )
    return queryset.select_related("inspection", "decision", "case__independent").prefetch_related(
        Prefetch("disputereview_set", queryset=DisputeReview.objects.select_related("dispute")),
        Prefetch("movements", queryset=SettlementMovement.objects.select_related("entry")),
        Prefetch("lines", queryset=lines),
    )


class SettlementViewSet(viewsets.ReadOnlyModelViewSet):
    throttle_scope = None
    permission_classes = [IsAuthenticated]
    serializer_class = SettlementSummarySerializer
    queryset = SettlementRevision.objects.none()
    lookup_field = "case_id"
    lookup_value_converter = "uuid"

    def get_queryset(self):
        queryset = (
            SettlementRevision.objects.filter(
                case__booking__customer=self.request.user,
                case__current_revision=F("pk"),
            )
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
            .order_by("-published_at", "-pk")
        )
        return settlement_details(queryset) if self.action != "list" else queryset

    def get_serializer_class(self):
        return SettlementSummarySerializer if self.action == "list" else SettlementDetailSerializer

    @extend_schema(
        request=DisputeInputSerializer, parameters=[KEY_HEADER], responses={201: DisputeSerializer}
    )
    @action(detail=True, methods=["post"], throttle_scope="settlement")
    def disputes(self, request, case_id, **kwargs):
        self.get_object()
        serializer = DisputeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dispute = dispute_settlement(
            request.user,
            request.headers.get("Idempotency-Key"),
            case_id,
            **serializer.validated_data,
        )
        return Response(DisputeSerializer(dispute).data, status=201)


class StaffSettlementViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = SettlementSummarySerializer
    queryset = SettlementRevision.objects.none()
    lookup_field = "case_id"
    lookup_value_converter = "uuid"
    throttle_scope = None

    def get_throttles(self):
        if self.action in ("create", "revise", "decide"):
            self.throttle_scope = "settlement"
        return super().get_throttles()

    def get_queryset(self):
        queryset = (
            SettlementRevision.objects.filter(case__current_revision=F("pk"))
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
            .order_by("-published_at", "-pk")
        )
        return settlement_details(queryset) if self.action != "list" else queryset

    def get_serializer_class(self):
        return SettlementSummarySerializer if self.action == "list" else SettlementDetailSerializer

    def _publish(self, request, *, case=None):
        serializer = PublishSettlementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        if case and (str(values["booking_id"]), values["allocation_id"]) != (
            str(case.booking_id),
            case.allocation_id,
        ):
            from rest_framework.exceptions import ValidationError

            raise ValidationError({"allocation_id": "Use the allocation of this case."})
        revision = publish_settlement(
            request.user, request.headers.get("Idempotency-Key"), **values
        )
        result = settlement_details(
            SettlementRevision.objects.select_related("case__booking__current_revision").defer(
                "case__booking__current_revision__agreement"
            )
        ).get(pk=revision.pk)
        return Response(SettlementDetailSerializer(result).data, status=201)

    @extend_schema(
        request=PublishSettlementSerializer,
        parameters=[KEY_HEADER],
        responses={201: SettlementDetailSerializer},
    )
    def create(self, request, **kwargs):
        return self._publish(request)

    @extend_schema(
        request=PublishSettlementSerializer,
        parameters=[KEY_HEADER],
        responses={201: SettlementDetailSerializer},
    )
    @action(detail=True, methods=["post"])
    def revise(self, request, case_id, **kwargs):
        return self._publish(request, case=self.get_object().case)

    @extend_schema(
        request=DecisionInputSerializer, parameters=[KEY_HEADER], responses=DecisionSerializer
    )
    @action(detail=True, methods=["post"])
    def decide(self, request, case_id, **kwargs):
        self.get_object()
        serializer = DecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        decision = decide_settlement(
            request.user,
            request.headers.get("Idempotency-Key"),
            case_id,
            **serializer.validated_data,
        )
        return Response(DecisionSerializer(decision).data)


class SettlementHistoryView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SettlementSummarySerializer
    queryset = SettlementRevision.objects.none()

    def get_queryset(self):
        return (
            SettlementRevision.objects.filter(
                case_id=self.kwargs["case_id"],
                case__booking__customer=self.request.user,
            )
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
            .order_by("-sequence")
        )


class SettlementHistoricalDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SettlementDetailSerializer
    queryset = SettlementRevision.objects.none()
    lookup_url_kwarg = "revision_id"

    def get_queryset(self):
        return settlement_details(
            SettlementRevision.objects.filter(
                case_id=self.kwargs["case_id"],
                case__booking__customer=self.request.user,
            )
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
        )


class SettlementOperationView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SettlementOperationSerializer

    @extend_schema(parameters=[SettlementOperationQuerySerializer])
    def get(self, request, key, **kwargs):
        query = SettlementOperationQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = settlement_result(request.user, key, query.validated_data["action"])
        return Response(self.get_serializer(result).data)


class StaffSettlementHistoryView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = SettlementSummarySerializer
    queryset = SettlementRevision.objects.none()

    def get_queryset(self):
        return (
            SettlementRevision.objects.filter(case_id=self.kwargs["case_id"])
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
            .order_by("-sequence")
        )


class StaffSettlementHistoricalDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = SettlementDetailSerializer
    queryset = SettlementRevision.objects.none()
    lookup_url_kwarg = "revision_id"

    def get_queryset(self):
        return settlement_details(
            SettlementRevision.objects.filter(
                case_id=self.kwargs["case_id"],
            )
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
        )
