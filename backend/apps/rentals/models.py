import uuid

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

    class Meta:
        constraints = [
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


class Booking(models.Model):
    class State(models.TextChoices):
        CONFIRMED = "confirmed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    current_revision = models.ForeignKey(
        "Revision", null=True, related_name="+", on_delete=models.PROTECT
    )
    state = models.CharField(max_length=16, choices=State, default=State.CONFIRMED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["customer", "-created_at", "-id"])]


class Revision(models.Model):
    booking = models.ForeignKey(Booking, related_name="revisions", on_delete=models.PROTECT)
    sequence = models.PositiveIntegerField()
    quote = models.OneToOneField(Quote, related_name="confirmed_revision", on_delete=models.PROTECT)
    pickup_at = models.DateTimeField()
    due_at = models.DateTimeField()
    operating_version = models.ForeignKey("accounts.OperatingVersion", on_delete=models.PROTECT)
    policy = models.ForeignKey("accounts.PolicyVersion", on_delete=models.PROTECT)
    currency = models.CharField(max_length=3)
    currency_exponent = models.PositiveSmallIntegerField()
    rent_minor = models.PositiveBigIntegerField()
    deposit_minor = models.PositiveBigIntegerField()
    agreement = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["booking", "sequence"], name="booking_revision_unique"),
            models.CheckConstraint(
                condition=Q(due_at__gt=models.F("pickup_at")), name="revision_period_valid"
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

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=models.F("start_date")), name="price_segment_period_valid"
            ),
        ]


class OperationIntent(models.Model):
    class Action(models.TextChoices):
        BOOKING_CONFIRM = "booking_confirm"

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
