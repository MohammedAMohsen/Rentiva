from django.utils import timezone
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema_field
from rest_framework import serializers

from apps.accounts.models import Profile
from apps.catalog.queries import card_image_snapshot, model_cards
from apps.catalog.serializers import ImageCopySerializer

from .cart import MAX_CART_LINES, MAX_CART_QUANTITY


class CartLineWriteSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    model = serializers.SlugField(max_length=80, required=False)
    package = serializers.SlugField(max_length=80, required=False)
    package_version = serializers.IntegerField(min_value=1, max_value=2147483647, required=False)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_CART_QUANTITY)
    excluded_optional = serializers.ListField(
        child=serializers.SlugField(max_length=80), max_length=100, required=False
    )

    def validate(self, values):
        if sum(key in values for key in ("id", "model", "package")) != 1:
            raise serializers.ValidationError("Provide one line ID, model or package.")
        if "excluded_optional" in values and "model" in values:
            raise serializers.ValidationError("Only package components can be excluded.")
        if "package_version" in values and "package" not in values:
            raise serializers.ValidationError("A version can only guard a new package choice.")
        return values


class CartWriteSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=0, max_value=9223372036854775807)
    expected_line_ids = serializers.ListField(
        child=serializers.UUIDField(), max_length=MAX_CART_LINES, required=False
    )
    start_date = serializers.DateField(allow_null=True, required=False)
    end_date = serializers.DateField(allow_null=True, required=False)
    lines = CartLineWriteSerializer(many=True, max_length=MAX_CART_LINES, required=False)

    def validate(self, values):
        has_start = "start_date" in values
        start, end = values.get("start_date"), values.get("end_date")
        if has_start != ("end_date" in values) or (start is None) != (end is None):
            raise serializers.ValidationError({"dates": "Provide both dates or clear both."})
        if start and end < start:
            raise serializers.ValidationError({"end_date": "The end date cannot precede pickup."})
        if not has_start and "lines" not in values:
            raise serializers.ValidationError({"cart": "Provide dates or lines to edit."})
        values["set_dates"] = has_start
        return values


class CartImageSerializer(serializers.Serializer):
    position = serializers.IntegerField()
    labels = serializers.JSONField()
    url = serializers.CharField(help_text="Same-origin public catalog image path, small copy.")
    transparent = serializers.BooleanField(read_only=True, allow_null=True, default=None)
    small = ImageCopySerializer(read_only=True, allow_null=True, default=None)
    large = ImageCopySerializer(read_only=True, allow_null=True, default=None)


class CartComponentSerializer(serializers.Serializer):
    model = serializers.CharField()
    names = serializers.JSONField(allow_null=True)
    card_image = CartImageSerializer(allow_null=True, required=False)
    quantity = serializers.IntegerField()
    essential = serializers.BooleanField()


class CartLineSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    model = serializers.CharField(allow_null=True)
    package = serializers.CharField(allow_null=True)
    package_version = serializers.IntegerField(allow_null=True)
    quantity = serializers.IntegerField()
    excluded_optional = serializers.ListField(child=serializers.CharField())
    labels = serializers.JSONField(allow_null=True, required=False)
    card_image = CartImageSerializer(allow_null=True, required=False)
    components = CartComponentSerializer(many=True, required=False)


class CartContentsSerializer(serializers.Serializer):
    revision = serializers.IntegerField()
    start_date = serializers.DateField(allow_null=True)
    end_date = serializers.DateField(allow_null=True)
    lines = CartLineSerializer(many=True)


class MergeIntentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    guest = CartContentsSerializer()


class CartQuerySerializer(serializers.Serializer):
    merge_page = serializers.IntegerField(min_value=1, default=1)


class SavedPriceSegmentSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    daily_minor = serializers.CharField()
    price_version = serializers.IntegerField(allow_null=True)
    quantity = serializers.IntegerField()


class PricedItemSerializer(serializers.Serializer):
    card_image = CartImageSerializer(allow_null=True, required=False)
    cart_line = serializers.UUIDField()
    model = serializers.CharField()
    quantity = serializers.IntegerField()
    package = serializers.CharField(allow_null=True)
    package_version = serializers.IntegerField(allow_null=True)
    package_labels = serializers.JSONField(required=False)
    essential = serializers.BooleanField(allow_null=True)
    availability = serializers.ChoiceField(
        choices=("available", "unavailable", "verification_unavailable")
    )
    requested_model_quantity = serializers.IntegerField()
    verified_model_quantity = serializers.IntegerField(allow_null=True)
    model_id = serializers.IntegerField(required=False)
    sku = serializers.CharField(required=False)
    names = serializers.JSONField(required=False)
    specifications = serializers.ListField(child=serializers.JSONField(), required=False)
    accessories = serializers.ListField(child=serializers.JSONField(), required=False)
    price_version = serializers.IntegerField(required=False)
    daily_minor = serializers.CharField(required=False)
    unit_deposit_minor = serializers.CharField(required=False)
    rent_minor = serializers.CharField(required=False)
    deposit_minor = serializers.CharField(required=False)
    model_policy_id = serializers.IntegerField(allow_null=True, required=False)
    model_terms = serializers.JSONField(allow_null=True, required=False)
    occupancy_ends_at = serializers.DateTimeField(required=False)
    line_key = serializers.UUIDField(required=False)
    segments = SavedPriceSegmentSerializer(many=True, required=False)


