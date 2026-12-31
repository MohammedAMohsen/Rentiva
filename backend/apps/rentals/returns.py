from collections import Counter
from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.operating import current_operating_version
from apps.notifications.services import record_result
from apps.wallet.booking_adjustments import release_inspected_deposit
from apps.wallet.ledger import LedgerBalanceError, lock_booking_wallet
from apps.wallet.models import SettlementCase

from .booking import BookingConflict
from .calendar import RentalCalendar
from .closures import elapsed_with_return_access
from .inspection_photos import CLAIM_KINDS, link_inspection_photos
from .models import Allocation, Booking, Inspection, OperationalIssue, ReturnRecord, Unit
from .operations import active_allocations, latest_inspections, lock_operation_booking

OUT_STATES = (Booking.State.HANDED_OVER, Booking.State.PARTIAL_RETURN)


def _returned_allocation(booking, allocation_id):
    return get_object_or_404(
        Allocation.objects.select_related("slot", "demand", "unit__model"),
        pk=allocation_id,
        demand__booking=booking,
        handed_over_at__isnull=False,
    )


def _lock_return_unit(allocation):
    from .services import lock_unit

    return lock_unit(allocation.unit_id)


@transaction.atomic
def receive_unit(actor, booking_id, allocation_id):
    booking = lock_operation_booking(actor, booking_id)
    allocation = _returned_allocation(booking, allocation_id)
    previous = ReturnRecord.objects.filter(allocation=allocation).first()
    if previous:
        return previous, False
    if booking.state not in OUT_STATES or not allocation.active:
        raise BookingConflict("booking_state_conflict", "This unit is not out on this booking.")
    unit = _lock_return_unit(allocation)
    now = timezone.now()
    calendar = RentalCalendar.from_configuration(
        booking.current_revision.operating_version.configuration
    )
    returned_day = now.astimezone(calendar.zone).date()
    opening_days = RentalCalendar.current(
        current_operating_version(), booking.current_revision.operating_version
    )
    inspect_day = opening_days.next_workday(returned_day)
    available_after = calendar.occupancy_end(
        returned_day, unit.model.handling_minutes, returned_at=now
    )
    if inspect_day is None or available_after is None:
        raise BookingConflict("verification_unavailable", "The return calendar is unavailable.")
    returned = ReturnRecord.objects.create(
        allocation=allocation,
        actor=actor,
        returned_at=now,
        due_at=allocation.due_at,
        inspect_by=opening_days.instant(inspect_day, opening_days.closes),
    )
    allocation.active = False
    allocation.save(update_fields=["active"])
    demand = allocation.demand
    if demand.quantity == 1:
        demand.active = False
        demand.save(update_fields=["active"])
    else:
        demand.quantity -= 1
        demand.save(update_fields=["quantity"])
    if unit.physical_state == Unit.State.READY:
        unit.physical_state = Unit.State.INSPECTION
    unit.available_after = available_after
    unit.condition_version = uuid4()
    unit.save(update_fields=["physical_state", "available_after", "condition_version"])
    OperationalIssue.objects.filter(
        allocation=allocation, kind=OperationalIssue.Kind.LATE, closed_at__isnull=True
    ).update(closed_at=now)
    booking.state = (
        Booking.State.PARTIAL_RETURN
        if active_allocations(booking).exists()
        else Booking.State.INSPECTION
    )
    booking.save(update_fields=["state"])
    record_result(
        "booking.unit_returned", booking.pk, booking.customer_id, occurrence_ref=returned.pk
    )
    return returned, True


def check_correction(allocation, previous, values):
    """A correction names the inspection it replaces, before the unit goes out again."""
    if values.get("supersedes") != (previous.pk if previous else None):
        raise BookingConflict("inspection_changed", "Review the current inspection.")
    if bool(previous) != bool(values.get("correction_reason", "")):
        raise ValidationError(
            {"correction_reason": "Provide a reason when correcting an inspection."}
        )
    if (
        previous
        and Inspection.objects.filter(
            allocation__unit_id=allocation.unit_id,
            allocation__handed_over_at__gt=allocation.handed_over_at,
            kind=Inspection.Kind.HANDOVER,
        ).exists()
    ):
        raise BookingConflict(
            "unit_reassigned", "Record a new operational issue for the current unit."
        )


def check_accessories(allocation, values):
    if values["result"] not in Inspection.Result.values:
        raise ValidationError({"result": "Choose a valid inspection result."})
    handover = latest_inspections([allocation.pk], Inspection.Kind.HANDOVER)[allocation.pk]
    missing = Counter(handover.accessories) - Counter(values["accessories"])
    if values["result"] == Inspection.Result.CLEAR and missing:
        raise ValidationError({"accessories": "Account for the accessories recorded at handover."})


def open_issue(booking, allocation, kind, now):
    OperationalIssue.objects.get_or_create(
        allocation=allocation,
        kind=kind,
        closed_at=None,
        defaults={"booking": booking, "opened_at": now},
    )


