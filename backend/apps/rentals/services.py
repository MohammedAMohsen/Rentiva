from uuid import uuid4

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.catalog.models import CatalogStatus, EquipmentModel

from .booking import BookingConflict
from .models import Allocation, Inspection, ReturnRecord, Unit, UnitBlock, UnitRepair


def lock_unit(pk):
    # All inventory writers acquire the stable model lock before any unit lock.
    model_id = get_object_or_404(Unit.objects.only("model_id"), pk=pk).model_id
    EquipmentModel.objects.select_for_update().get(pk=model_id)
    return Unit.objects.select_for_update().get(pk=pk)


@transaction.atomic
def create_unit(actor, values):
    lock_access(actor, "operations")
    if set(values) - {"model", "asset_no", "serial_no"}:
        raise ValidationError({"unit": "Unsupported unit creation fields."})
    model = get_object_or_404(EquipmentModel.objects.select_for_update(), pk=values["model"].pk)
    if model.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"model": "Choose an active equipment model."})
    try:
        with transaction.atomic():
            item = Unit.objects.create(**values)
    except IntegrityError as error:
        if error.__cause__.sqlstate != "23505":
            raise
        raise ValidationError({"asset_no": "This asset number is already in use."}) from None
    AuditEvent.objects.create(
        actor=actor, action="inventory.unit_created", object_ref=f"unit:{item.pk}"
    )
    return item


@transaction.atomic
def update_unit(actor, pk, values):
    lock_access(actor, "operations")
    if set(values) - {"physical_state", "serial_no"}:
        raise ValidationError({"unit": "Unsupported unit update fields."})
    if "physical_state" in values and values["physical_state"] not in Unit.State.values:
        raise ValidationError({"physical_state": "Choose a supported unit state."})
    item = lock_unit(pk)
    if item.physical_state == Unit.State.RETIRED:
        if values == {"physical_state": Unit.State.RETIRED}:
            return item
        raise ValidationError({"physical_state": "Retired units cannot be changed."})
    if values.get("physical_state") == Unit.State.RETIRED:
        item.retired_at = timezone.now()
    if values.get("physical_state") == Unit.State.READY:
        returned = ReturnRecord.objects.filter(allocation__unit=item)
        if returned.exists():
            uninspected = returned.exclude(allocation__inspections__kind=Inspection.Kind.RETURN)
            latest_clear = Inspection.objects.filter(
                pk=item.latest_return_inspection_id,
                result=Inspection.Result.CLEAR,
            ).exists()
            if uninspected.exists():
                raise ValidationError({"physical_state": "Complete the latest return inspection."})
            if not latest_clear:
                raise ValidationError(
                    {"physical_state": "Record the repair to return this unit to service."}
                )
    old_state = item.physical_state
    if any(getattr(item, field) != value for field, value in values.items()):
        item.condition_version = uuid4()
    for field, value in values.items():
        setattr(item, field, value)
    item.save()
    if item.physical_state != old_state:
        AuditEvent.objects.create(
            actor=actor,
            action="inventory.unit_state",
            object_ref=f"unit:{item.pk}",
            changes={"from": old_state, "to": item.physical_state},
        )
    return item


@transaction.atomic
def record_repair(actor, pk, note):
    """Return a unit to service after a repair, or after what was missing is back.

    The inspection, the customer's history, the deposit and any claim stay as they are.
    """
    lock_access(actor, "operations")
    if not note.strip():
        raise ValidationError({"note": "Say what was repaired or found."})
    unit = lock_unit(pk)
    if Allocation.objects.filter(unit=unit, active=True, handed_over_at__isnull=False).exists():
        raise BookingConflict("unit_out", "This unit is with a customer.")
    waiting = ReturnRecord.objects.filter(allocation__unit=unit).exclude(
        allocation__inspections__kind=Inspection.Kind.RETURN
    )
    if unit.physical_state == Unit.State.INSPECTION or waiting.exists():
        raise BookingConflict("inspection_required", "Inspect the returned unit first.")
    if unit.physical_state != Unit.State.MAINTENANCE:
        raise BookingConflict("unit_not_in_maintenance", "This unit is not in maintenance.")
    repair = UnitRepair.objects.create(
        unit=unit,
        inspection_id=unit.latest_return_inspection_id,
        actor=actor,
        note=note,
        repaired_at=timezone.now(),
    )
    unit.physical_state = Unit.State.READY
    # A preparation reviewed before the repair must be reviewed again.
    unit.condition_version = uuid4()
    unit.save(update_fields=["physical_state", "condition_version"])
    AuditEvent.objects.create(
        actor=actor,
        action="inventory.unit_repaired",
        object_ref=f"unit:{unit.pk}",
        changes={"repair": repair.pk},
    )
    return unit


@transaction.atomic
def create_block(actor, unit_id, starts_at, ends_at, kind, reason):
    lock_access(actor, "operations")
    unit = lock_unit(unit_id)
    if unit.physical_state == Unit.State.RETIRED:
        raise ValidationError({"unit": "Retired units cannot receive new blocks."})
    if ends_at <= starts_at:
        raise ValidationError({"ends_at": "The end must follow the start."})
    period = (starts_at, ends_at)
    current = unit.blocks.filter(period=period, kind=kind, reason=reason, cancelled_at=None).first()
    if current:
        return current
    item = unit.blocks.create(period=period, kind=kind, reason=reason)
    unit.condition_version = uuid4()
    unit.save(update_fields=["condition_version"])
    AuditEvent.objects.create(
        actor=actor,
        action="inventory.block_created",
        object_ref=f"unitblock:{item.pk}",
    )
    return item


@transaction.atomic
def cancel_block(actor, unit_id, block_id):
    lock_access(actor, "operations")
    unit = lock_unit(unit_id)
    item = get_object_or_404(UnitBlock.objects.select_for_update(), unit=unit, pk=block_id)
    if not item.cancelled_at:
        item.cancelled_at = timezone.now()
        item.save(update_fields=["cancelled_at"])
        unit.condition_version = uuid4()
        unit.save(update_fields=["condition_version"])
        AuditEvent.objects.create(
            actor=actor,
            action="inventory.block_cancelled",
            object_ref=f"unitblock:{item.pk}",
        )
    return item
