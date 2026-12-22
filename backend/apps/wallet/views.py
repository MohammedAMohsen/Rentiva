from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.operating import current_operating_version, isolated_topup_currency
from apps.accounts.permissions import CanManageFinance, CanManageSettings

from .models import LedgerEntry, TopUpRequest, Wallet
from .serializers import (
    ApproveTopUpSerializer,
    LedgerEntrySerializer,
    MatchTransferSerializer,
    ReviewAndApproveTopUpSerializer,
    StaffTopUpDetailSerializer,
    TopUpChannelSettingsSerializer,
    TopUpCorrectionPreviewSerializer,
    TopUpCorrectionSerializer,
    TopUpDetailSerializer,
    TopUpInstructionsSerializer,
    TopUpReasonSerializer,
    TopUpSerializer,
    TopUpSubmitSerializer,
    WalletSerializer,
)
from .services import (
    approve_topup,
    correct_topup,
    download_proof,
    match_transfer,
    preview_topup_correction,
    reject_topup,
    review_and_approve_topup,
    submit_topup,
)
from .topup_channels import channel_details, current_topup_channel, set_topup_channel


class WalletView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = WalletSerializer

    def get(self, request, **kwargs):
        wallet = Wallet.objects.filter(owner=request.user).first()
        if wallet is None:
            version = current_operating_version()
            currency = (version.configuration.get("currency") or {}) if version else {}
            wallet = {
                "currency": currency.get("code"),
                "exponent": currency.get("exponent"),
                "available_minor": 0,
                "held_minor": 0,
            }
        return Response(self.get_serializer(wallet).data)


class TopUpInstructionsView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TopUpInstructionsSerializer

    def get(self, request, **kwargs):
        channel = None
        if isolated_topup_currency(current_operating_version()):
            channel = channel_details(current_topup_channel())
        return Response(self.get_serializer({"channel": channel}).data)


class TopUpChannelSettingsView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageSettings]
    serializer_class = TopUpInstructionsSerializer

    def get(self, request, **kwargs):
        channel = current_topup_channel()
        return Response(self.get_serializer(
            {"channel": channel_details(channel) if channel else None}
        ).data)

    @extend_schema(request=TopUpChannelSettingsSerializer, responses=TopUpInstructionsSerializer)
    def put(self, request, **kwargs):
        serializer = TopUpChannelSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        channel = set_topup_channel(request.user, **serializer.validated_data)
        return Response(self.get_serializer({"channel": channel_details(channel)}).data)


class LedgerView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = LedgerEntrySerializer
    queryset = LedgerEntry.objects.none()

    def get_queryset(self):
        return LedgerEntry.objects.filter(wallet__owner=self.request.user.pk).select_related(
            "original_entry"
        )


@extend_schema_view(
    create=extend_schema(
        request=TopUpSubmitSerializer, responses={200: TopUpSerializer, 201: TopUpSerializer}
    ),
)
class TopUpViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TopUpSerializer
    queryset = TopUpRequest.objects.none()
    lookup_field = "public_id"
    lookup_url_kwarg = "topup_id"
    lookup_value_converter = "uuid"

    def get_queryset(self):
        queryset = TopUpRequest.objects.filter(wallet__owner=self.request.user.pk)
        queryset = queryset.select_related("wallet", "verified_transfer")
        if self.action == "retrieve":
            queryset = queryset.select_related("evidence", "correction", "channel")
        return queryset

    def get_serializer_class(self):
        return TopUpDetailSerializer if self.action == "retrieve" else TopUpSerializer

    def get_throttles(self):
        if self.action == "create":
            self.throttle_scope = "topup_submit"
        return super().get_throttles()

    def create(self, request, **kwargs):
        serializer = TopUpSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        topup, created = submit_topup(request.user, **serializer.validated_data)
        return Response(self.get_serializer(topup).data, status=201 if created else 200)


class StaffTopUpViewSet(viewsets.ReadOnlyModelViewSet):
    throttle_scope = None
    permission_classes = [IsAuthenticated, CanManageFinance]
    serializer_class = TopUpSerializer
    queryset = TopUpRequest.objects.select_related("wallet", "verified_transfer")
    lookup_field = "public_id"
    lookup_url_kwarg = "topup_id"
    lookup_value_converter = "uuid"
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ("state",)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != "list":
            queryset = queryset.select_related("wallet__owner", "evidence", "correction", "channel")
        return queryset

    def get_serializer_class(self):
        return TopUpSerializer if self.action == "list" else StaffTopUpDetailSerializer

    @extend_schema(request=MatchTransferSerializer, responses=StaffTopUpDetailSerializer)
    @action(detail=True, methods=["post"], throttle_scope="topup_review")
    def match(self, request, topup_id, **kwargs):
        serializer = MatchTransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        topup = match_transfer(request.user, topup_id, **serializer.validated_data)
        return Response(self.get_serializer(topup).data)

    @extend_schema(request=ReviewAndApproveTopUpSerializer, responses=StaffTopUpDetailSerializer)
    @action(
        detail=True, methods=["post"], throttle_scope="topup_review", url_path="review-and-approve"
    )
    def review_and_approve(self, request, topup_id, **kwargs):
        serializer = ReviewAndApproveTopUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        topup = review_and_approve_topup(request.user, topup_id, **serializer.validated_data)
        return Response(self.get_serializer(topup).data)

    @extend_schema(request=ApproveTopUpSerializer, responses=StaffTopUpDetailSerializer)
    @action(detail=True, methods=["post"], throttle_scope="topup_review")
    def approve(self, request, topup_id, **kwargs):
        serializer = ApproveTopUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        topup = approve_topup(request.user, topup_id, **serializer.validated_data)
        return Response(self.get_serializer(topup).data)

    @extend_schema(request=TopUpReasonSerializer, responses=StaffTopUpDetailSerializer)
    @action(detail=True, methods=["post"], throttle_scope="topup_review")
    def reject(self, request, topup_id, **kwargs):
        serializer = TopUpReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        topup = reject_topup(request.user, topup_id, **serializer.validated_data)
        return Response(self.get_serializer(topup).data)

    @extend_schema(responses=TopUpCorrectionPreviewSerializer)
    @action(detail=True, methods=["get"], url_path="correction-preview")
    def correction_preview(self, request, topup_id, **kwargs):
        preview = preview_topup_correction(request.user, topup_id)
        return Response(TopUpCorrectionPreviewSerializer(preview).data)

    @extend_schema(request=TopUpCorrectionSerializer, responses=StaffTopUpDetailSerializer)
    @action(detail=True, methods=["post"], throttle_scope="topup_review")
    def correct(self, request, topup_id, **kwargs):
        serializer = TopUpCorrectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        topup = correct_topup(request.user, topup_id, **serializer.validated_data)
        return Response(self.get_serializer(topup).data)


class TopUpProofView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter("X-File-Reference", str, OpenApiParameter.HEADER, required=True),
        ],
        responses={(200, "image/png"): bytes},
    )
    def get(self, request, topup_id, **kwargs):
        return download_proof(
            request.user, topup_id, request.headers.get("X-File-Reference", ""),
            staff_request=request,
        )