def update_issues(booking, allocation, returned, previous, result, now):
    issues = OperationalIssue.objects.filter(allocation=allocation, closed_at__isnull=True)
    issues.filter(kind=OperationalIssue.Kind.INSPECTION_OVERDUE).update(closed_at=now)
    if previous and result != previous.result:
        issues.filter(kind=previous.result, kind__in=CLAIM_KINDS).update(closed_at=now)
    if elapsed_with_return_access(returned.due_at, returned.returned_at) > timedelta(hours=1):
        open_issue(booking, allocation, OperationalIssue.Kind.LATE_REVIEW, now)
    if result != Inspection.Result.CLEAR:
        open_issue(booking, allocation, result, now)


def unit_state_after(unit, allocation, previous, result):
    # Once this damage was repaired, correcting its record no longer describes the unit.
    repairs = unit.repairs.filter(inspection__allocation=allocation)
    if repairs.exclude(inspection__result=Inspection.Result.CLEAR).exists():
        return unit.physical_state
    if result != Inspection.Result.CLEAR:
        retired = unit.physical_state == Unit.State.RETIRED
        return unit.physical_state if retired else Unit.State.MAINTENANCE
    repaired = (
        previous
        and previous.result != Inspection.Result.CLEAR
        and unit.physical_state == Unit.State.MAINTENANCE
    )
    if unit.physical_state == Unit.State.INSPECTION or repaired:
        return Unit.State.READY
    return unit.physical_state


def release_clear_deposit(actor, booking, allocation, inspected):
    if (
        OperationalIssue.objects.filter(
            allocation=allocation, kind__in=CLAIM_KINDS, closed_at__isnull=True
        ).exists()
        or SettlementCase.objects.filter(allocation=allocation).exists()
    ):
        return
    wallet = lock_booking_wallet(booking.customer)
    if wallet is None and allocation.slot.deposit_minor:
        raise LedgerBalanceError("The deposit wallet is missing.")
    release_inspected_deposit(wallet, actor, booking.pk, allocation.slot_id, inspected.pk)


def close_inspected_booking(booking, now):
    if booking.state != Booking.State.INSPECTION:
        return
    returned = ReturnRecord.objects.filter(allocation__demand__booking=booking)
    if returned.exclude(allocation__inspections__kind=Inspection.Kind.RETURN).exists():
        return
    booking.state = Booking.State.CLOSED
    booking.closed_at = now
    booking.save(update_fields=["state", "closed_at"])


@transaction.atomic
def inspect_return(actor, booking_id, allocation_id, values):
    booking = lock_operation_booking(actor, booking_id, check_closure=True)
    allocation = _returned_allocation(booking, allocation_id)
    returned = get_object_or_404(ReturnRecord, allocation=allocation)
    unit = _lock_return_unit(allocation)
    now = timezone.now()
    previous = latest_inspections([allocation.pk], Inspection.Kind.RETURN).get(allocation.pk)
    check_correction(allocation, previous, values)
    check_accessories(allocation, values)
    result = values["result"]
    inspected = Inspection.objects.create(
        allocation=allocation,
        actor=actor,
        kind=Inspection.Kind.RETURN,
        recorded_at=now,
        result=result,
        accessories=values["accessories"],
        condition=values["condition"],
        customer_note=values.get("customer_note", ""),
        team_note=values.get("team_note", ""),
        supersedes=previous,
        correction_reason=values.get("correction_reason", ""),
    )
    link_inspection_photos(actor, booking, inspected, values.get("photos", []))
    update_issues(booking, allocation, returned, previous, result, now)
    if result == Inspection.Result.CLEAR:
        release_clear_deposit(actor, booking, allocation, inspected)
    unit.physical_state = unit_state_after(unit, allocation, previous, result)
    unit.latest_return_inspection = inspected
    unit.condition_version = uuid4()
    unit.save(update_fields=["physical_state", "latest_return_inspection", "condition_version"])
    close_inspected_booking(booking, now)
    record_result(
        "booking.unit_inspected", booking.pk, booking.customer_id, occurrence_ref=inspected.pk
    )
    return inspected


@transaction.atomic
def update_unit_issue(allocation_id, kind):
    allocation = Allocation.objects.get(pk=allocation_id)
    booking = Booking.objects.select_for_update().get(pk=allocation.demand.booking_id)
    allocation.refresh_from_db()
    now = timezone.now()
    if kind == OperationalIssue.Kind.LATE:
        if not allocation.active or not allocation.due_at or allocation.due_at >= now:
            return
    elif kind == OperationalIssue.Kind.INSPECTION_OVERDUE:
        returned = ReturnRecord.objects.filter(allocation=allocation, inspect_by__lt=now).exists()
        if not returned or allocation.inspections.filter(kind=Inspection.Kind.RETURN).exists():
            return
    else:
        return
    issue, created = OperationalIssue.objects.get_or_create(
        allocation=allocation,
        kind=kind,
        closed_at=None,
        defaults={"booking": booking, "opened_at": now},
    )
    from apps.notifications.facts import late_facts
    from apps.notifications.staff import notify_inspection_overdue, notify_late

    if created and kind == OperationalIssue.Kind.LATE:
        from uuid import NAMESPACE_URL, uuid5

        record_result(
            "booking.late", booking.pk, booking.customer_id,
            occurrence_ref=uuid5(NAMESPACE_URL, f"rentiva:operational-issue:{issue.pk}"),
            facts=late_facts(allocation),
        )
        notify_late(allocation)
    elif created:
        notify_inspection_overdue(allocation, allocation.return_record.inspect_by)
