from rest_framework import serializers

from apps.files.models import CatalogPhoto, FileObject
from apps.files.serializers import CatalogPreviewSerializer
from apps.wallet.serializers import MinorUnitsField

from .models import (
    CatalogStatus,
    EquipmentModel,
    ModelAccessory,
    ModelAlias,
    ModelImage,
    ModelPriceVersion,
    Package,
    PackageComponent,
    SearchMiss,
    SpecValue,
    Tag,
)
from .serializers import PackageVersionSerializer, TranslatedText


class ModelStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            CatalogStatus.PUBLISHED,
            CatalogStatus.SUSPENDED,
            CatalogStatus.ARCHIVED,
        ]
    )


class AliasSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelAlias
        fields = ("language", "value")


class SpecValueSerializer(serializers.ModelSerializer):
    class Meta:
        model = SpecValue
        fields = ("definition", "value")


class AccessorySerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=1, max_value=2147483647)

    class Meta:
        model = ModelAccessory
        fields = ("accessory_model", "relation", "quantity")


class PriceVersionSerializer(serializers.ModelSerializer):
    daily_minor = MinorUnitsField(min_value=0, max_value=2147483647)
    deposit_minor = MinorUnitsField(min_value=0, max_value=2147483647)

    class Meta:
        model = ModelPriceVersion
        fields = ("version", "daily_minor", "deposit_minor", "effective_at")
        read_only_fields = ("version", "effective_at")


class ModelImageWriteSerializer(serializers.Serializer):
    file_id = serializers.UUIDField()
    labels = TranslatedText(max_length=240, required=False, default=dict)


class StaffImageSerializer(serializers.ModelSerializer):
    file_id = serializers.UUIDField(source="file.public_id", read_only=True)
    state = serializers.ChoiceField(
        source="file.state", choices=FileObject.State.choices, read_only=True
    )

    # Null for a picture stored before versions existed.
    version = serializers.ChoiceField(
        source="file.photo.version", choices=CatalogPhoto.Version.choices,
        read_only=True, allow_null=True, default=None,
    )
    cutout_state = serializers.ChoiceField(
        source="file.photo.cutout_state", choices=CatalogPhoto.CutoutState.choices,
        read_only=True, allow_null=True, default=None,
    )

    class Meta:
        model = ModelImage
        fields = ("file_id", "position", "labels", "state", "version", "cutout_state")
        read_only_fields = fields


class PhotoVersionSerializer(serializers.Serializer):
    version = serializers.ChoiceField(choices=CatalogPhoto.Version.choices)


class PhotoCopySerializer(serializers.Serializer):
    width = serializers.IntegerField(read_only=True)
    height = serializers.IntegerField(read_only=True)
    transparent = serializers.BooleanField(read_only=True)
    preview = CatalogPreviewSerializer(read_only=True)


class PhotoVersionsSerializer(serializers.Serializer):
    original = PhotoCopySerializer(read_only=True)
    cutout = PhotoCopySerializer(read_only=True, allow_null=True)


class PhotoSerializer(serializers.Serializer):
    file_id = serializers.UUIDField(read_only=True)
    version = serializers.ChoiceField(
        choices=CatalogPhoto.Version.choices, read_only=True, help_text="The version in use.",
    )
    recommended = serializers.ChoiceField(choices=CatalogPhoto.Version.choices, read_only=True)
    cutout_state = serializers.ChoiceField(
        choices=CatalogPhoto.CutoutState.choices, read_only=True
    )
    cutout_reason = serializers.CharField(read_only=True)
    cutout_message = serializers.DictField(
        child=serializers.CharField(), read_only=True, allow_null=True,
        help_text="Why, in Arabic and English. Null when there is nothing to explain.",
    )
    versions = PhotoVersionsSerializer(read_only=True)
    guidance = serializers.DictField(
        child=serializers.DictField(child=serializers.CharField()), read_only=True,
    )


class ModelWriteSerializer(serializers.ModelSerializer):
    names = TranslatedText(max_length=150)
    description = TranslatedText(max_length=10000, required=False)
    guide = TranslatedText(max_length=10000, required=False)
    tags = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Tag.objects.all(),
        required=False,
    )
    aliases = AliasSerializer(many=True, required=False, max_length=30)
    specifications = SpecValueSerializer(many=True, required=False, max_length=50)
    accessories = AccessorySerializer(many=True, required=False, max_length=30)

    class Meta:
        model = EquipmentModel
        fields = (
            "category",
            "brand",
            "tags",
            "sku",
            "slug",
            "names",
            "description",
            "guide",
            "handling_minutes",
            "requires_pickup_id",
            "policy",
            "aliases",
            "specifications",
            "accessories",
        )


class StaffModelSerializer(ModelWriteSerializer):
    images = StaffImageSerializer(many=True, read_only=True)

    class Meta(ModelWriteSerializer.Meta):
        fields = ("id", "status") + ModelWriteSerializer.Meta.fields + ("images",)
        read_only_fields = fields


class SearchMissSerializer(serializers.ModelSerializer):
    class Meta:
        model = SearchMiss
        fields = ("id", "phrase", "quality", "count", "last_searched_at")
        read_only_fields = fields


class SearchMissQuerySerializer(serializers.Serializer):
    quality = serializers.ChoiceField(choices=SearchMiss.Quality.choices, required=False)


class PackageComponentWriteSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=1, max_value=2147483647)

    class Meta:
        model = PackageComponent
        fields = ("model", "quantity", "essential")


class PackageWriteSerializer(serializers.Serializer):
    slug = serializers.SlugField(max_length=80)
    labels = TranslatedText(max_length=120)
    description = TranslatedText(max_length=10000, required=False)
    components = PackageComponentWriteSerializer(many=True, allow_empty=False, max_length=50)


class StaffPackageSerializer(serializers.ModelSerializer):
    current_version = PackageVersionSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Package
        fields = ("id", "slug", "status", "current_version")
        read_only_fields = fields
