from rest_framework import serializers

from apps.accounts.staff_serializers import PolicySerializer
from apps.wallet.serializers import MinorUnitsField

from .models import (
    Brand,
    Category,
    EquipmentModel,
    Package,
    PackageComponent,
    PackageVersion,
    Sector,
    SpecDefinition,
    Tag,
)
from .queries import card_image_snapshot
from .validation import search_key


class TranslatedText(serializers.DictField):
    def __init__(self, *, max_length, **kwargs):
        super().__init__(child=serializers.CharField(max_length=max_length), **kwargs)

    def to_internal_value(self, data):
        values = super().to_internal_value(data)
        if set(values) != {"ar", "en"}:
            raise serializers.ValidationError("Provide both Arabic and English text.")
        return values


class SectorSerializer(serializers.ModelSerializer):
    labels = TranslatedText(max_length=120)

    class Meta:
        model = Sector
        fields = ("id", "slug", "labels", "published")


class CategorySerializer(serializers.ModelSerializer):
    labels = TranslatedText(max_length=120)

    class Meta:
        model = Category
        fields = ("id", "slug", "sector", "parent", "labels", "archived")
        read_only_fields = ("archived",)


class BrandSerializer(serializers.ModelSerializer):
    labels = TranslatedText(max_length=120)

    class Meta:
        model = Brand
        fields = ("id", "slug", "labels")


class TagSerializer(serializers.ModelSerializer):
    labels = TranslatedText(max_length=120)

    class Meta:
        model = Tag
        fields = ("id", "slug", "labels")


class SpecificationSerializer(serializers.ModelSerializer):
    labels = TranslatedText(max_length=120)
    enum_values = serializers.ListField(
        child=serializers.CharField(max_length=100), max_length=30, required=False
    )

    class Meta:
        model = SpecDefinition
        fields = ("id", "category", "key", "labels", "kind", "unit", "enum_values", "filterable")


class CatalogDatesSerializer(serializers.Serializer):
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    quantity = serializers.IntegerField(min_value=1, max_value=10000, required=False)

    def validate(self, values):
        if ("start_date" in values) != ("end_date" in values):
            raise serializers.ValidationError({"dates": "Provide both pickup and return dates."})
        if "quantity" in values and "start_date" not in values:
            raise serializers.ValidationError({"quantity": "Provide dates to check a quantity."})
        return values


