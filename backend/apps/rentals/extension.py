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
    DAY,
    ChangePlan,
    LinePlan,
    SlotPlan,
    Span,
    _dates,
    _item_snapshot,
    booking_lines,
)
from .models import Allocation, PriceSegment


def build_extension(booking, requested, active, now):
    if not rentals_open(active):
        raise CommercialOperationsDisabled()
    revision = booking.current_revision
    start, end, old_end, _, version, calendar = _dates(revision, requested, active, now)
    if end <= old_end:
        raise ValidationError({"end_date": "Choose a date after the saved return date."})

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
    current_prices = {
        model.pk: model
        for model in model_details().filter(
            pk__in={row.unit.model_id for row in outstanding.values()}, price_version__isnull=False
        )
    }
    prior = defaultdict(dict)
    for segment in (
        PriceSegment.objects.filter(line__revision=revision)
        .select_related("slot", "original")
        .order_by("slot__ordinal", "start_date", "pk")
    ):
        prior[segment.line_id].setdefault(segment.slot_id, []).append(segment)

    new_rent = 0
    periods, pinned = defaultdict(list), defaultdict(list)
    lines, changed = [], {}
    for line, saved in booking_lines(revision):
        upper = datetime.fromisoformat(saved["occupancy_ends_at"])
        planned = LinePlan(
            line.line_key, line.model_id, saved, DateTimeTZRange(revision.pickup_at, upper)
        )
        for slot_id, segments in prior[line.pk].items():
            spans = [
                Span(
                    segment.start_date,
                    segment.end_date,
                    segment.daily_minor,
                    segment.price_version,
                    segment.original or segment,
                )
                for segment in segments
            ]
            slot = segments[0].slot
            allocation = outstanding.get(slot_id)
            if allocation is not None:
                model = current_prices.get(line.model_id)
                if model is None:
                    raise BookingConflict("capacity_unavailable", "The model cannot be extended.")
                occupancy = calendar.occupancy_end(end, model.handling_minutes)
                if occupancy is None:
                    raise BookingConflict(
                        "verification_unavailable", "Occupancy could not be verified."
                    )
                period = DateTimeTZRange(
                    allocation.period.lower, max(occupancy, allocation.period.upper)
                )
                changed[allocation.pk] = period
                planned.period = period
                periods[line.model_id].append((period, 1))
                pinned[line.model_id].append(allocation.unit_id)
                span = Span(old_end + DAY, end, model.daily_minor, model.price_version)
                spans.append(span)
                new_rent += span.rent
            planned.slots.append(SlotPlan(slot, slot.deposit_minor, spans))
        lines.append(planned)

    schedule = version.configuration["calendar"]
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
    if revision.rent_minor + revision.deposit_minor + new_rent > MAX_MINOR:
        raise ValidationError({"end_date": "The rental total is too large."})

    agreement = dict(
        revision.agreement,
        end_date=end.isoformat(),
        return_due_at=calendar.instant(end, calendar.return_due).isoformat(),
        days=(end - start).days + 1,
        rent_minor=str(revision.rent_minor + new_rent),
        items=[_item_snapshot(line) for line in lines],
        commercial_enabled=True,
    )
    return ChangePlan(agreement, lines, version, [], [], [], new_rent, 0, extensions=changed)
