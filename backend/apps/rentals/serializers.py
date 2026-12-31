from rest_framework import serializers

from .models import Unit, UnitBlock, UnitRepair


def staff_name(user):
    return user.get_full_name() or user.username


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


class RepairWriteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500, help_text="What was repaired or found.")


class RepairSerializer(serializers.ModelSerializer):
    inspection_id = serializers.UUIDField(allow_null=True, read_only=True)
    recorded_by = serializers.SerializerMethodField()

    def get_recorded_by(self, repair) -> str:
        return staff_name(repair.actor)

    class Meta:
        model = UnitRepair
        fields = ("id", "inspection_id", "note", "repaired_at", "recorded_by")
        read_only_fields = fields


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
