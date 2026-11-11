from datetime import datetime, timedelta

from django.contrib.postgres.fields import DateTimeRangeField
from django.db import models, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import OperatingState

from .models import EmergencyClosure


@transaction.atomic
def record_emergency_closure(actor, starts_at, ends_at, reason):
    lock_access(actor, "operations.emergency_close")
    # Confirms, handovers and no-show take a shared lock on this reference
    # before rechecking the closure, so the earlier decision wins.
    OperatingState.objects.select_for_update().get_or_create(pk=1)
    if starts_at >= ends_at or not reason.strip():
        raise ValidationError({"ends_at": "Provide a valid interval and reason."})
    closure, _ = EmergencyClosure.objects.get_or_create(
        period=DateTimeTZRange(starts_at, ends_at, "[)"),
        reason=reason,
        actor=actor,
    )
    return closure


def validate_open_windows(calendar, start, end):
    if (
        start is not None
        and EmergencyClosure.objects.filter(
            period__overlap=DateTimeTZRange(
                calendar.instant(start, calendar.pickup_start),
                calendar.instant(start, calendar.pickup_end),
                "[)",
            )
        ).exists()
    ):
        raise ValidationError(
            {"start_date": "The pickup window is affected by an emergency closure."}
        )
    if EmergencyClosure.objects.filter(
        period__contains=calendar.instant(end, calendar.return_due)
    ).exists():
        raise ValidationError({"end_date": "The return time is affected by an emergency closure."})


def pickup_closures(revision):
    pickup_ends_at = datetime.fromisoformat(revision.agreement["pickup_ends_at"])
    return EmergencyClosure.objects.filter(
        period__overlap=DateTimeTZRange(revision.pickup_at, pickup_ends_at, "[)")
    )


def saved_pickup_window():
    return models.Func(
        models.F("current_revision__pickup_at"),
        Cast(
            KeyTextTransform("pickup_ends_at", "current_revision__agreement"),
            models.DateTimeField(),
        ),
        function="tstzrange",
        output_field=DateTimeRangeField(),
    )


def overlaps_saved_pickup():
    return models.Exists(
        EmergencyClosure.objects.filter(period__overlap=models.OuterRef("saved_pickup_window"))
    )


def overlaps_saved_return():
    return models.Exists(
        EmergencyClosure.objects.filter(
            period__contains=models.OuterRef("current_revision__due_at")
        )
    )


def elapsed_with_return_access(due_at, returned_at):
    if returned_at <= due_at:
        return timedelta()
    closed = (
        EmergencyClosure.objects.filter(
            period__overlap=DateTimeTZRange(due_at, returned_at, "[)"),
        )
        .order_by("period")
        .values_list("period", flat=True)
    )
    elapsed = returned_at - due_at
    counted_until = due_at
    for interval in closed:
        start = max(interval.lower, counted_until)
        end = min(interval.upper, returned_at)
        if end > start:
            elapsed -= end - start
            counted_until = end
    return elapsed
