from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import (
    RefundAttempt,
    RefundDestination,
    RefundDestinationReview,
    RefundPart,
    RefundRequest,
)
from .refund_destination_reviews import sources_to_review
from .serializers import (
    BankReferenceField,
    MinorUnitsField,
    PositiveMinorUnitsField,
    TransferReferenceField,
)


class RefundAmountSerializer(serializers.Serializer):
    amount_minor = PositiveMinorUnitsField()


class RefundConfirmSerializer(serializers.Serializer):
    preview_id = serializers.UUIDField()


class RefundDestinationInputSerializer(serializers.Serializer):
    transfer_reference = BankReferenceField()
    payer_reference = TransferReferenceField()
    account = TransferReferenceField()
    verification_reference = TransferReferenceField()
    reason = serializers.CharField(max_length=500)
    available = serializers.BooleanField(default=True)
    expected_version = serializers.IntegerField(min_value=0, max_value=2147483646)


class RefundDestinationSerializer(serializers.ModelSerializer):
    class Meta:
        model = RefundDestination
        fields = (
            "id",
            "version",
            "available",
            "account",
            "verification_reference",
            "reason",
            "created_at",
        )
        read_only_fields = fields


class RefundReportSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["sent", "unknown"])


class RefundMatchSerializer(serializers.Serializer):
    send_reference = serializers.UUIDField()
    amount_minor = PositiveMinorUnitsField()
    currency = serializers.RegexField(r"\A[A-Z]{3}\Z")
    destination_id = serializers.UUIDField()
    outcome = serializers.ChoiceField(choices=["complete", "unsent"])
    verification_reference = TransferReferenceField()
    reason = serializers.CharField(max_length=500)


class RefundReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class RefundAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = RefundAttempt
        fields = (
            "id",
            "send_reference",
            "destination_id",
            "started_at",
            "reported_outcome",
            "reported_at",
        )
        read_only_fields = fields


class RefundPartSerializer(serializers.ModelSerializer):
    amount_minor = MinorUnitsField(read_only=True)
    destination_version = serializers.IntegerField(source="destination.version", read_only=True)
    masked_destination = serializers.SerializerMethodField()
    attempt = RefundAttemptSerializer(read_only=True, allow_null=True)
    consent_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = RefundPart
        fields = (
            "id",
            "source_id",
            "amount_minor",
            "state",
            "destination_id",
            "destination_version",
            "masked_destination",
            "consent_id",
            "attempt",
            "reason",
            "closed_at",
        )
        read_only_fields = fields

    def get_masked_destination(self, obj) -> str:
        from .refund_destinations import masked_account

        return masked_account(obj.destination.account)


class StaffRefundPartSerializer(RefundPartSerializer):
    destination = RefundDestinationSerializer(read_only=True)
    payer_reference = serializers.CharField(
        source="destination.payee.payer_reference", read_only=True,
    )
    topup_id = serializers.UUIDField(source="source.transfer.topup.public_id", read_only=True)
    transfer_reference = serializers.CharField(
        source="source.transfer.canonical_reference", read_only=True,
    )

    class Meta(RefundPartSerializer.Meta):
        fields = RefundPartSerializer.Meta.fields + (
            "destination", "payer_reference", "topup_id", "transfer_reference",
        )
        read_only_fields = fields


class RefundSerializer(serializers.ModelSerializer):
    amount_minor = MinorUnitsField(read_only=True)
    currency = serializers.CharField(source="wallet.currency", read_only=True)
    exponent = serializers.IntegerField(source="wallet.exponent", read_only=True)

    class Meta:
        model = RefundRequest
        fields = ("id", "amount_minor", "currency", "exponent", "state", "created_at", "closed_at")
        read_only_fields = fields


class RefundDetailSerializer(RefundSerializer):
    parts = RefundPartSerializer(many=True, read_only=True)

    class Meta(RefundSerializer.Meta):
        fields = RefundSerializer.Meta.fields + ("parts",)
        read_only_fields = fields


class StaffRefundDetailSerializer(RefundSerializer):
    parts = StaffRefundPartSerializer(many=True, read_only=True)
    customer_email = serializers.EmailField(source="wallet.owner.email", read_only=True)

    class Meta(RefundSerializer.Meta):
        fields = RefundSerializer.Meta.fields + ("parts", "customer_email")
        read_only_fields = fields


