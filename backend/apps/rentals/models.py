import uuid
from secrets import randbelow

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.contrib.postgres.indexes import GistIndex
from django.db import models
from django.db.models import Q


class Unit(models.Model):
    class State(models.TextChoices):
        READY = "ready"
        INSPECTION = "inspection"
        MAINTENANCE = "maintenance"
        RETIRED = "retired"

    model = models.ForeignKey(
        "catalog.EquipmentModel", on_delete=models.PROTECT, related_name="units"
    )
    asset_no = models.CharField(max_length=80, unique=True)
    serial_no = models.CharField(max_length=80, blank=True)
    physical_state = models.CharField(max_length=16, choices=State, default=State.READY)
    retired_at = models.DateTimeField(null=True, editable=False)
    available_after = models.DateTimeField(null=True, editable=False)
    latest_return_inspection = models.ForeignKey(
        "Inspection",
        null=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name="+",
    )
    condition_version = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        ordering = ["asset_no", "pk"]
        indexes = [models.Index(fields=["model", "physical_state"])]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(physical_state="retired", retired_at__isnull=False)
                    | (~Q(physical_state="retired") & Q(retired_at__isnull=True))
                ),
                name="unit_retired_timestamp",
            ),
        ]


class UnitBlock(models.Model):
    class Kind(models.TextChoices):
        MAINTENANCE = "maintenance"
        UNAVAILABLE = "unavailable"

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="blocks")
    period = DateTimeRangeField()
    kind = models.CharField(max_length=16, choices=Kind)
    reason = models.CharField(max_length=500)
    cancelled_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["period", "pk"]
        indexes = [GistIndex(fields=["period"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    period__isempty=False,
                    period__lower_inf=False,
                    period__upper_inf=False,
                    period__lower_inc=True,
                    period__upper_inc=False,
                ),
                name="unit_block_bounded_half_open",
            ),
        ]


class CapacityDemand(models.Model):
    booking = models.ForeignKey("Booking", on_delete=models.PROTECT)
    line_key = models.UUIDField()
    model = models.ForeignKey("catalog.EquipmentModel", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    period = DateTimeRangeField()
    active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            GistIndex(
                fields=["model", "period"],
                condition=Q(active=True),
                name="active_capacity_period_gist",
            )
        ]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="capacity_positive_quantity"),
            models.CheckConstraint(
                condition=Q(
                    period__isempty=False,
                    period__lower_inf=False,
                    period__upper_inf=False,
                    period__lower_inc=True,
                    period__upper_inc=False,
                ),
                name="capacity_bounded_half_open",
            ),
        ]


class RentalSlot(models.Model):
    booking = models.ForeignKey("Booking", on_delete=models.PROTECT)
    line_key = models.UUIDField()
    ordinal = models.PositiveIntegerField()
    deposit_minor = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["booking", "line_key", "ordinal"],
                name="rental_slot_unique",
            ),
        ]


class Allocation(models.Model):
    demand = models.ForeignKey(CapacityDemand, on_delete=models.PROTECT)
    slot = models.ForeignKey(RentalSlot, on_delete=models.PROTECT)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT)
    period = DateTimeRangeField()
    active = models.BooleanField(default=True)
    handed_over_at = models.DateTimeField(null=True, editable=False)
    due_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        indexes = [
            models.Index(
                fields=["unit", "due_at"],
                name="active_handed_unit_due_idx",
                condition=Q(active=True, handed_over_at__isnull=False),
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(handed_over_at__isnull=True, due_at__isnull=True)
                    | Q(handed_over_at__isnull=False, due_at__isnull=False)
                ),
                name="allocation_handover_has_due_at",
            ),
            models.CheckConstraint(
                condition=Q(
                    period__isempty=False,
                    period__lower_inf=False,
                    period__upper_inf=False,
                    period__lower_inc=True,
                    period__upper_inc=False,
                ),
                name="allocation_bounded_half_open",
            ),
            models.UniqueConstraint(
                fields=["slot"],
                condition=Q(active=True),
                name="allocation_active_slot_unique",
            ),
            ExclusionConstraint(
                name="allocation_active_unit_period_excl",
                expressions=[("unit", RangeOperators.EQUAL), ("period", RangeOperators.OVERLAPS)],
                condition=Q(active=True),
            ),
        ]


