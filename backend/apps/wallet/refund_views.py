from django.db import transaction
from django.db.models import Count, Prefetch, Sum
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.accounts.permissions import CanManageFinance

from .models import (
    FundingSource,
    RefundDestinationReview,
    RefundOperation,
    RefundPart,
    RefundRequest,
)
from .refund_destination_reviews import (
    authorize_destination_review,
    request_destination_review,
    review_rows,
)
from .refund_destinations import require_isolated_refunds, verify_refund_destination
from .refund_money import reconcile_refunds
from .refund_processing import (
    match_refund_part,
    reject_refund_part,
    report_refund_part,
    start_refund_part,
)
from .refund_serializers import (
    DestinationReviewSerializer,
    RefundAmountSerializer,
    RefundConfirmSerializer,
    RefundDestinationInputSerializer,
    RefundDestinationSerializer,
    RefundDetailSerializer,
    RefundMatchSerializer,
    RefundPreviewSerializer,
    RefundReasonSerializer,
    RefundReportSerializer,
    RefundSerializer,
    RefundSourceSerializer,
    RefundSummarySerializer,
    StaffDestinationReviewDetailSerializer,
    StaffDestinationReviewSerializer,
    StaffRefundDetailSerializer,
    StaffRefundPartSerializer,
    refund_source_row,
)
from .refunds import consent_refund, preview_refund, request_refund

REFUND_KEY = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)


def refund_details(queryset, *, staff=False):
    parts = RefundPart.objects.select_related("source", "destination", "attempt")
    if staff:
        queryset = queryset.select_related("wallet__owner")
        parts = parts.select_related("source__transfer__topup", "destination__payee")
    return queryset.select_related("wallet").prefetch_related(Prefetch("parts", queryset=parts))


@extend_schema_view(
    create=extend_schema(
        parameters=[REFUND_KEY],
        request=RefundConfirmSerializer,
        responses={200: RefundDetailSerializer, 201: RefundDetailSerializer},
    )
)
class RefundViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = RefundSerializer
    queryset = RefundRequest.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        queryset = RefundRequest.objects.filter(wallet__owner=self.request.user).select_related(
            "wallet"
        )
        return refund_details(queryset) if self.action != "list" else queryset

    def get_serializer_class(self):
        return RefundSerializer if self.action == "list" else RefundDetailSerializer

    def get_throttles(self):
        self.throttle_scope = (
            "refund_action"
            if self.action in ("create", "preview", "repreview", "consent")
            else None
        )
        return super().get_throttles()

    def create(self, request, **kwargs):
        serializer = RefundConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refund, created = request_refund(
            request.user, request.headers.get("Idempotency-Key"), **serializer.validated_data
        )
        return Response(
            self.get_serializer(
                refund_details(RefundRequest.objects.filter(pk=refund.pk)).get()
            ).data,
            status=201 if created else 200,
        )

    @extend_schema(request=RefundAmountSerializer, responses=RefundPreviewSerializer)
    @action(detail=False, methods=["post"])
    def preview(self, request, **kwargs):
        serializer = RefundAmountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(preview_refund(request.user, **serializer.validated_data))

    @extend_schema(
        operation_id="refund_destination_repreview",
        request=serializers.Serializer,
        responses=RefundPreviewSerializer,
    )
    @action(detail=True, methods=["post"], url_path="preview")
    def repreview(self, request, pk, **kwargs):
        return Response(preview_refund(request.user, refund_id=pk))

    @extend_schema(
        parameters=[REFUND_KEY], request=RefundConfirmSerializer, responses=RefundDetailSerializer
    )
    @action(detail=True, methods=["post"])
    def consent(self, request, pk, **kwargs):
        serializer = RefundConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        consent_refund(
            request.user, request.headers.get("Idempotency-Key"), pk, **serializer.validated_data
        )
        return Response(self.get_serializer(self.get_object()).data)


class StaffRefundViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = RefundSerializer
    lookup_value_converter = "uuid"
    queryset = RefundRequest.objects.select_related("wallet")

    def get_queryset(self):
        queryset = super().get_queryset()
        return refund_details(queryset, staff=True) if self.action == "retrieve" else queryset

    def get_serializer_class(self):
        return RefundSerializer if self.action == "list" else StaffRefundDetailSerializer


class RefundDestinationView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = RefundDestinationInputSerializer
    throttle_scope = "refund_action"

    @extend_schema(responses=RefundDestinationSerializer)
    def post(self, request, source_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        destination = verify_refund_destination(
            request.user, source_id, **serializer.validated_data
        )
        return Response(RefundDestinationSerializer(destination).data)


class StaffRefundPartViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = StaffRefundPartSerializer
    queryset = RefundPart.objects.none()
    lookup_value_converter = "uuid"
    throttle_scope = "refund_action"

    @extend_schema(
        parameters=[REFUND_KEY], request=serializers.Serializer, responses=StaffRefundPartSerializer
    )
    @action(detail=True, methods=["post"])
    def start(self, request, pk, **kwargs):
        return Response(
            self.get_serializer(
                start_refund_part(request.user, request.headers.get("Idempotency-Key"), pk)
            ).data
        )

    @extend_schema(
        parameters=[REFUND_KEY], request=RefundReportSerializer, responses=StaffRefundPartSerializer
    )
    @action(detail=True, methods=["post"])
    def report(self, request, pk, **kwargs):
        serializer = RefundReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            self.get_serializer(
                report_refund_part(
                    request.user,
                    request.headers.get("Idempotency-Key"),
                    pk,
                    **serializer.validated_data,
                )
            ).data
        )

    @extend_schema(
        parameters=[REFUND_KEY], request=RefundMatchSerializer, responses=StaffRefundPartSerializer
    )
    @action(detail=True, methods=["post"])
    def match(self, request, pk, **kwargs):
        serializer = RefundMatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            self.get_serializer(
                match_refund_part(
                    request.user,
                    request.headers.get("Idempotency-Key"),
                    pk,
                    **serializer.validated_data,
                )
            ).data
        )

    @extend_schema(
        parameters=[REFUND_KEY], request=RefundReasonSerializer, responses=StaffRefundPartSerializer
    )
    @action(detail=True, methods=["post"])
    def reject(self, request, pk, **kwargs):
        serializer = RefundReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            self.get_serializer(
                reject_refund_part(
                    request.user,
                    request.headers.get("Idempotency-Key"),
                    pk,
                    **serializer.validated_data,
                )
            ).data
        )


