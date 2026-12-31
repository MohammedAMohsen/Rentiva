from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .cart import MAX_CART_LINES
from .cart_serializers import (
    AgreementSerializer,
    CartLineWriteSerializer,
    CartPricingSerializer,
    SavedAgreementSerializer,
)
from .change_serializers import ChangeDifferenceSerializer
from .models import Booking, OperationIntent


class PhoneQuoteCreateSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    lines = CartLineWriteSerializer(many=True, allow_empty=False, max_length=MAX_CART_LINES)
    agreement = AgreementSerializer()


class PhoneQuoteReceiptSerializer(serializers.Serializer):
    quote_id = serializers.UUIDField(source="public_id")
    revision = serializers.IntegerField()
    expires_at = serializers.DateTimeField()


class BookingConfirmSerializer(serializers.Serializer):
    quote_id = serializers.UUIDField()
    revision = serializers.IntegerField(min_value=0, max_value=2**63 - 1)


class BookingSummarySerializer(serializers.Serializer):
    booking_id = serializers.UUIDField()
    booking_number = serializers.CharField(source="booking.number", read_only=True)
    revision = serializers.IntegerField(source="sequence")
    state = serializers.ChoiceField(choices=Booking.State.choices, source="booking.state")
    created_at = serializers.DateTimeField(source="booking.created_at")
    pickup_at = serializers.DateTimeField()
    due_at = serializers.DateTimeField()
    timezone = serializers.SerializerMethodField()
    currency = serializers.CharField()
    currency_exponent = serializers.IntegerField()
    rent_minor = serializers.CharField()
    deposit_minor = serializers.CharField()
    available_actions = serializers.SerializerMethodField()

    def get_available_actions(self, revision) -> list[str]:
        return actions_for(revision.booking.state)

    def get_timezone(self, revision) -> str | None:
        if hasattr(revision, "agreement_timezone"):
            return revision.agreement_timezone
        return revision.agreement.get("timezone")


def actions_for(state):
    if state == Booking.State.PREPARING:
        return ["copy", "amend", "cancel", "pickup_code"]
    if state == Booking.State.CONFIRMED:
        return ["copy", "amend", "cancel"]
    if state in (Booking.State.HANDED_OVER, Booking.State.PARTIAL_RETURN):
        return ["copy", "extend"]
    return ["copy"]


class BookingLineReferenceSerializer(serializers.Serializer):
    line_key = serializers.UUIDField()
    model_id = serializers.IntegerField()
    quantity = serializers.IntegerField()
    essential = serializers.BooleanField(allow_null=True)


class BookingSerializer(BookingSummarySerializer):
    quote_id = serializers.UUIDField(source="quote.public_id", allow_null=True)
    agreement = SavedAgreementSerializer()
    lines = serializers.SerializerMethodField()
    difference = ChangeDifferenceSerializer(source="change.difference", allow_null=True)

    @extend_schema_field(BookingLineReferenceSerializer(many=True))
    def get_lines(self, revision):
        refs = (
            revision.line_refs if hasattr(revision, "line_refs") else revision.lines.order_by("pk")
        )
        return BookingLineReferenceSerializer(refs, many=True).data


class BookingResultSerializer(BookingSerializer):
    state = serializers.ChoiceField(choices=Booking.State.choices, source="result_state")

    def get_available_actions(self, revision) -> list[str]:
        return actions_for(revision.result_state)


class BookingTimelineSerializer(serializers.Serializer):
    revision = serializers.IntegerField(source="sequence")
    state = serializers.ChoiceField(choices=Booking.State.choices, source="result_state")
    action = serializers.SerializerMethodField()
    happened_at = serializers.SerializerMethodField()

    def get_action(self, revision) -> str:
        return revision.change.kind if revision.change_id else "confirm"

    @extend_schema_field(serializers.DateTimeField())
    def get_happened_at(self, revision):
        timestamp = (
            revision.change.created_at if revision.change_id else revision.booking.created_at
        )
        return serializers.DateTimeField().to_representation(timestamp)


class BookingConflictSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    preview = CartPricingSerializer(required=False)
    shortfall_minor = serializers.CharField(required=False)
    fields = serializers.DictField(required=False)


class BookingOperationQuerySerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=OperationIntent.Action.choices)
