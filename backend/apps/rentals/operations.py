from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.accounts.operating import lock_operating_state

from .availability import check_availability_groups
from .booking import BookingConflict, lock_models
from .changes import _assert_current, _get_booking
from .models import Allocation, Booking, CapacityDemand, Inspection, PriceSegment, Unit


def lock_operation_booking(actor, booking_id, *, staff=True, check_closure=False):
    if not actor.is_authenticated:
        raise NotAuthenticated()
    owner_id = Booking.objects.filter(pk=booking_id).values_list("customer_id", flat=True).first()
    lock_access(actor, "operations" if staff else None, owners=[owner_id] if owner_id else [])
    if check_closure:
        lock_operating_state(require_open=False)
    return _get_booking(booking_id, owner=None if staff else actor)


def active_allocations(booking):
    return Allocation.objects.filter(demand__booking=booking, active=True)


def latest_inspections(allocation_ids, kind):
    return {
        row.allocation_id: row
        for row in Inspection.objects.filter(
            allocation_id__in=allocation_ids,
            kind=kind,
            inspection__isnull=True,
        )
        .order_by("allocation_id", "-recorded_at", "-pk")
        .distinct("allocation_id")
    }


def ready_preparation(booking, units):
    allocations = list(active_allocations(booking).select_related("unit__model").order_by("pk"))
    prepared = latest_inspections([row.pk for row in allocations], Inspection.Kind.HANDOVER)
    in_use = Allocation.objects.filter(
        unit_id__in=units,
        active=True,
        handed_over_at__isnull=False,
    ).exists()
    now = timezone.now()
    if (
        not allocations
        or len(prepared) != len(allocations)
        or in_use
        or any(
            unit.physical_state != Unit.State.READY
            or (unit.available_after is not None and unit.available_after > now)
            for unit in units.values()
        )
    ):
        raise BookingConflict("unit_not_ready", "Every assigned unit must be ready for handover.")
    if any(
        prepared[row.pk].unit_condition_version != units[row.unit_id].condition_version
        for row in allocations
    ):
        raise BookingConflict("preparation_changed", "Review a fresh preparation after inspection.")
    return allocations


def lock_operation_units(booking, extra_ids=()):
    models = set(booking.current_revision.lines.values_list("model_id", flat=True))
    lock_models(models)
    # Read assignments only after locking the models used by inventory writers.
    active_ids = set(active_allocations(booking).values_list("unit_id", flat=True))
    return {
        unit.pk: unit
        for unit in Unit.objects.select_for_update()
        .filter(pk__in=active_ids.union(extra_ids), model_id__in=models)
        .order_by("pk")
    }


def verify_assignment(booking, proposals, *, suggest=False):
    periods = defaultdict(list)
    units = defaultdict(list)
    slots = defaultdict(list)
    for slot_id, model_id, period, unit_id in proposals:
        periods[model_id].append((period, 1))
        units[model_id].append(unit_id)
        slots[model_id].append(slot_id)
    schedule = booking.current_revision.operating_version.configuration["calendar"]
    statuses = check_availability_groups(
        periods,
        attempts=schedule["allocation_attempts"],
        milliseconds=schedule["allocation_ms"],
        exclude_booking=booking.pk,
        pinned=units,
        suggest=suggest,
    )
    if any(result.status == "verification_unavailable" for result in statuses.values()):
        raise BookingConflict("verification_unavailable", "Availability could not be verified.")
    if all(result.status == "available" for result in statuses.values()):
        return
    alternatives = []
    if suggest and all(
        result.status == "available" or result.assignment for result in statuses.values()
    ):
        alternatives = [
            {"slot_id": slot, "unit_id": unit}
            for model_id, result in statuses.items()
            for slot, unit in zip(
                slots[model_id], result.assignment or units[model_id], strict=True
            )
        ]
    raise BookingConflict(
        "allocation_conflict",
        "This assignment conflicts with available capacity.",
        alternatives=alternatives,
    )


@transaction.atomic
def prepare_booking(actor, booking_id, sequence, preparation):
    from .inspection_photos import link_inspection_photos

    booking = lock_operation_booking(actor, booking_id)
    _assert_current(booking, sequence)
    assignments = {slot: details["unit_id"] for slot, details in preparation.items()}
    unit_ids = set(assignments.values())
    units = lock_operation_units(booking, unit_ids)
    if booking.no_show_at is None or booking.no_show_at <= timezone.now():
        raise BookingConflict("pickup_day_ended", "The pickup day has ended.")
    demands = {
        demand.line_key: demand
        for demand in CapacityDemand.objects.filter(booking=booking, active=True)
    }
    slots = set(
        PriceSegment.objects.filter(line__revision=booking.current_revision).values_list(
            "slot_id", "slot__line_key"
        )
    )
    if set(assignments) != {slot_id for slot_id, _ in slots}:
        raise ValidationError({"assignments": "Assign one unit to every current booking slot."})
    if unit_ids - units.keys():
        raise ValidationError({"assignments": "Choose units from the booked models."})
    proposals = []
    for slot_id, line_key in sorted(slots):
        demand = demands[line_key]
        unit = units[assignments[slot_id]]
        if unit.model_id != demand.model_id:
            raise ValidationError(
                {"assignments": "Choose a unit of the model booked for that slot."}
            )
        proposals.append((slot_id, demand.model_id, demand.period, unit.pk))
    verify_assignment(booking, proposals, suggest=True)

    existing = {row.slot_id: row for row in active_allocations(booking)}
    to_replace = [row.pk for slot, row in existing.items() if assignments.get(slot) != row.unit_id]
    Allocation.objects.filter(pk__in=to_replace).update(active=False)
    Allocation.objects.bulk_create(
        [
            Allocation(
                demand=demands[line_key],
                slot_id=slot,
                unit_id=assignments[slot],
                period=demands[line_key].period,
            )
            for slot, line_key in sorted(slots)
            if slot not in existing or existing[slot].unit_id != assignments[slot]
        ]
    )
    allocations = list(active_allocations(booking).order_by("pk"))
    previous = latest_inspections([row.pk for row in allocations], Inspection.Kind.HANDOVER)
    now = timezone.now()
    for allocation in allocations:
        values = dict(preparation[allocation.slot_id])
        values.pop("unit_id")
        photos = values.pop("photos", [])
        inspection = Inspection.objects.create(
            actor=actor,
            allocation=allocation,
            kind=Inspection.Kind.HANDOVER,
            result=Inspection.Result.CLEAR,
            recorded_at=now,
            supersedes=previous.get(allocation.pk),
            unit_condition_version=units[allocation.unit_id].condition_version,
            **values,
        )
        link_inspection_photos(actor, booking, inspection, photos)
    booking.state = Booking.State.PREPARING
    # This timestamp is also the customer's preparation version. Keep it
    # distinct when two preparations share a clock tick or the clock moves back.
    prepared_at = now
    if booking.prepared_at is not None:
        prepared_at = max(now, booking.prepared_at + timedelta(microseconds=1))
    booking.prepared_at = prepared_at
    booking.save(update_fields=["state", "prepared_at"])
    AuditEvent.objects.create(
        actor=actor, action="booking.prepared", object_ref=f"booking:{booking.pk}"
    )
    return booking