class RequiredDatesSerializer(CatalogDatesSerializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class CatalogQuerySerializer(CatalogDatesSerializer):
    available_only = serializers.BooleanField(
        required=False,
        default=False,
        help_text="Return only models verified available for the supplied dates and quantity.",
    )
    q = serializers.CharField(max_length=150, allow_blank=True, required=False)
    sector = serializers.SlugField(max_length=80, required=False)
    category = serializers.SlugField(max_length=80, required=False)
    brand = serializers.SlugField(max_length=80, required=False)
    tag = serializers.SlugField(max_length=80, required=False)
    spec_key = serializers.SlugField(max_length=60, required=False)
    spec_value = serializers.CharField(max_length=150, required=False)
    price_min = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
    price_max = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
    ordering = serializers.ChoiceField(
        choices=["relevance", "slug", "price", "-price"], required=False
    )

    def validate(self, values):
        values = super().validate(values)
        if values["available_only"] and "start_date" not in values:
            raise serializers.ValidationError({"dates": "Provide both pickup and return dates."})
        key = search_key(values.get("q", ""))
        if len(key.split()) > 8:
            raise serializers.ValidationError({"q": "Use at most eight search terms."})
        if ("spec_key" in values) != ("spec_value" in values):
            raise serializers.ValidationError({"spec_value": "Provide both specification fields."})
        if values.get("price_min", 0) > values.get("price_max", 2147483647):
            raise serializers.ValidationError(
                {"price_max": "The maximum must be at least the minimum."}
            )
        return values


class ComparisonSerializer(CatalogDatesSerializer):
    models = serializers.CharField(
        max_length=809, help_text="Two to ten comma-separated model slugs."
    )

    def validate_models(self, value):
        slugs = [slug.strip() for slug in value.split(",")]
        if not 2 <= len(slugs) <= 10 or len(slugs) != len(set(slugs)):
            raise serializers.ValidationError("Choose two to ten distinct models.")
        field = serializers.SlugField(max_length=80)
        return [field.run_validation(slug) for slug in slugs]


class PriceSerializer(serializers.Serializer):
    version = serializers.IntegerField(source="price_version")
    daily_minor = MinorUnitsField(read_only=True)
    deposit_minor = MinorUnitsField(read_only=True)
    currency = serializers.CharField(
        source="headquarters_currency.code", read_only=True, default=None, allow_null=True
    )
    currency_exponent = serializers.IntegerField(
        source="headquarters_currency.exponent", read_only=True, default=None, allow_null=True
    )


class ImageCopySerializer(serializers.Serializer):
    url = serializers.CharField(read_only=True)
    width = serializers.IntegerField(read_only=True)
    height = serializers.IntegerField(read_only=True)


class PublicImageSerializer(serializers.Serializer):
    position = serializers.IntegerField(read_only=True)
    labels = serializers.JSONField(read_only=True)
    url = serializers.CharField(read_only=True, help_text="The small copy, for lists and cards.")
    transparent = serializers.BooleanField(
        read_only=True, allow_null=True, default=None,
        help_text="True when the background is removed. Null for a picture without sizes.",
    )
    small = ImageCopySerializer(read_only=True, allow_null=True, default=None)
    large = ImageCopySerializer(read_only=True, allow_null=True, default=None)

    def to_representation(self, instance):
        return super().to_representation(
            card_image_snapshot(instance, self.context["request"])
        )


class CatalogModelSerializer(serializers.ModelSerializer):
    category = serializers.SlugField(source="category.slug", read_only=True)
    sector = serializers.SlugField(source="category.sector.slug", read_only=True)
    brand = serializers.SlugField(source="brand.slug", read_only=True)
    price = PriceSerializer(source="*", read_only=True)
    card_image = PublicImageSerializer(source="public_card_image", read_only=True, allow_null=True)
    availability = serializers.CharField(read_only=True, default="not_checked")
    verified_quantity = serializers.IntegerField(read_only=True, default=None, allow_null=True)
    availability_checked_at = serializers.DateTimeField(
        read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = EquipmentModel
        fields = (
            "slug",
            "sku",
            "names",
            "sector",
            "category",
            "brand",
            "price",
            "card_image",
            "availability",
            "availability_checked_at",
            "verified_quantity",
        )
        read_only_fields = fields


class PeriodSerializer(serializers.Serializer):
    start_date = serializers.DateField(read_only=True)
    end_date = serializers.DateField(read_only=True)


class AvailabilityOptionsSerializer(serializers.Serializer):
    slug = serializers.SlugField(read_only=True)
    availability = serializers.CharField(read_only=True)
    availability_checked_at = serializers.DateTimeField(read_only=True)
    verified_quantity = serializers.IntegerField(read_only=True, allow_null=True)
    next_available = PeriodSerializer(
        read_only=True, allow_null=True,
        help_text="The first later period of the same length, when the item is unavailable.",
    )
    searched_until = serializers.DateField(
        read_only=True, allow_null=True,
        help_text=(
            "The last pickup date verified for next_available. Null when no later date was "
            "verified: the item is available, too few units are in service for the "
            "quantity, or availability could not be verified."
        ),
    )
    alternatives = CatalogModelSerializer(
        read_only=True, many=True,
        help_text="Available models of the same category for the same dates and quantity.",
    )


class PublicSpecificationSerializer(SpecificationSerializer):
    category = serializers.IntegerField(read_only=True)


class PublicSpecValueSerializer(serializers.Serializer):
    definition = PublicSpecificationSerializer(read_only=True)
    value = serializers.JSONField(read_only=True)


class PublicAccessorySerializer(serializers.Serializer):
    model = serializers.SlugField(read_only=True)
    names = serializers.JSONField(read_only=True)
    relation = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)


class CatalogDetailSerializer(CatalogModelSerializer):
    tags = TagSerializer(source="public_tags", read_only=True, many=True)
    specifications = PublicSpecValueSerializer(
        source="public_specifications",
        read_only=True,
        many=True,
    )
    accessories = PublicAccessorySerializer(source="public_accessories", read_only=True, many=True)
    images = PublicImageSerializer(source="public_images", read_only=True, many=True)
    policy = PolicySerializer(read_only=True, allow_null=True)

    class Meta(CatalogModelSerializer.Meta):
        fields = CatalogModelSerializer.Meta.fields + (
            "description",
            "guide",
            "tags",
            "specifications",
            "accessories",
            "images",
            "policy",
        )
        read_only_fields = fields


class PackageComponentSerializer(serializers.ModelSerializer):
    model = serializers.SlugField(source="model.slug", read_only=True)
    names = serializers.JSONField(source="model.names", read_only=True)

    class Meta:
        model = PackageComponent
        fields = ("model", "names", "quantity", "essential")
        read_only_fields = fields


class PackageVersionSerializer(serializers.ModelSerializer):
    components = PackageComponentSerializer(read_only=True, many=True)

    class Meta:
        model = PackageVersion
        fields = ("version", "labels", "description", "components")
        read_only_fields = fields


class PublicPackageComponentSerializer(serializers.Serializer):
    model = serializers.SlugField(read_only=True)
    names = serializers.JSONField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    essential = serializers.BooleanField(read_only=True)


class PublicPackageVersionSerializer(serializers.Serializer):
    version = serializers.IntegerField(source="current_version.version", read_only=True)
    labels = serializers.JSONField(source="current_version.labels", read_only=True)
    description = serializers.JSONField(source="current_version.description", read_only=True)
    components = PublicPackageComponentSerializer(
        source="public_components",
        many=True,
        read_only=True,
    )


class CatalogPackageSerializer(serializers.ModelSerializer):
    current_version = PublicPackageVersionSerializer(source="*", read_only=True)

    class Meta:
        model = Package
        fields = ("slug", "current_version")
        read_only_fields = fields


class PickupSerializer(serializers.Serializer):
    pickup_address = serializers.CharField(read_only=True, allow_null=True)
    pickup_directions = serializers.CharField(read_only=True, allow_null=True)
    contact_email = serializers.EmailField(read_only=True, allow_null=True)


class CurrentPolicySerializer(serializers.Serializer):
    policy = PolicySerializer(read_only=True, allow_null=True)
    pickup = PickupSerializer(read_only=True)
