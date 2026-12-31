import re
from datetime import date

from django.db.models import Prefetch, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.catalog.validation import search_key

from .inspection_photos import PHOTO_LIMIT
from .models import Allocation, Booking, EmergencyClosure, Inspection, PriceSegment, ReturnRecord
from .serializers import staff_name

MAX_ASSET_ID = 2**63 - 1


class RevisionWriteSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1, max_value=2**31 - 1)


class InspectionDetailsSerializer(serializers.Serializer):
    accessories = serializers.ListField(child=serializers.CharField(max_length=100), max_length=50)
    condition = serializers.CharField(max_length=500)
    customer_note = serializers.CharField(max_length=500, allow_blank=True, required=False)
    team_note = serializers.CharField(max_length=500, allow_blank=True, required=False)
    photos = serializers.ListField(
        child=serializers.UUIDField(), max_length=PHOTO_LIMIT, required=False
    )


class AssignmentSerializer(InspectionDetailsSerializer):
    slot_id = serializers.IntegerField(min_value=1, max_value=MAX_ASSET_ID)
    unit_id = serializers.IntegerField(min_value=1, max_value=MAX_ASSET_ID)


class PrepareSerializer(RevisionWriteSerializer):
    assignments = AssignmentSerializer(many=True, allow_empty=False, max_length=10000)

    def preparation(self):
        rows = self.validated_data["assignments"]
        values = {
            row["slot_id"]: {key: value for key, value in row.items() if key != "slot_id"}
            for row in rows
        }
        if len(rows) != len(values):
            raise serializers.ValidationError({"assignments": "Use each booking slot once."})
        return values


class PickupCodeRequestSerializer(RevisionWriteSerializer):
    prepared_at = serializers.DateTimeField()
    acknowledge_condition = serializers.BooleanField()
    recipient_name = serializers.CharField(max_length=301, required=False)

    def validate_acknowledge_condition(self, value):
        if not value:
            raise serializers.ValidationError("Acknowledge the prepared condition and accessories.")
        return value


class PickupCodeSerializer(serializers.Serializer):
    code = serializers.CharField()
    expires_at = serializers.DateTimeField()


class HandoverSerializer(RevisionWriteSerializer):
    code = serializers.CharField(write_only=True, max_length=64, trim_whitespace=False)
    recipient_name = serializers.CharField(max_length=301)
    identity_checked = serializers.BooleanField(default=False)


class InspectionWriteSerializer(InspectionDetailsSerializer):
    result = serializers.ChoiceField(choices=Inspection.Result.choices)
    supersedes = serializers.UUIDField(required=False)
    correction_reason = serializers.CharField(max_length=500, required=False)


class ReturnSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReturnRecord
        fields = ("id", "returned_at", "due_at", "inspect_by")


class InspectionSerializer(serializers.ModelSerializer):
    photos = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ListField(child=serializers.UUIDField()))
    def get_photos(self, item):
        return [
            str(photo.file.public_id) for photo in item.photos.all() if photo.file.state == "ready"
        ]

    class Meta:
        model = Inspection
        fields = (
            "id",
            "kind",
            "result",
            "recorded_at",
            "accessories",
            "condition",
            "customer_note",
            "photos",
            "supersedes",
        )


class StaffInspectionSerializer(InspectionSerializer):
    class Meta(InspectionSerializer.Meta):
        fields = (*InspectionSerializer.Meta.fields, "team_note", "correction_reason")


class AllocationSerializer(serializers.ModelSerializer):
    asset_no = serializers.CharField(source="unit.asset_no")
    return_record = ReturnSerializer(read_only=True, allow_null=True)
    inspections = InspectionSerializer(many=True, read_only=True)

    class Meta:
        model = Allocation
        fields = (
            "id",
            "slot_id",
            "unit_id",
            "asset_no",
            "handed_over_at",
            "due_at",
            "return_record",
            "inspections",
        )


class StaffAllocationSerializer(AllocationSerializer):
    inspections = StaffInspectionSerializer(many=True, read_only=True)


class BookingSlotSerializer(serializers.Serializer):
    slot_id = serializers.IntegerField()
    line_key = serializers.UUIDField()
    model_id = serializers.IntegerField()
    ordinal = serializers.IntegerField()
    requires_pickup_id = serializers.BooleanField()


