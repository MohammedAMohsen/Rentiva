from django.contrib.postgres.fields import DateTimeRangeField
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