class CancellationTermsSerializer(serializers.Serializer):
    full_refund_before_hours = serializers.IntegerField()
    grace_minutes = serializers.IntegerField(required=False)
    grace_ends_at = serializers.DateTimeField(required=False)
    later_fee = serializers.CharField()


class CartPricingSerializer(serializers.Serializer):
    checked_at = serializers.DateTimeField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    timezone = serializers.CharField()
    days = serializers.IntegerField()
    pickup_starts_at = serializers.DateTimeField()
    pickup_ends_at = serializers.DateTimeField()
    return_due_at = serializers.DateTimeField()
    currency = serializers.CharField()
    currency_exponent = serializers.IntegerField()
    rent_minor = serializers.CharField()
    deposit_minor = serializers.CharField()
    commercial_enabled = serializers.BooleanField()
    policy_id = serializers.IntegerField(allow_null=True)
    terms = serializers.JSONField(allow_null=True)
    cancellation = CancellationTermsSerializer()
    late_rate_rule = serializers.CharField()
    items = PricedItemSerializer(many=True)


class CartPreviewProblemSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField(required=False)
    fields = serializers.JSONField(required=False)


class PendingCartQuoteSerializer(serializers.Serializer):
    quote_id = serializers.UUIDField()
    expires_at = serializers.DateTimeField()


class CartSerializer(CartContentsSerializer):
    expires_at = serializers.DateTimeField(allow_null=True)
    merges = MergeIntentSerializer(many=True)
    merge_count = serializers.IntegerField()
    next_merge_page = serializers.IntegerField(allow_null=True)
    pending_quote = PendingCartQuoteSerializer(allow_null=True)
    completed_booking_id = serializers.UUIDField(allow_null=True)
    preview = serializers.SerializerMethodField()

    @extend_schema_field(
        PolymorphicProxySerializer(
            component_name="CartPreview",
            serializers=[CartPricingSerializer, CartPreviewProblemSerializer],
            resource_type_field_name=None,
            allow_null=True,
        )
    )
    def get_preview(self, cart):
        return cart.get("preview")


class CartConflictSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    cart = CartSerializer()


class QuoteConflictSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    preview = CartPricingSerializer()


class MergeSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=0, max_value=9223372036854775807)
    merge_id = serializers.UUIDField()
    period = serializers.ChoiceField(choices=("account", "guest"))
    keep_lines = serializers.ListField(child=serializers.UUIDField(), max_length=2 * MAX_CART_LINES)

    def validate_keep_lines(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Select each retained line once.")
        return value


class AgreementContactSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=300)
    phone = serializers.CharField(
        max_length=16, validators=Profile._meta.get_field("phone").validators
    )
    email = serializers.EmailField()


class AgreementSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=("personal", "organization"))
    organization_name = serializers.CharField(max_length=200, required=False)
    contact = AgreementContactSerializer(required=False)

    def validate(self, values):
        if values["kind"] == "personal" and "organization_name" in values:
            raise serializers.ValidationError(
                {"organization_name": "Choose an organization rental."}
            )
        return values


class QuoteCreateSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=0, max_value=9223372036854775807)
    agreement = AgreementSerializer()
    renew_quote_id = serializers.UUIDField(required=False)


class SavedAgreementSerializer(CartPricingSerializer):
    schema = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=("personal", "organization"))
    organization_name = serializers.CharField(allow_null=True)
    contact = AgreementContactSerializer()
    language = serializers.ChoiceField(choices=(("ar", "Arabic"), ("en", "English")))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        model_ids = {item["model_id"] for item in data["items"] if "model_id" in item}
        images = {
            model_id: card_image_snapshot(image)
            for model_id, image in model_cards().filter(pk__in=model_ids)
            .values_list("pk", "public_card_image")
        }
        for item in data["items"]:
            item["card_image"] = images.get(item.get("model_id"))
        return data


class QuoteSummarySerializer(serializers.Serializer):
    quote_id = serializers.UUIDField(source="public_id")
    booking_id = serializers.UUIDField(source="booking_ref", allow_null=True, default=None)
    revision = serializers.IntegerField()
    channel = serializers.ChoiceField(choices=("cart", "phone"))
    superseded = serializers.BooleanField(read_only=True, default=False)
    cart_changed = serializers.BooleanField(read_only=True, default=False)
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    expired = serializers.SerializerMethodField()
    currency = serializers.CharField()
    currency_exponent = serializers.IntegerField()
    rent_minor = serializers.CharField()
    deposit_minor = serializers.CharField()

    def get_expired(self, quote) -> bool:
        return quote.expires_at <= timezone.now()


class QuoteSerializer(QuoteSummarySerializer):
    agreement = SavedAgreementSerializer()
