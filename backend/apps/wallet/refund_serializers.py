from rest_framework import serializers

from .models import RefundAttempt, RefundDestination, RefundPart, RefundRequest
from .serializers import MinorUnitsField, PositiveMinorUnitsField, TransferReferenceField


class RefundAmountSerializer(serializers.Serializer):
    amount_minor = PositiveMinorUnitsField()


class RefundConfirmSerializer(serializers.Serializer):
    preview_id = serializers.UUIDField()


class RefundDestinationInputSerializer(serializers.Serializer):
    transfer_reference = TransferReferenceField()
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

    class Meta(RefundPartSerializer.Meta):
        fields = RefundPartSerializer.Meta.fields + ("destination",)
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

    class Meta(RefundSerializer.Meta):
        fields = RefundSerializer.Meta.fields + ("parts",)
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


class RefundSourceSerializer(serializers.Serializer):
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
