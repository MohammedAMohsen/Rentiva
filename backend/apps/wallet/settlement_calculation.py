from datetime import time, timedelta

from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from rest_framework.exceptions import ValidationError

from apps.rentals.calendar import RentalCalendar
from apps.rentals.closures import closed_periods
from apps.rentals.models import PriceSegment


def dispute_deadline(version, published_at):
    calendar = RentalCalendar.from_configuration(version.configuration)
    day = published_at.astimezone(calendar.zone).date()
    for _ in range(3):
        day = calendar.next_workday(day)
        if day is None:
            raise ValidationError({"calendar": "No dispute deadline can be calculated."})
    return day, calendar.instant(day + timedelta(days=1), time()), str(calendar.zone)


def late_assessment(allocation, returned):
    due, end = returned.due_at, returned.returned_at
    intervals = (
        list(
            closed_periods().filter(
                period__overlap=DateTimeTZRange(due, max(due, end), "[)")
            )
            .order_by("period")
            .values_list("period", flat=True)
        )
        if end > due
        else []
    )
    elapsed = max(timedelta(), end - due)
    counted_until = due
    for interval in intervals:
        start, stop = max(interval.lower, counted_until), min(interval.upper, end)
        if stop > start:
            elapsed -= stop - start
            counted_until = stop
    charged = max(timedelta(), elapsed - timedelta(hours=1))
    days = (charged + timedelta(days=1) - timedelta(microseconds=1)) // timedelta(days=1)
    segment = (
        PriceSegment.objects.filter(
            slot_id=allocation.slot_id,
            line__revision=allocation.demand.booking.current_revision,
        )
        .order_by("-end_date", "-pk")
        .first()
    )
    if segment is None:
        raise ValidationError({"allocation_id": "The saved price is unavailable."})
    return days * segment.daily_minor, {
        "returned_at": end.isoformat(),
        "due_at": due.isoformat(),
        "effective_microseconds": elapsed // timedelta(microseconds=1),
        "days": days,
        "daily_minor": str(segment.daily_minor),
        "price_segment": segment.pk,
        "closures": [[row.lower.isoformat(), row.upper.isoformat()] for row in intervals],
    }
