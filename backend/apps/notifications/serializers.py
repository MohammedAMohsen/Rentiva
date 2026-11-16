from rest_framework import serializers

from .models import Delivery, DeliveryAttempt, DeliveryReconciliation


class UnreadSerializer(serializers.Serializer):
    unread = serializers.IntegerField()


class NotificationPreferenceSerializer(serializers.Serializer):
    support_email = serializers.BooleanField()

    def validate(self, values):
        if set(self.initial_data) - {"support_email"}:
            raise serializers.ValidationError("Only support_email may be changed.")
        return values


class MatchSerializer(serializers.Serializer):
    attempt_id = serializers.UUIDField()
    outcome = serializers.ChoiceField(choices=["accepted", "temporary", "permanent"])
    reason = serializers.CharField(max_length=300)
    evidence = serializers.RegexField(r"^[A-Za-z0-9_./:-]{1,128}$")

    def validate(self, values):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Unknown review field.")
        return values


class ReconciliationSerializer(serializers.ModelSerializer):
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = DeliveryReconciliation
        fields = ("actor_id", "source", "outcome", "reason", "evidence", "created_at")
        read_only_fields = fields


class AttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryAttempt
        fields = (
            "id",
            "number",
            "outcome",
            "started_at",
            "lease_until",
            "resolved_at",
            "provider_ref",
        )
        read_only_fields = fields


class DeliverySerializer(serializers.ModelSerializer):
    grouped_into_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Delivery
        fields = (
            "id",
            "logical_key",
            "channel",
            "state",
            "outcome",
            "due_at",
            "available_at",
            "lease_until",
            "attempts",
            "accepted_at",
            "grouped_into_id",
        )
        read_only_fields = fields


class DeliveryDetailSerializer(DeliverySerializer):
    history = AttemptSerializer(many=True, read_only=True)

    class Meta(DeliverySerializer.Meta):
        fields = (*DeliverySerializer.Meta.fields, "history")
        read_only_fields = fields


class DeliveryStatusSerializer(serializers.Serializer):
    pending = serializers.IntegerField()
    unknown = serializers.IntegerField()
    needs_review = serializers.IntegerField()
    oldest_due_at = serializers.DateTimeField(allow_null=True)