class Cart(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    guest_digest = models.CharField(max_length=64, null=True, unique=True, editable=False)
    start_date = models.DateField(null=True)
    end_date = models.DateField(null=True)
    revision = models.PositiveBigIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(guest_digest__isnull=True, expires_at__isnull=True)
                    | Q(owner__isnull=True, guest_digest__isnull=False, expires_at__isnull=False)
                ),
                name="cart_owner_or_guest",
            ),
            models.CheckConstraint(
                condition=(
                    Q(start_date__isnull=True, end_date__isnull=True)
                    | Q(
                        start_date__isnull=False,
                        end_date__gte=models.F("start_date"),
                        end_date__isnull=False,
                    )
                ),
                name="cart_valid_dates",
            ),
        ]


class CartLine(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="lines")
    model = models.ForeignKey("catalog.EquipmentModel", null=True, on_delete=models.PROTECT)
    package_version = models.ForeignKey(
        "catalog.PackageVersion", null=True, on_delete=models.PROTECT
    )
    excluded_optional = models.JSONField(default=list)
    quantity = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(model__isnull=False, package_version__isnull=True)
                    | Q(model__isnull=True, package_version__isnull=False)
                ),
                name="cart_line_model_or_package",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="cart_line_positive_quantity"),
        ]


class MergeIntent(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    guest_cart = models.OneToOneField(Cart, on_delete=models.PROTECT)
    account_revision = models.PositiveBigIntegerField()
    guest_revision = models.PositiveBigIntegerField()
    resolved_at = models.DateTimeField(null=True)
    resolution_digest = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["account", "resolved_at"])]
        ordering = ["id"]


class Quote(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="authored_quotes"
    )
    channel = models.CharField(max_length=16, default="cart", editable=False)
    cart = models.ForeignKey(Cart, null=True, on_delete=models.PROTECT)
    revision = models.PositiveBigIntegerField()
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    operating_version = models.ForeignKey("accounts.OperatingVersion", on_delete=models.PROTECT)
    policy = models.ForeignKey("accounts.PolicyVersion", null=True, on_delete=models.PROTECT)
    currency = models.CharField(max_length=3)
    currency_exponent = models.PositiveSmallIntegerField()
    rent_minor = models.PositiveBigIntegerField()
    deposit_minor = models.PositiveBigIntegerField()
    agreement = models.JSONField()
    phone_lines = models.JSONField(default=list, editable=False)


def new_booking_number():
    """A short number to say on the phone. It is random, so it does not reveal sales."""
    while True:
        number = f"RN-{100_000 + randbelow(900_000)}"
        # The unique constraint still decides if two bookings pick it at the same moment.
        if not Booking.objects.filter(number=number).exists():
            return number


class Booking(models.Model):
    class State(models.TextChoices):
        CONFIRMED = "confirmed"
        PREPARING = "preparing"
        HANDED_OVER = "handed_over"
        PARTIAL_RETURN = "partial_return"
        INSPECTION = "inspection"
        CLOSED = "closed"
        CANCELLED = "cancelled"
        NO_SHOW = "no_show"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(
        max_length=9, unique=True, default=new_booking_number, editable=False
    )
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    current_revision = models.ForeignKey(
        "Revision", null=True, related_name="+", on_delete=models.PROTECT
    )
    state = models.CharField(max_length=16, choices=State, default=State.CONFIRMED)
    created_at = models.DateTimeField(auto_now_add=True)
    no_show_at = models.DateTimeField(null=True)
    prepared_at = models.DateTimeField(null=True, editable=False)
    closed_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer", "-created_at", "-id"]),
            models.Index(
                fields=["no_show_at", "id"],
                name="booking_no_show_due_idx",
                condition=Q(state__in=["confirmed", "preparing"]),
            ),
        ]


