from rest_framework import serializers

from .models import Conversation


class ConversationCreateSerializer(serializers.Serializer):
    booking_id = serializers.UUIDField(required=False)
    topup_id = serializers.UUIDField(required=False)


class ConversationSerializer(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(read_only=True, allow_null=True)
    booking_number = serializers.CharField(
        source="booking.number", read_only=True, allow_null=True
    )
    topup_id = serializers.UUIDField(source="topup.public_id", read_only=True, allow_null=True)
    booking_state = serializers.CharField(source="booking.state", read_only=True, allow_null=True)
    topup_state = serializers.CharField(source="topup.state", read_only=True, allow_null=True)

    class Meta:
        model = Conversation
        fields = (
            "id",
            "state",
            "booking_id",
            "booking_number",
            "booking_state",
            "topup_id",
            "topup_state",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class SupportAssignmentSerializer(serializers.Serializer):
    agent_id = serializers.IntegerField(allow_null=True, min_value=1)


class QueueSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    state = serializers.CharField()
    assigned_to_id = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()


class SendMessageSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=10000)
    files = serializers.ListField(child=serializers.UUIDField(), max_length=3, required=False)
    important = serializers.BooleanField(default=False)


class MessageSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    body = serializers.CharField()
    from_staff = serializers.BooleanField()
    important = serializers.BooleanField()
    created_at = serializers.DateTimeField()
    shown_at = serializers.DateTimeField(allow_null=True)
    files = serializers.SerializerMethodField()

    def get_files(self, instance) -> list[str]:
        return [
            str(attachment.file.public_id)
            for attachment in instance.attachments.all()
            if attachment.file.state == "ready"
        ]


class MessagePageSerializer(serializers.Serializer):
    results = MessageSerializer(many=True)
    after = serializers.UUIDField()
    before = serializers.UUIDField()
    has_more = serializers.BooleanField()


class CursorQuerySerializer(serializers.Serializer):
    after = serializers.UUIDField(required=False)
    before = serializers.UUIDField(required=False)


class ReceiptSerializer(serializers.Serializer):
    messages = serializers.ListField(
        child=serializers.UUIDField(), max_length=100, allow_empty=False
    )


class ReceiptResultSerializer(serializers.Serializer):
    acknowledged = serializers.IntegerField()


class StateSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=["open", "closed"])


class PreferenceSerializer(serializers.Serializer):
    email_enabled = serializers.BooleanField()


class HoursSerializer(serializers.Serializer):
    configured = serializers.BooleanField()
    open = serializers.BooleanField()
    next_opening = serializers.DateTimeField(allow_null=True)
    timezone = serializers.CharField(required=False)
    weekdays = serializers.ListField(child=serializers.IntegerField(), required=False)
    opens = serializers.CharField(required=False)
    closes = serializers.CharField(required=False)
    holidays = serializers.ListField(child=serializers.DateField(), required=False)


class PreservationSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    reason = serializers.CharField(max_length=500)