class OperationalBookingSerializer(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(source="id")
    booking_number = serializers.CharField(source="number", read_only=True)
    revision = serializers.IntegerField(source="current_revision.sequence")
    pickup_at = serializers.DateTimeField(source="current_revision.pickup_at")
    due_at = serializers.DateTimeField(source="current_revision.due_at")
    allocations = serializers.SerializerMethodField()

    @extend_schema_field(AllocationSerializer(many=True))
    def get_allocations(self, booking):
        return AllocationSerializer(operation_allocations(booking), many=True).data

    class Meta:
        model = Booking
        fields = (
            "booking_id",
            "booking_number",
            "revision",
            "state",
            "pickup_at",
            "due_at",
            "prepared_at",
            "allocations",
        )


def operation_allocations(booking):
    inspections = Inspection.objects.prefetch_related("photos__file").order_by("recorded_at", "pk")
    return (
        Allocation.objects.filter(demand__booking=booking)
        .filter(Q(active=True) | Q(handed_over_at__isnull=False))
        .select_related("unit", "return_record")
        .prefetch_related(Prefetch("inspections", queryset=inspections))
        .order_by("slot_id")
    )


class StaffOperationalBookingSerializer(OperationalBookingSerializer):
    slots = serializers.SerializerMethodField()
    recipient_name = serializers.CharField(source="current_revision.agreement.contact.name")
    items = serializers.ListField(
        child=serializers.DictField(), source="current_revision.agreement.items"
    )

    @extend_schema_field(StaffAllocationSerializer(many=True))
    def get_allocations(self, booking):
        return StaffAllocationSerializer(operation_allocations(booking), many=True).data

    @extend_schema_field(BookingSlotSerializer(many=True))
    def get_slots(self, booking):
        return [
            {
                "slot_id": segment.slot_id,
                "line_key": str(segment.line.line_key),
                "model_id": segment.line.model_id,
                "ordinal": segment.slot.ordinal,
                "requires_pickup_id": segment.line.model.requires_pickup_id,
            }
            for segment in PriceSegment.objects.filter(line__revision=booking.current_revision)
            .select_related("line__model", "slot")
            .order_by("slot_id", "pk")
            .distinct("slot_id")
        ]

    class Meta(OperationalBookingSerializer.Meta):
        fields = (*OperationalBookingSerializer.Meta.fields, "slots", "recipient_name", "items")


class StaffBookingListSerializer(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(source="id")
    booking_number = serializers.CharField(source="number", read_only=True)
    revision = serializers.IntegerField(source="current_revision.sequence")
    pickup_at = serializers.DateTimeField(source="current_revision.pickup_at")
    due_at = serializers.DateTimeField(source="current_revision.due_at")
    at_risk = serializers.BooleanField()

    class Meta:
        model = Booking
        fields = (
            "booking_id", "booking_number", "revision", "state", "pickup_at", "due_at", "at_risk",
        )


class BookingSearchSerializer(serializers.Serializer):
    number = serializers.CharField(
        max_length=20,
        required=False,
        help_text="A booking number as the customer says it: RN-482731, rn 482731 or 482731.",
    )

    def validate_number(self, value):
        # Copied text can carry another dash, a "#" or a hidden direction mark.
        digits = re.fullmatch(r"(?:rn)?([0-9]{6})", re.sub(r"[\W_]+", "", search_key(value)))
        if not digits:
            raise serializers.ValidationError("A booking number is RN- and six digits.")
        return f"RN-{digits[1]}"


class CalendarQuerySerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, values):
        if (
            # The surrounding local midnights must also exist in UTC.
            values["start_date"] == date.min
            or values["end_date"] == date.max
            or not 0 <= (values["end_date"] - values["start_date"]).days <= 30
        ):
            raise serializers.ValidationError({"end_date": "Choose a range of up to 31 days."})
        return values


class ClosureWriteSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    reason = serializers.CharField(max_length=500)

    def validate(self, values):
        if values["starts_at"] >= values["ends_at"]:
            raise serializers.ValidationError({"ends_at": "The end must follow the start."})
        return values


class ClosureCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class ClosureSerializer(serializers.ModelSerializer):
    starts_at = serializers.DateTimeField(source="period.lower")
    ends_at = serializers.DateTimeField(
        source="period.upper",
        help_text="When a closure is cancelled after it began, this is the cancellation time.",
    )
    planned_ends_at = serializers.DateTimeField(
        source="planned_end",
        allow_null=True,
        help_text="The end first announced, when a closure that had begun was cancelled.",
    )
    recorded_by = serializers.SerializerMethodField()
    cancelled_by = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()

    def get_recorded_by(self, closure) -> str:
        return staff_name(closure.actor)

    def get_cancelled_by(self, closure) -> str | None:
        return staff_name(closure.cancelled_by) if closure.cancelled_by_id else None

    def get_can_cancel(self, closure) -> bool:
        return closure.cancelled_at is None and closure.period.upper > timezone.now()

    class Meta:
        model = EmergencyClosure
        fields = (
            "id", "starts_at", "ends_at", "planned_ends_at", "reason", "recorded_at",
            "recorded_by", "cancelled_at", "cancelled_by", "cancel_reason", "can_cancel",
        )
        read_only_fields = fields