class Revision(models.Model):
    booking = models.ForeignKey(Booking, related_name="revisions", on_delete=models.PROTECT)
    sequence = models.PositiveIntegerField()
    quote = models.OneToOneField(
        Quote, null=True, related_name="confirmed_revision", on_delete=models.PROTECT
    )
    change = models.OneToOneField(
        "BookingChange", null=True, related_name="result", on_delete=models.PROTECT
    )
    pickup_at = models.DateTimeField()
    due_at = models.DateTimeField()
    operating_version = models.ForeignKey("accounts.OperatingVersion", on_delete=models.PROTECT)
    policy = models.ForeignKey("accounts.PolicyVersion", on_delete=models.PROTECT)
    currency = models.CharField(max_length=3)
    currency_exponent = models.PositiveSmallIntegerField()
    rent_minor = models.PositiveBigIntegerField()
    deposit_minor = models.PositiveBigIntegerField()
    agreement = models.JSONField()

    @property
    def result_state(self):
        if self.change_id and self.change.kind == BookingChange.Kind.EXTEND:
            return self.change.difference["operational_state"]
        if self.change_id and self.change.kind == BookingChange.Kind.NO_SHOW:
            return Booking.State.NO_SHOW
        if self.change_id and not self.agreement["items"]:
            return Booking.State.CANCELLED
        return Booking.State.CONFIRMED

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["booking", "sequence"], name="booking_revision_unique"),
            models.CheckConstraint(
                condition=Q(due_at__gt=models.F("pickup_at")), name="revision_period_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(quote__isnull=False, change__isnull=True)
                    | Q(quote__isnull=True, change__isnull=False)
                ),
                name="revision_one_origin",
            ),
        ]


class BookingChange(models.Model):
    class Kind(models.TextChoices):
        AMEND = "amend"
        EXTEND = "extend"
        CANCEL = "cancel"
        COMPANY_INABILITY = "company_inability"
        NO_SHOW = "no_show"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    base = models.ForeignKey(Revision, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    kind = models.CharField(max_length=24, choices=Kind)
    requested = models.JSONField(default=dict)
    difference = models.JSONField()
    expires_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["base"], condition=Q(kind="no_show"), name="one_no_show_per_revision"
            ),
        ]


class BookingLine(models.Model):
    revision = models.ForeignKey(Revision, related_name="lines", on_delete=models.PROTECT)
    line_key = models.UUIDField(default=uuid.uuid4, editable=False)
    model = models.ForeignKey("catalog.EquipmentModel", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    package = models.SlugField(max_length=80, blank=True)
    package_version = models.PositiveIntegerField(null=True)
    essential = models.BooleanField(null=True)
    rent_minor = models.PositiveBigIntegerField()
    deposit_minor = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["revision", "line_key"], name="revision_line_key_unique"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="booking_line_positive_quantity"
            ),
        ]


class PriceSegment(models.Model):
    line = models.ForeignKey(BookingLine, on_delete=models.PROTECT)
    slot = models.ForeignKey(RentalSlot, on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()
    daily_minor = models.PositiveBigIntegerField()
    price_version = models.PositiveIntegerField(null=True)
    original = models.ForeignKey("self", null=True, related_name="copies", on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=models.F("start_date")), name="price_segment_period_valid"
            ),
        ]


class OperationIntent(models.Model):
    class Action(models.TextChoices):
        BOOKING_CONFIRM = "booking_confirm"
        BOOKING_CHANGE = "booking_change"
        COMPANY_INABILITY = "company_inability"

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=32, choices=Action)
    key = models.CharField(max_length=128)
    payload_digest = models.CharField(max_length=64)
    result = models.ForeignKey(Revision, null=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "action", "key"], name="actor_operation_key_unique"
            ),
        ]


