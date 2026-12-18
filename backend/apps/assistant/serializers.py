from rest_framework import serializers

from apps.rentals.cart_serializers import CartImageSerializer


def validate_specifications(values):
    if len(values) > 8:
        raise serializers.ValidationError("Use at most eight specification facts.")
    for key in values:
        serializers.SlugField(max_length=60).run_validation(key)
        if key.casefold() in {
            "name",
            "owner",
            "owner_name",
            "email",
            "phone",
            "address",
            "account_id",
            "customer_id",
            "booking_id",
            "pickup_code",
            "token",
            "password",
            "wallet",
        }:
            raise serializers.ValidationError("Only equipment specification facts are accepted.")
    return values


class OwnedEquipmentSerializer(serializers.Serializer):
    specifications = serializers.DictField(child=serializers.CharField(max_length=80), default=dict)

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - {"specifications"}:
            raise serializers.ValidationError("Only equipment specifications are accepted.")
        return super().to_internal_value(data)

    def validate(self, values):
        validate_specifications(values["specifications"])
        return values


class SuggestionRequestSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False)
    task = serializers.CharField(max_length=600)
    earlier_requests = serializers.ListField(
        child=serializers.CharField(max_length=600), max_length=4, required=False,
    )
    previous_question = serializers.CharField(max_length=360, required=False)
    query = serializers.CharField(max_length=150, required=False, allow_blank=True)
    language = serializers.ChoiceField(choices=("ar", "en"), default="ar")
    sector = serializers.SlugField(max_length=80, required=False)
    package = serializers.SlugField(max_length=80, required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    budget_minor = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
    currency = serializers.RegexField(r"^[A-Z]{3}$", required=False)
    owned = OwnedEquipmentSerializer(many=True, max_length=4, default=list)
    required_specs = serializers.DictField(child=serializers.CharField(max_length=80), default=dict)

    def validate(self, values):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Unknown task fields are not accepted.")
        if len(values["task"]) + sum(map(len, values.get("earlier_requests", []))) > 600:
            raise serializers.ValidationError(
                "Limit the message and earlier requests to 600 characters."
            )
        if ("start_date" in values) != ("end_date" in values):
            raise serializers.ValidationError("Provide both dates.")
        if "start_date" in values and values["end_date"] < values["start_date"]:
            raise serializers.ValidationError("The return date cannot precede pickup.")
        if ("budget_minor" in values) != ("currency" in values):
            raise serializers.ValidationError("Provide the budget and currency together.")
        validate_specifications(values["required_specs"])
        return values


class SuggestedItemSerializer(serializers.Serializer):
    card_image = CartImageSerializer(allow_null=True, required=False)
    deposit_per_unit_minor = serializers.CharField(allow_null=True, required=False)
    model = serializers.CharField()
    quantity = serializers.IntegerField()
    names = serializers.JSONField()
    daily_minor = serializers.CharField(allow_null=True)
    rent_minor = serializers.CharField(allow_null=True)
    deposit_minor = serializers.CharField(allow_null=True)
    price_version = serializers.IntegerField(allow_null=True)
    availability = serializers.CharField()
    compatibility = serializers.CharField()
    reason = serializers.CharField()


class RentalDetailsSerializer(serializers.Serializer):
    budget_text = serializers.CharField(required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    budget_minor = serializers.IntegerField(required=False)
    currency = serializers.CharField(required=False)


class RelatedPackageSerializer(serializers.Serializer):
    slug = serializers.SlugField()
    labels = serializers.DictField(child=serializers.CharField())


class SuggestionResponseSerializer(serializers.Serializer):
    related_package = RelatedPackageSerializer(required=False)
    rental_details = RentalDetailsSerializer(required=False)
    contract = serializers.CharField()
    mode = serializers.CharField()
    session_id = serializers.UUIDField(allow_null=True)
    status = serializers.CharField()
    code = serializers.CharField()
    reply = serializers.CharField(required=False)
    next_question = serializers.CharField(required=False)
    follow_ups = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, max_length=3,
    )
    project_changed = serializers.BooleanField(required=False)
    limit_window = serializers.CharField(required=False)
    items = SuggestedItemSerializer(many=True)
    questions = serializers.ListField(child=serializers.CharField())
    limitations = serializers.ListField(child=serializers.CharField())
    compatibility = serializers.CharField()
    availability = serializers.CharField()
    rent_minor = serializers.CharField(allow_null=True)
    deposit_minor = serializers.CharField(allow_null=True)
    currency = serializers.CharField(allow_null=True)
    checked_at = serializers.DateTimeField(allow_null=True)
    search_url = serializers.CharField()
    apply_url = serializers.CharField()
    requires_explicit_cart_request = serializers.BooleanField()


class SessionEndSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()


class SessionEndedSerializer(serializers.Serializer):
    ended = serializers.BooleanField()
