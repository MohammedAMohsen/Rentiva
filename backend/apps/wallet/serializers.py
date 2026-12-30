from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .ledger import MAX_MINOR, validate_positive_minor
from .models import LedgerEntry, TopUpRequest, TransferReview
from .references import clean_reference
from .services import REFERENCE_PATTERN, proof_descriptor
from .topup_channels import channel_details


@extend_schema_field(OpenApiTypes.STR)
class MinorUnitsField(serializers.BigIntegerField):
    def __init__(self, **kwargs):
        super().__init__(coerce_to_string=True, **kwargs)


class PositiveMinorUnitsField(MinorUnitsField):
    def to_internal_value(self, data):
        if not isinstance(data, str) or not (
            1 <= len(data) <= 19 and data.isascii() and data.isdecimal()
        ):
            raise serializers.ValidationError("Use a string of decimal digits in minor units.")
        amount = int(data)
        validate_positive_minor(amount)
        return amount


class TransferReferenceField(serializers.RegexField):
    def __init__(self, **kwargs):
        super().__init__(REFERENCE_PATTERN, trim_whitespace=False, max_length=120, **kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError("Use a string for the transfer reference.")
        return super().to_internal_value(data)


class BankReferenceField(TransferReferenceField):
    """Accept the reference as people copy it, and keep one clean form."""

    def to_internal_value(self, data):
        return super().to_internal_value(clean_reference(data) if isinstance(data, str) else data)


class WalletSerializer(serializers.Serializer):
    currency = serializers.CharField(allow_null=True, read_only=True)
    exponent = serializers.IntegerField(allow_null=True, read_only=True)
    available_minor = MinorUnitsField(read_only=True)
    held_minor = MinorUnitsField(read_only=True)


class LedgerEntrySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    delta_available = MinorUnitsField(read_only=True)
    delta_held = MinorUnitsField(read_only=True)
    original_entry_id = serializers.UUIDField(
        source="original_entry.public_id", read_only=True, allow_null=True
    )

    class Meta:
        model = LedgerEntry
        fields = ("id", "kind", "delta_available", "delta_held", "original_entry_id", "created_at")
        read_only_fields = fields


class TopUpChannelSerializer(serializers.Serializer):
    id = serializers.UUIDField(allow_null=True, read_only=True)
    institution = serializers.CharField(read_only=True)
    institution_name = serializers.CharField(read_only=True)
    receiving_account = serializers.CharField(read_only=True)
    beneficiary = serializers.CharField(read_only=True)


class TopUpChannelSettingsSerializer(serializers.Serializer):
    expected_channel_id = serializers.UUIDField(allow_null=True)
    institution = serializers.RegexField(r"\A[a-z0-9][a-z0-9-]{0,39}\Z")
    institution_name = serializers.CharField(max_length=100)
    receiving_account = serializers.RegexField(r"\A[a-z0-9][a-z0-9._/-]{0,39}\Z")
    beneficiary = serializers.CharField(max_length=120)


class TopUpInstructionsSerializer(serializers.Serializer):
    channel = TopUpChannelSerializer(allow_null=True, read_only=True)


class ReviewAndApproveTopUpSerializer(serializers.Serializer):
    previous_review_id = serializers.UUIDField(allow_null=True, default=None)
    reference = BankReferenceField()
    amount_minor = PositiveMinorUnitsField()
    transferred_on = serializers.DateField()
    customer_confirmed = serializers.BooleanField(default=False)
    note = serializers.CharField(max_length=500, allow_blank=True, default="")


class TopUpSubmitSerializer(serializers.Serializer):
    channel_id = serializers.UUIDField(allow_null=True, required=False)
    evidence_id = serializers.UUIDField()
    requested_minor = PositiveMinorUnitsField()
    submitted_reference = BankReferenceField()


class MatchTransferSerializer(serializers.Serializer):
    previous_review_id = serializers.UUIDField(allow_null=True, default=None)
    institution = serializers.CharField(max_length=40)
    receiving_account = serializers.CharField(max_length=40, trim_whitespace=False)
    currency = serializers.RegexField(r"\A[A-Z]{3}\Z", trim_whitespace=False)
    reference = BankReferenceField(allow_blank=True, default="")
    amount_minor = PositiveMinorUnitsField(allow_null=True, default=None)
    transferred_on = serializers.DateField(allow_null=True, default=None)
    customer_confirmed = serializers.BooleanField(default=False)
    note = serializers.CharField(max_length=500, allow_blank=True, default="")


class ApproveTopUpSerializer(serializers.Serializer):
    review_id = serializers.UUIDField()


class TopUpReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class TopUpCorrectionSerializer(TopUpReasonSerializer):
    expected_deductible_minor = MinorUnitsField(min_value=0, max_value=MAX_MINOR, required=False)


class TopUpCorrectionPreviewSerializer(serializers.Serializer):
    deductible_minor = MinorUnitsField(read_only=True)
    held_minor = MinorUnitsField(read_only=True)
    remainder_minor = MinorUnitsField(read_only=True)


class ProofDescriptorSerializer(serializers.Serializer):
    download_url = serializers.CharField(read_only=True)
    download_reference = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class TopUpSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    requested_minor = MinorUnitsField(read_only=True)
    verified_minor = MinorUnitsField(
        source="verified_transfer.amount_minor", read_only=True, allow_null=True
    )
    currency = serializers.CharField(source="wallet.currency", read_only=True)
    exponent = serializers.IntegerField(source="wallet.exponent", read_only=True)

    class Meta:
        model = TopUpRequest
        fields = (
            "id",
            "state",
            "requested_minor",
            "verified_minor",
            "currency",
            "exponent",
            "submitted_reference",
            "rejection_reason",
            "created_at",
            "closed_at",
        )
        read_only_fields = fields


class TopUpDetailSerializer(TopUpSerializer):
    channel = serializers.SerializerMethodField()
    review_status = serializers.SerializerMethodField()
    proof = serializers.SerializerMethodField()
    reversed_minor = MinorUnitsField(
        source="correction.reversed_minor", read_only=True, allow_null=True
    )
    correction_remainder_minor = MinorUnitsField(
        source="correction.remainder_minor", read_only=True, allow_null=True
    )

    class Meta(TopUpSerializer.Meta):
        fields = TopUpSerializer.Meta.fields + (
            "channel",
            "review_status",
            "proof",
            "reversed_minor",
            "correction_remainder_minor",
        )
        read_only_fields = fields

    @extend_schema_field(TopUpChannelSerializer)
    def get_channel(self, instance):
        return channel_details(instance.channel)

    @extend_schema_field(serializers.ChoiceField(
        choices=["waiting_for_transfer", "customer_confirmation_required"], allow_null=True,
    ))
    def get_review_status(self, instance):
        if instance.state != TopUpRequest.State.NEEDS_MATCHING:
            return None
        review = instance.reviews.first()
        channel = channel_details(instance.channel)
        if (
            review and review.reference and review.amount_minor and review.transferred_on
            and review.currency == instance.wallet.currency
            and review.institution == channel["institution"]
            and review.receiving_account == channel["receiving_account"]
        ):
            return "customer_confirmation_required"
        return "waiting_for_transfer"

    @extend_schema_field(ProofDescriptorSerializer(allow_null=True))
    def get_proof(self, instance):
        request = self.context["request"]
        return proof_descriptor(instance, request.user, version=request.version)


class TransferReviewSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    amount_minor = MinorUnitsField(read_only=True, allow_null=True)

    class Meta:
        model = TransferReview
        fields = (
            "id",
            "institution",
            "receiving_account",
            "reference",
            "currency",
            "amount_minor",
            "transferred_on",
            "customer_confirmed",
            "note",
            "matched",
            "reviewed_at",
        )
        read_only_fields = fields


class StaffTopUpDetailSerializer(TopUpDetailSerializer):
    customer_email = serializers.EmailField(source="wallet.owner.email", read_only=True)
    review = serializers.SerializerMethodField()
    correction_reason = serializers.CharField(
        source="correction.reason", read_only=True, allow_null=True
    )

    class Meta(TopUpDetailSerializer.Meta):
        fields = TopUpDetailSerializer.Meta.fields + (
            "customer_email",
            "review",
            "correction_reason",
        )
        read_only_fields = fields

    @extend_schema_field(TransferReviewSerializer(allow_null=True))
    def get_review(self, instance):
        review = instance.reviews.first()
        return TransferReviewSerializer(review).data if review else None