class RefundOperationView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RefundDetailSerializer

    @extend_schema(parameters=[OpenApiParameter("action", str, required=True)])
    @transaction.atomic
    def get(self, request, key, **kwargs):
        action_name = request.query_params.get("action")
        if action_name not in ("request", "consent", "start", "report", "match", "reject"):
            raise serializers.ValidationError({"action": "Choose a supported refund action."})
        staff = action_name not in ("request", "consent")
        lock_access(request.user, "finance" if staff else None)
        if staff:
            from apps.accounts.staff_portal_access import require_staff_portal

            require_staff_portal(request, request.user, request.auth)
        operation = get_object_or_404(
            RefundOperation, actor=request.user, action=action_name, key=key, refund__isnull=False
        )
        query = refund_details(RefundRequest.objects.filter(pk=operation.refund_id), staff=staff)
        if not staff:
            query = query.filter(wallet__owner=request.user)
        output = StaffRefundDetailSerializer if staff else RefundDetailSerializer
        return Response(output(query.get()).data)


class RefundFinanceReportView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = RefundSummarySerializer
    throttle_scope = "refund_action"

    @extend_schema(
        parameters=[OpenApiParameter("export", bool), OpenApiParameter("reconcile", bool)],
        responses={200: RefundSummarySerializer},
    )
    @transaction.atomic
    def get(self, request, **kwargs):
        export = request.query_params.get("export") == "true"
        access = lock_access(request.user, "finance")
        if export and "finance.export" not in access.grants:
            raise PermissionDenied("Export requires an explicit finance.export grant.")
        # This grant covers the company's financial queue; aggregation starts in that scope.
        queryset = RefundPart.objects.all()
        if request.query_params.get("reconcile") == "true":
            for wallet_id in (
                RefundRequest.objects.order_by("wallet_id")
                .values_list("wallet_id", flat=True)
                .distinct()
            ):
                reconcile_refunds(wallet_id)
        rows = list(
            queryset.order_by("refund__wallet__currency", "state")
            .values("refund__wallet__currency", "state")
            .annotate(count=Count("id"), amount_minor=Sum("amount_minor"))
        )
        for row in rows:
            row["currency"] = row.pop("refund__wallet__currency")
            row["amount_minor"] = str(row["amount_minor"])
        if export:
            AuditEvent.objects.create(
                actor=request.user, action="refund.export", object_ref="refund-summary"
            )
        return Response(
            {"results": rows, "reconciled": request.query_params.get("reconcile") == "true"}
        )


class RefundSourceView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = RefundSourceSerializer
    queryset = FundingSource.objects.none()

    def get(self, request, **kwargs):
        from .models import RefundDestination

        sources = FundingSource.objects.select_related("transfer__topup").order_by(
            "available_since", "id"
        )
        page = self.paginate_queryset(sources)
        destinations = {
            row.payee.source_id: row
            for row in RefundDestination.objects.filter(payee__source__in=page)
            .select_related("payee")
            .order_by("payee_id", "-version")
            .distinct("payee_id")
        }
        rows = [refund_source_row(source, destinations.get(source.pk)) for source in page]
        return self.get_paginated_response(self.get_serializer(rows, many=True).data)


@extend_schema_view(
    create=extend_schema(
        request=RefundAmountSerializer,
        responses={200: DestinationReviewSerializer, 201: DestinationReviewSerializer},
    )
)
class DestinationReviewViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = DestinationReviewSerializer
    queryset = RefundDestinationReview.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        require_isolated_refunds()
        return review_rows().filter(wallet__owner=self.request.user)

    def get_throttles(self):
        self.throttle_scope = "refund_action" if self.action in ("create", "authorize") else None
        return super().get_throttles()

    def create(self, request, **kwargs):
        serializer = RefundAmountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review, created = request_destination_review(request.user, **serializer.validated_data)
        return Response(self.get_serializer(review).data, status=201 if created else 200)

    @extend_schema(
        request=RefundConfirmSerializer,
        responses={200: DestinationReviewSerializer, 201: DestinationReviewSerializer},
    )
    @action(detail=False, methods=["post"])
    def authorize(self, request, **kwargs):
        serializer = RefundConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review, created = authorize_destination_review(request.user, **serializer.validated_data)
        return Response(self.get_serializer(review).data, status=201 if created else 200)


class StaffDestinationReviewViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = StaffDestinationReviewSerializer
    queryset = RefundDestinationReview.objects.none()
    lookup_value_converter = "uuid"

    def get_queryset(self):
        require_isolated_refunds()
        queryset = review_rows().select_related("wallet__owner")
        return queryset.filter(state="needs_review") if self.action == "list" else queryset

    def get_serializer_class(self):
        if self.action == "retrieve":
            return StaffDestinationReviewDetailSerializer
        return self.serializer_class