class PickupCode(models.Model):
    booking = models.OneToOneField(Booking, on_delete=models.PROTECT)
    digest = models.CharField(max_length=64, blank=True, editable=False)
    recipient_name = models.CharField(max_length=301, blank=True)
    prepared_at = models.DateTimeField()
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)
    failed_since = models.DateTimeField(null=True)
    failures = models.PositiveSmallIntegerField(default=0)


class UnitRepair(models.Model):
    """A unit went back into service. The inspection that took it out is not changed."""

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="repairs")
    # Empty when the team sent the unit to maintenance without a return inspection.
    inspection = models.ForeignKey(
        "Inspection", null=True, on_delete=models.PROTECT, related_name="repairs"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    note = models.CharField(max_length=500)
    repaired_at = models.DateTimeField()

    class Meta:
        ordering = ["-repaired_at", "-pk"]


class ReturnRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    allocation = models.OneToOneField(
        Allocation,
        on_delete=models.PROTECT,
        related_name="return_record",
    )
    returned_at = models.DateTimeField()
    due_at = models.DateTimeField()
    inspect_by = models.DateTimeField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class Inspection(models.Model):
    class Kind(models.TextChoices):
        HANDOVER = "handover"
        RETURN = "return"

    class Result(models.TextChoices):
        CLEAR = "clear"
        MISSING = "missing"
        DAMAGED = "damaged"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    allocation = models.ForeignKey(Allocation, on_delete=models.PROTECT, related_name="inspections")
    kind = models.CharField(max_length=12, choices=Kind)
    result = models.CharField(max_length=12, choices=Result)
    recorded_at = models.DateTimeField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    accessories = models.JSONField(default=list)
    condition = models.CharField(max_length=500)
    customer_note = models.CharField(max_length=500, blank=True)
    team_note = models.CharField(max_length=500, blank=True)
    correction_reason = models.CharField(max_length=500, blank=True)
    supersedes = models.OneToOneField("self", null=True, on_delete=models.PROTECT)
    unit_condition_version = models.UUIDField(null=True, editable=False)

    class Meta:
        indexes = [models.Index(fields=["allocation", "kind", "-recorded_at"])]


class InspectionPhoto(models.Model):
    file = models.OneToOneField("files.FileObject", on_delete=models.PROTECT)
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT)
    inspection = models.ForeignKey(
        Inspection, null=True, on_delete=models.PROTECT, related_name="photos"
    )


class OperationalIssue(models.Model):
    class Kind(models.TextChoices):
        LATE = "late"
        LATE_REVIEW = "late_review"
        DAMAGED = "damaged"
        MISSING = "missing"
        INSPECTION_OVERDUE = "inspection_overdue"

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT)
    allocation = models.ForeignKey(Allocation, on_delete=models.PROTECT)
    kind = models.CharField(max_length=24, choices=Kind)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["allocation", "kind"],
                condition=Q(closed_at__isnull=True),
                name="active_allocation_issue_unique",
            ),
        ]
        indexes = [models.Index(fields=["booking", "closed_at"])]


class EmergencyClosure(models.Model):
    period = DateTimeRangeField()
    reason = models.CharField(max_length=500)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, editable=False)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name="+",
    )
    cancel_reason = models.CharField(max_length=500, blank=True, editable=False)
    # The end announced at first, when a closure that had begun was cancelled.
    planned_end = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["-recorded_at", "-pk"]
        indexes = [GistIndex(fields=["period"], name="emergency_closure_period_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    period__isempty=False,
                    period__lower_inf=False,
                    period__upper_inf=False,
                    period__lower_inc=True,
                    period__upper_inc=False,
                ),
                name="emergency_closure_bounded_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(cancelled_at__isnull=True, cancelled_by__isnull=True, cancel_reason="")
                    | (
                        Q(cancelled_at__isnull=False, cancelled_by__isnull=False)
                        & ~Q(cancel_reason="")
                    )
                ),
                name="emergency_closure_cancel_complete",
            ),
        ]
