from rest_framework import serializers

from .cart import MAX_CART_LINES
from .cart_serializers import (
    AgreementSerializer,
    CartLineWriteSerializer,
    CartPricingSerializer,
    SavedAgreementSerializer,
)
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
    revision = serializers.IntegerField(source="sequence")
    state = serializers.ChoiceField(choices=Booking.State.choices, source="booking.state")
    created_at = serializers.DateTimeField(source="booking.created_at")
    pickup_at = serializers.DateTimeField()
    due_at = serializers.DateTimeField()
    currency = serializers.CharField()
    currency_exponent = serializers.IntegerField()
    rent_minor = serializers.CharField()
    deposit_minor = serializers.CharField()


class BookingSerializer(BookingSummarySerializer):
    quote_id = serializers.UUIDField(source="quote.public_id")
    agreement = SavedAgreementSerializer()


class BookingConflictSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    preview = CartPricingSerializer(required=False)
    shortfall_minor = serializers.CharField(required=False)
    fields = serializers.DictField(required=False)


class BookingOperationQuerySerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=OperationIntent.Action.choices)
