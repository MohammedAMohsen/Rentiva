from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import FileObject
from .services import can_preview_catalog_image, catalog_preview_descriptor


class AvatarSerializer(serializers.Serializer):
    file_id = serializers.UUIDField(read_only=True)
    download_url = serializers.CharField(read_only=True)
    download_reference = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class UploadSerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=FileObject.Purpose.choices)
    file = serializers.FileField()
    booking_id = serializers.UUIDField(required=False)


class CatalogPreviewSerializer(serializers.Serializer):
    url = serializers.CharField(read_only=True)
    download_reference = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class FileSerializer(serializers.ModelSerializer):
    preview = serializers.SerializerMethodField()

    @extend_schema_field(CatalogPreviewSerializer(allow_null=True))
    def get_preview(self, instance):
        if can_preview_catalog_image(instance):
            request = self.context.get("request")
            version = request.version if request else "v1"
            descriptor = catalog_preview_descriptor(instance, version=version)
            return CatalogPreviewSerializer(descriptor).data
        return None
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = FileObject
        fields = ("id", "purpose", "state", "error_code", "created_at", "expires_at", "preview")
        read_only_fields = fields
