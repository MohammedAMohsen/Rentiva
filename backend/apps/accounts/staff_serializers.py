from rest_framework import serializers

from .access import GRANTS
from .models import OperatingVersion, PolicyVersion, StaffAccess, StaffInvitation


class GrantsSerializer(serializers.Serializer):
    grants = serializers.ListField(child=serializers.ChoiceField(choices=GRANTS))


class InvitationCreateSerializer(GrantsSerializer):
    email = serializers.EmailField()


class InvitationAcceptSerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=1000, trim_whitespace=False)


class StaffSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = StaffAccess
        fields = ("user_id", "email", "grants", "updated_at")
        read_only_fields = fields


class InvitationSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = StaffInvitation
        fields = (
            "id",
            "email",
            "grants",
            "created_at",
            "expires_at",
            "accepted_at",
            "revoked_at",
            "delivery_state",
        )
        read_only_fields = fields


class PolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = PolicyVersion
        fields = ("id", "terms", "published_at")
        read_only_fields = fields


class OperatingWriteSerializer(serializers.Serializer):
    configuration = serializers.DictField()
    commercial_enabled = serializers.BooleanField(default=False)
    terms = serializers.DictField(
        child=serializers.CharField(max_length=20000), required=False,
    )

    def validate_terms(self, value):
        if set(value) != {"ar", "en"}:
            raise serializers.ValidationError("Provide both Arabic and English terms.")
        return value

    def validate_configuration(self, value):
        # Only public/contact presentation belongs in the first configuration
        # slice. Calendar, currency and opening policy await their own review.
        allowed = {"pickup_address", "pickup_directions", "contact_email"}
        if set(value) - allowed:
            raise serializers.ValidationError("Unsupported operating configuration field.")
        for key, item in value.items():
            if not isinstance(item, str) or len(item) > 1000:
                raise serializers.ValidationError("Use text values of at most 1000 characters.")
            if key == "contact_email":
                serializers.EmailField().run_validation(item)
        return value


class OperatingSerializer(serializers.ModelSerializer):
    policy = PolicySerializer(read_only=True)

    class Meta:
        model = OperatingVersion
        fields = (
            "id", "configuration", "commercial_enabled", "gateway_state", "created_at", "policy",
        )
        read_only_fields = fields


class OperatingStatusSerializer(serializers.Serializer):
    rentals_enabled = serializers.BooleanField(read_only=True)
    topups_enabled = serializers.BooleanField(read_only=True)
    gateway_enabled = serializers.BooleanField(read_only=True)
