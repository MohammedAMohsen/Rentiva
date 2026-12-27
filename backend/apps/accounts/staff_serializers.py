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
    configuration = serializers.DictField(
        help_text=(
            "Allowlisted pickup details and optional versioned currency and calendar. "
            "Optional cancellation.grace_minutes (0-120, default 60) applies to new bookings. "
            "Omitted cancellation, currency and calendar inherit from the active version."
        )
    )
    commercial_enabled = serializers.BooleanField(default=False)
    terms = serializers.DictField(
        child=serializers.CharField(max_length=20000),
        required=False,
    )

    def validate_terms(self, value):
        if set(value) != {"ar", "en"}:
            raise serializers.ValidationError("Provide both Arabic and English terms.")
        return value

    def validate_configuration(self, value):
        public_fields = {"pickup_address", "pickup_directions", "contact_email"}
        if set(value) - public_fields - {"calendar", "currency", "public_pages", "cancellation"}:
            raise serializers.ValidationError("Unsupported operating configuration field.")
        if "public_pages" in value:
            from apps.catalog.content_serializers import PublicPageWriteSerializer

            pages = serializers.ListSerializer(
                child=PublicPageWriteSerializer(), max_length=50
            ).run_validation(value["public_pages"])
            slugs = [page["slug"] for page in pages]
            if len(slugs) != len(set(slugs)):
                raise serializers.ValidationError("Use distinct public page slugs.")
            value = {**value, "public_pages": pages}
        for key in public_fields & value.keys():
            item = value[key]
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
            "id",
            "configuration",
            "commercial_enabled",
            "gateway_state",
            "created_at",
            "policy",
        )
        read_only_fields = fields


class OperatingStatusSerializer(serializers.Serializer):
    rentals_enabled = serializers.BooleanField(read_only=True)
    topups_enabled = serializers.BooleanField(read_only=True)
    gateway_enabled = serializers.BooleanField(read_only=True)
