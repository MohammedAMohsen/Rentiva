from rest_framework import serializers

from .cart import MAX_CART_LINES, MAX_CART_QUANTITY
from .cart_serializers import CartSerializer, SavedAgreementSerializer
from .models import BookingChange


class LineQuantitySerializer(serializers.Serializer):
    line_key = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=0, max_value=MAX_CART_QUANTITY)


class AddedModelSerializer(serializers.Serializer):
    model = serializers.SlugField(max_length=80)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_CART_QUANTITY)


def keyed_quantities(rows, key):
    quantities = {str(row[key]): row["quantity"] for row in rows}
    if len(quantities) != len(rows):
        raise serializers.ValidationError("Select each line or added model once.")
    return quantities


class ChangePreviewRequestSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    action = serializers.ChoiceField(choices=(
        BookingChange.Kind.AMEND, BookingChange.Kind.CANCEL, BookingChange.Kind.EXTEND,
    ))
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    quantities = LineQuantitySerializer(many=True, max_length=MAX_CART_LINES, required=False)
    additions = AddedModelSerializer(many=True, max_length=MAX_CART_LINES, required=False)

    def validate(self, values):
        if "start_date" in values and "end_date" not in values:
            raise serializers.ValidationError({"end_date": "Provide a return date for a move."})
        if values["action"] == BookingChange.Kind.CANCEL and any(
            key in values for key in ("start_date", "end_date", "quantities", "additions")
        ):
            raise serializers.ValidationError({"action": "Cancellation takes no adjustments."})
        if values["action"] == BookingChange.Kind.EXTEND and set(values) != {
            "action", "revision", "end_date",
        }:
            raise serializers.ValidationError({"end_date": "Provide only the new return date."})
        return values

    def requested(self):
        data = self.validated_data
        values = {key: data[key].isoformat() for key in ("start_date", "end_date") if key in data}
        if data["action"] == BookingChange.Kind.EXTEND:
            return values
        values["quantities"] = keyed_quantities(data.get("quantities", []), "line_key")
        values["additions"] = keyed_quantities(data.get("additions", []), "model")
        return values if data["action"] == BookingChange.Kind.AMEND else {}


class ChangeCommitSerializer(serializers.Serializer):
    preview_id = serializers.UUIDField()


class CopyBookingSerializer(serializers.Serializer):
    cart_revision = serializers.IntegerField(min_value=0, max_value=2**63 - 1)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)

    def validate(self, values):
        start, end = values.get("start_date"), values.get("end_date")
        if bool(start) != bool(end) or (start and end < start):
            raise serializers.ValidationError({"dates": "Provide a pickup and return period."})
        return values


class CopiedBookingSerializer(serializers.Serializer):
    cart = CartSerializer()
    copied_as_models = serializers.BooleanField()


class CopyBookingConflictSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    cart = CartSerializer(required=False, help_text="Current cart when it prevents copying.")


class CompanyInabilitySerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    quantities = LineQuantitySerializer(many=True, allow_empty=False, max_length=MAX_CART_LINES)
    purpose_lost = serializers.BooleanField(default=False)
    reason = serializers.CharField(max_length=500)

    def requested(self):
        data = self.validated_data
        return {
            "quantities": keyed_quantities(data["quantities"], "line_key"),
            "purpose_lost": data["purpose_lost"],
            "reason": data["reason"],
        }


class SourceReturnSerializer(serializers.Serializer):
    topup_id = serializers.UUIDField()
    rent_refund_minor = serializers.CharField()
    deposit_release_minor = serializers.CharField()


class CancelledDaysSerializer(serializers.Serializer):
    line_key = serializers.UUIDField()
    slot = serializers.IntegerField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    daily_minor = serializers.CharField()


class ChangeTotalsSerializer(serializers.Serializer):
    base_revision = serializers.IntegerField()
    currency = serializers.CharField()
    currency_exponent = serializers.IntegerField()
    fee_minor = serializers.CharField()
    rent_refund_minor = serializers.CharField()
    deposit_release_minor = serializers.CharField()
    new_rent_minor = serializers.CharField()
    new_deposit_minor = serializers.CharField()
    amount_due_minor = serializers.CharField()
    wallet_credit_minor = serializers.CharField()


class ChangeDifferenceSerializer(ChangeTotalsSerializer):
    agreement = SavedAgreementSerializer()
    cancelled_days = CancelledDaysSerializer(many=True)
    sources = SourceReturnSerializer(many=True)


class BookingChangePreviewSerializer(serializers.Serializer):
    preview_id = serializers.UUIDField(source="pk")
    action = serializers.ChoiceField(choices=BookingChange.Kind.choices, source="kind")
    expires_at = serializers.DateTimeField()
    difference = ChangeDifferenceSerializer()


class ChangeAvailabilityIssueSerializer(serializers.Serializer):
    model = serializers.SlugField()
    requested_quantity = serializers.IntegerField()
    verified_quantity = serializers.IntegerField(allow_null=True)
    status = serializers.ChoiceField(choices=("unavailable", "verification_unavailable"))


class ChangeConflictSerializer(serializers.Serializer):
    availability_issues = ChangeAvailabilityIssueSerializer(many=True, required=False)
    code = serializers.CharField()
    detail = serializers.CharField()
    difference = ChangeDifferenceSerializer(required=False)
    shortfall_minor = serializers.CharField(required=False)


class CompanyInabilityResultSerializer(serializers.Serializer):
    booking_id = serializers.UUIDField()
    booking_number = serializers.CharField(source="booking.number", read_only=True)
    revision = serializers.IntegerField(source="sequence")
    difference = ChangeTotalsSerializer(source="change.difference")
