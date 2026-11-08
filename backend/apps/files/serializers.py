from rest_framework import serializers

from .models import FileObject


class AvatarSerializer(serializers.Serializer):
    file_id = serializers.UUIDField(read_only=True)
    download_url = serializers.CharField(read_only=True)
    download_reference = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class UploadSerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=["avatar"])
    file = serializers.FileField()


class FileSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = FileObject
        fields = ("id", "purpose", "state", "error_code", "created_at", "expires_at")
        read_only_fields = fields