class RefundPreviewPartSerializer(serializers.Serializer):
    source_id = serializers.IntegerField(read_only=True)
    part_id = serializers.UUIDField(read_only=True, allow_null=True)
    amount_minor = MinorUnitsField(read_only=True)
    destination_id = serializers.UUIDField(read_only=True)
    version = serializers.IntegerField(read_only=True)
    masked_destination = serializers.CharField(read_only=True)


class RefundPreviewSerializer(serializers.Serializer):
    state = serializers.CharField(read_only=True)
    preview_id = serializers.UUIDField(read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    exponent = serializers.IntegerField(read_only=True)
    amount_minor = MinorUnitsField(read_only=True)
    unverified_minor = MinorUnitsField(read_only=True)
    parts = RefundPreviewPartSerializer(many=True, read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    authorization_preview_id = serializers.UUIDField(read_only=True, allow_null=True)
    authorization_expires_at = serializers.DateTimeField(read_only=True, allow_null=True)


class RefundSourceSerializer(serializers.Serializer):
    topup_id = serializers.UUIDField(read_only=True)
    source_id = serializers.IntegerField(read_only=True)
    transfer_reference = serializers.CharField(read_only=True)
    available_minor = MinorUnitsField(read_only=True)
    held_minor = MinorUnitsField(read_only=True)
    state = serializers.CharField(read_only=True)
    destination = RefundDestinationSerializer(read_only=True, allow_null=True)


class RefundSummaryRowSerializer(serializers.Serializer):
    currency = serializers.CharField(read_only=True)
    state = serializers.CharField(read_only=True)
    count = serializers.IntegerField(read_only=True)
    amount_minor = MinorUnitsField(read_only=True)


class RefundSummarySerializer(serializers.Serializer):
    results = RefundSummaryRowSerializer(many=True, read_only=True)
    reconciled = serializers.BooleanField(read_only=True)


class DestinationReviewSerializer(serializers.ModelSerializer):
    currency = serializers.CharField(source="wallet.currency", read_only=True)
    exponent = serializers.IntegerField(source="wallet.exponent", read_only=True)
    amount_minor = MinorUnitsField(read_only=True)
    state = serializers.ChoiceField(
        choices=(
            "needs_review", "ready", "balance_changed", "destination_changed", "refund_requested",
        ),
        read_only=True,
    )
    authorized = serializers.SerializerMethodField()
    refund_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = RefundDestinationReview
        fields = (
            "id", "currency", "exponent", "amount_minor", "state", "authorized", "refund_id",
            "created_at",
        )
        read_only_fields = fields

    def get_authorized(self, review) -> bool:
        return review.authorization_id is not None


class StaffDestinationReviewSerializer(DestinationReviewSerializer):
    customer_email = serializers.EmailField(source="wallet.owner.email", read_only=True)

    class Meta(DestinationReviewSerializer.Meta):
        fields = DestinationReviewSerializer.Meta.fields + ("customer_email",)
        read_only_fields = fields


class StaffDestinationReviewDetailSerializer(StaffDestinationReviewSerializer):
    sources = serializers.SerializerMethodField()

    class Meta(StaffDestinationReviewSerializer.Meta):
        fields = StaffDestinationReviewSerializer.Meta.fields + ("sources",)
        read_only_fields = fields

    @extend_schema_field(RefundSourceSerializer(many=True))
    def get_sources(self, review):
        sources = sources_to_review(review)
        destinations = RefundDestination.objects.in_bulk(
            source.current_destination_id for source in sources if source.current_destination_id
        )
        return RefundSourceSerializer(
            [refund_source_row(source, destinations.get(source.current_destination_id))
             for source in sources],
            many=True,
        ).data


def refund_source_row(source, destination):
    return {
        "source_id": source.pk,
        "topup_id": source.transfer.topup.public_id,
        "transfer_reference": source.transfer.canonical_reference,
        "available_minor": source.available_minor,
        "held_minor": source.held_minor,
        "destination": destination,
        "state": "verified" if destination and destination.available else "needs_review",
    }
