from rest_framework import serializers

from .bell import HIGH, category
from .content import event_document
from .links import page_path
from .models import Delivery, DeliveryAttempt, DeliveryReconciliation, Notification

CATEGORY_CHOICES = ("money", "booking", "claim", "support", "security", "team", "account")


class NotificationTextSerializer(serializers.Serializer):
    """The parts of a notification that come from its document."""

    category = serializers.ChoiceField(choices=CATEGORY_CHOICES)
    importance = serializers.ChoiceField(choices=("normal", "high"))
    audience = serializers.ChoiceField(choices=("customer", "staff"))
    title = serializers.CharField()
    body = serializers.CharField()
    link = serializers.CharField(help_text="A page path on the site, never an API path.")
    receipt_number = serializers.CharField(allow_null=True)


class NotificationSerializer(NotificationTextSerializer, serializers.ModelSerializer):
    kind = serializers.CharField(source="event.kind", read_only=True)
    resource_id = serializers.UUIDField(source="event.resource_ref", read_only=True)
    occurrence_id = serializers.UUIDField(
        source="event.occurrence_ref", allow_null=True, read_only=True
    )

    class Meta:
        model = Notification
        fields = (
            "id",
            "kind",
            "category",
            "importance",
            "audience",
            "title",
            "body",
            "link",
            "receipt_number",
            "resource_id",
            "occurrence_id",
            "created_at",
            "read_at",
        )
        read_only_fields = fields

    def to_representation(self, notice):
        event = notice.event
        document = event_document(event)
        receipt = getattr(event, "receipt", None)
        notice.category = category(event)
        notice.importance = "high" if event.kind in HIGH else "normal"
        notice.audience = "staff" if event.kind.startswith("staff.") else "customer"
        notice.title, notice.body = document.title, document.summary
        notice.link = page_path(event)
        notice.receipt_number = receipt.number if receipt else None
        return super().to_representation(notice)


class BellQuerySerializer(serializers.Serializer):
    unread = serializers.BooleanField(default=False)


class ReadAllSerializer(serializers.Serializer):
    up_to = serializers.IntegerField(
        min_value=1, help_text="The newest notification id the person has been shown."
    )


class UnreadSerializer(serializers.Serializer):
    unread = serializers.IntegerField()


class NotificationPreferenceSerializer(serializers.Serializer):
    """Mail a person may stop. Money, security and return mail is not here on purpose."""

    support_email = serializers.BooleanField(source="email_enabled", required=False)
    pickup_reminder_email = serializers.BooleanField(required=False)
    staff_digest_email = serializers.BooleanField(required=False)

    def validate(self, values):
        if not values or set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Send one or more of the listed choices only.")
        return values


class ResendSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)

    def validate(self, values):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Unknown review field.")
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
    kind = serializers.CharField(source="notification.event.kind", read_only=True)
    grouped_into_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Delivery
        fields = (
            "id",
            "logical_key",
            "kind",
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
