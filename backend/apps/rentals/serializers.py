from rest_framework import serializers

from .models import Unit, UnitBlock


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ("id", "model", "asset_no", "serial_no", "physical_state", "retired_at")
        read_only_fields = fields


class UnitCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ("model", "asset_no", "serial_no")


class UnitUpdateSerializer(serializers.Serializer):
    serial_no = serializers.CharField(max_length=80, allow_blank=True, required=False)
    physical_state = serializers.ChoiceField(choices=Unit.State.choices, required=False)


class BlockWriteSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    kind = serializers.ChoiceField(choices=UnitBlock.Kind.choices)
    reason = serializers.CharField(max_length=500)


class BlockSerializer(serializers.ModelSerializer):
    starts_at = serializers.DateTimeField(source="period.lower", read_only=True)
    ends_at = serializers.DateTimeField(source="period.upper", read_only=True)

    class Meta:
        model = UnitBlock
        fields = ("id", "unit", "starts_at", "ends_at", "kind", "reason", "cancelled_at")
        read_only_fields = fields
