from collections import defaultdict
from datetime import datetime

from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from rest_framework.exceptions import ValidationError

from apps.accounts.operating import CommercialOperationsDisabled, rentals_open
from apps.catalog.queries import model_details
from apps.wallet.ledger import MAX_MINOR

from .availability import check_availability_groups
from .booking import BookingConflict
from .change_plan import (
    ChangePlan,
    LinePlan,
    SlotPlan,
    added_days,
    booking_lines,
    item_snapshot,
    kept_spans,
    requested_stay,
    slot_segments,
)
from .models import Allocation


def _outstanding_units(booking):
    outstanding = {
        row.slot_id: row
        for row in Allocation.objects.filter(
            demand__booking=booking, active=True, handed_over_at__isnull=False
        )
        .select_related("unit")
        .order_by("pk")
    }
    if not outstanding:
        raise BookingConflict("booking_state_conflict", "There are no units left to extend.")
    return outstanding


def _extended_period(allocation, model, stay):
    if model is None:
        raise BookingConflict("capacity_unavailable", "The model cannot be extended.")
    occupancy = stay.calendar.occupancy_end(stay.end, model.handling_minutes)
    if occupancy is None:
        raise BookingConflict("verification_unavailable", "Occupancy could not be verified.")
    return DateTimeTZRange(allocation.period.lower, max(occupancy, allocation.period.upper))


def _extended_line(line, saved, slots, outstanding, models, stay):
    """Add days to the units still out. Returned units keep their saved dates and price."""
    upper = datetime.fromisoformat(saved["occupancy_ends_at"])
    plan = LinePlan(line.line_key, line.model_id, saved, DateTimeTZRange(stay.pickup_at, upper))
    extensions = {}
    for segments in slots:
        slot = segments[0].slot
        spans = kept_spans(segments, stay.old_end)
        allocation = outstanding.get(slot.pk)
        if allocation is not None:
            model = models.get(line.model_id)
            plan.period = extensions[allocation] = _extended_period(allocation, model, stay)
            spans.append(added_days(model, stay))
        plan.slots.append(SlotPlan(slot, slot.deposit_minor, spans))
    return plan, extensions


def build_extension(booking, requested, active, now):
    if not rentals_open(active):
        raise CommercialOperationsDisabled()
    revision = booking.current_revision
    stay = requested_stay(revision, requested, active, now)
    if stay.end <= stay.old_end:
        raise ValidationError({"end_date": "Choose a date after the saved return date."})
    outstanding = _outstanding_units(booking)
    models = {
        model.pk: model
        for model in model_details().filter(
            pk__in={row.unit.model_id for row in outstanding.values()}, price_version__isnull=False
        )
    }
    slots = slot_segments(revision)
    lines, extensions = [], {}
    for line, saved in booking_lines(revision):
        plan, extended = _extended_line(line, saved, slots[line.pk], outstanding, models, stay)
        lines.append(plan)
        extensions.update(extended)
    _verify_units(booking, extensions, stay)

    plan = ChangePlan(
        {}, lines, stay.version, [], [], [],
        extensions={allocation.pk: period for allocation, period in extensions.items()},
    )
    if revision.rent_minor + revision.deposit_minor + plan.new_rent > MAX_MINOR:
        raise ValidationError({"end_date": "The rental total is too large."})
    plan.agreement = dict(
        revision.agreement,
        end_date=stay.end.isoformat(),
        return_due_at=stay.calendar.instant(stay.end, stay.calendar.return_due).isoformat(),
        days=(stay.end - stay.start).days + 1,
        rent_minor=str(revision.rent_minor + plan.new_rent),
        items=[item_snapshot(line) for line in lines],
        commercial_enabled=True,
    )
    return plan


def _verify_units(booking, extensions, stay):
    periods, pinned = defaultdict(list), defaultdict(list)
    for allocation, period in extensions.items():
        periods[allocation.unit.model_id].append((period, 1))
        pinned[allocation.unit.model_id].append(allocation.unit_id)
    schedule = stay.version.configuration["calendar"]
    statuses = check_availability_groups(
        periods,
        attempts=schedule["allocation_attempts"],
        milliseconds=schedule["allocation_ms"],
        exclude_booking=booking.pk,
        pinned=pinned,
    )
    for result in statuses.values():
        if result.status != "available":
            code = "capacity_unavailable" if result.status == "unavailable" else result.status
            raise BookingConflict(code, "The units cannot be extended through this date.")
