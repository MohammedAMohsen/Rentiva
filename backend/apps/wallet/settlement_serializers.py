from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .ledger import MAX_MINOR
from .models import (
    Dispute,
    DisputeReview,
    IndependentSettlement,
    SettlementDecision,
    SettlementLine,
    SettlementMovement,
    SettlementRevision,
)
from .serializers import MinorUnitsField, PositiveMinorUnitsField


class ClaimLineInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["damaged", "missing"])
    amount_minor = PositiveMinorUnitsField()
    rationale = serializers.CharField(max_length=500)
    evidence = serializers.ListField(child=serializers.UUIDField(), max_length=8, default=list)


class SettlementOperationQuerySerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["publish", "dispute", "decide"])


class SettlementOperationSerializer(serializers.Serializer):
    action = serializers.CharField()
    result_ref = serializers.UUIDField()
    case_id = serializers.UUIDField()
    revision_id = serializers.UUIDField()


class PublishSettlementSerializer(serializers.Serializer):
    booking_id = serializers.UUIDField()
    allocation_id = serializers.IntegerField(min_value=1, max_value=MAX_MINOR)
    expected_revision = serializers.IntegerField(min_value=0, max_value=2**31 - 1)
    reason = serializers.CharField(max_length=500)
    inspection_id = serializers.UUIDField(required=False)
    lines = ClaimLineInputSerializer(many=True, max_length=2)


class DisputedLineSerializer(serializers.Serializer):
    line_id = serializers.UUIDField()
    amount_minor = PositiveMinorUnitsField()


class DisputeInputSerializer(serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500)
    lines = DisputedLineSerializer(many=True, min_length=1, max_length=3)


class DecisionInputSerializer(serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=1)
    assessed_minor = MinorUnitsField(min_value=0, max_value=MAX_MINOR)
    rationale = serializers.CharField(max_length=500)
    resolved_disputes = serializers.ListField(child=serializers.UUIDField(), max_length=100)


class SettlementEvidenceSerializer(serializers.Serializer):
    file_id = serializers.UUIDField(read_only=True)
    inspection_id = serializers.UUIDField(read_only=True)


class SettlementLineSerializer(serializers.ModelSerializer):
    amount_minor = MinorUnitsField(read_only=True)
    evidence = SettlementEvidenceSerializer(source="evidence_rows", many=True, read_only=True)

    class Meta:
        model = SettlementLine
        fields = ("id", "kind", "amount_minor", "rationale", "facts", "evidence")
        read_only_fields = fields


class DisputeSerializer(serializers.ModelSerializer):
    amount_minor = MinorUnitsField(read_only=True)
    settlement_revision = serializers.UUIDField(source="revision_id", read_only=True)

    class Meta:
        model = Dispute
        fields = (
            "id",
            "settlement_revision",
            "amount_minor",
            "lines",
            "reason",
            "created_at",
            "resolved_at",
        )
        read_only_fields = fields


class DecisionSerializer(serializers.ModelSerializer):
    assessed_minor = MinorUnitsField(read_only=True)
    settlement_revision = serializers.UUIDField(source="revision_id", read_only=True)

    class Meta:
        model = SettlementDecision
        fields = ("id", "settlement_revision", "assessed_minor", "rationale", "decided_at")
        read_only_fields = fields


class IndependentSerializer(serializers.ModelSerializer):
    amount_minor = MinorUnitsField(read_only=True)
    collected_minor = MinorUnitsField(read_only=True)

    class Meta:
        model = IndependentSettlement
        fields = (
            "originating_revision_id",
            "current_assessment_revision_id",
            "amount_minor",
            "collected_minor",
            "state",
        )
        read_only_fields = fields


class SettlementSummarySerializer(serializers.ModelSerializer):
    case_id = serializers.UUIDField(read_only=True)
    revision = serializers.IntegerField(source="sequence", read_only=True)
    current_revision = serializers.UUIDField(source="case.current_revision_id", read_only=True)
    booking_id = serializers.UUIDField(source="case.booking_id", read_only=True)
    booking_number = serializers.CharField(source="case.booking.number", read_only=True)
    allocation_id = serializers.IntegerField(source="case.allocation_id", read_only=True)
    currency = serializers.CharField(
        source="case.booking.current_revision.currency", read_only=True
    )
    currency_exponent = serializers.IntegerField(
        source="case.booking.current_revision.currency_exponent", read_only=True
    )
    total_minor = MinorUnitsField(read_only=True)
    held_minor = MinorUnitsField(read_only=True)
    independent_minor = MinorUnitsField(read_only=True)

    class Meta:
        model = SettlementRevision
        fields = (
            "id",
            "case_id",
            "booking_id",
            "booking_number",
            "allocation_id",
            "revision",
            "current_revision",
            "previous_revision_id",
            "published_at",
            "deadline_exclusive_at",
            "deadline_local_date",
            "timezone",
            "currency",
            "currency_exponent",
            "total_minor",
            "held_minor",
            "independent_minor",
            "review_due",
        )
        read_only_fields = fields


class DisputeReviewSerializer(serializers.ModelSerializer):
    dispute = DisputeSerializer(read_only=True)

    class Meta:
        model = DisputeReview
        fields = ("dispute_id", "reviewed_revision_id", "decision_id", "dispute")
        read_only_fields = fields


class SettlementMovementSerializer(serializers.ModelSerializer):
    entry_id = serializers.UUIDField(source="entry.public_id", read_only=True)
    kind = serializers.CharField(source="entry.kind", read_only=True)
    delta_available = MinorUnitsField(source="entry.delta_available", read_only=True)
    delta_held = MinorUnitsField(source="entry.delta_held", read_only=True)

    class Meta:
        model = SettlementMovement
        fields = ("entry_id", "revision_id", "decision_id", "kind", "delta_available", "delta_held")
        read_only_fields = fields


class SettlementDetailSerializer(SettlementSummarySerializer):
    lines = SettlementLineSerializer(many=True, read_only=True)
    disputes = serializers.SerializerMethodField()

    @extend_schema_field(DisputeSerializer(many=True))
    def get_disputes(self, item):
        disputes = [
            review.dispute
            for review in item.disputereview_set.all()
            if review.dispute.revision_id == item.pk
        ]
        return DisputeSerializer(disputes, many=True).data

    decision = DecisionSerializer(read_only=True, allow_null=True)
    independent = IndependentSerializer(source="case.independent", read_only=True, allow_null=True)
    inspection_id = serializers.UUIDField(read_only=True)
    current_held_minor = MinorUnitsField(read_only=True)
    collected_minor = MinorUnitsField(read_only=True)
    dispute_reviews = DisputeReviewSerializer(source="disputereview_set", many=True, read_only=True)
    movements = SettlementMovementSerializer(many=True, read_only=True)

    class Meta(SettlementSummarySerializer.Meta):
        fields = (
            *SettlementSummarySerializer.Meta.fields,
            "reason",
            "inspection_id",
            "lines",
            "disputes",
            "decision",
            "independent",
            "current_held_minor",
            "collected_minor",
            "dispute_reviews",
            "movements",
        )
        read_only_fields = fields
