"""Which bookings may really not get their equipment.

The operations calendar marks every booking of a model that lost a unit. That is
right for a list, and too wide for an alert: here a booking counts only when its
own prepared unit is unfit, or when the units left cannot serve its dates.
"""

from collections import defaultdict
from time import monotonic

from django.db import OperationalError, connection, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange

from .availability import (
    SearchBudget,
    SearchExhausted,
    assignments_fit,
    load_inventory,
    overlaps,
)
from .models import Allocation, CapacityDemand
from .operation_views import closed_at_pickup, threatened_pickups


def threatened_now(now):
    rows = threatened_pickups(now).annotate(closed=closed_at_pickup())
    return [
        booking
        for booking in rows.select_related("current_revision__operating_version")
        if booking.closed or lacks_equipment(booking)
    ]


def lacks_equipment(booking):
    schedule = booking.current_revision.operating_version.configuration["calendar"]
    budget = SearchBudget(
        schedule["allocation_attempts"], monotonic() + schedule["allocation_ms"] / 1000
    )
    demands = list(CapacityDemand.objects.filter(booking=booking, active=True).order_by("pk"))
    prepared = defaultdict(list)
    for demand, unit, period in Allocation.objects.filter(
        demand__in=demands, active=True
    ).values_list("demand_id", "unit_id", "period"):
        prepared[demand].append((unit, period))
    try:
        inventory = read_inventory(booking, demands, budget)
        return any(
            lacks_units(demand, prepared[demand.pk], inventory, budget) for demand in demands
        )
    except SearchExhausted:
        # Capacity was lost and the rest could not be proved, so a person should look.
        return True


def read_inventory(booking, demands, budget):
    requested = defaultdict(list)
    for demand in demands:
        requested[demand.model_id].append((demand.period, demand.quantity))
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            timeout = cursor.fetchone()[0]
            inventory = load_inventory(requested, budget, cursor, booking.pk)
            cursor.execute("SELECT set_config('statement_timeout', %s, true)", [timeout])
    except OperationalError as error:
        if getattr(error.__cause__, "sqlstate", None) != "57014":
            raise
        raise SearchExhausted from None
    return inventory


def lacks_units(demand, prepared, inventory, budget):
    rivals, units, blocked, allocations = inventory
    fit = units[demand.model_id]

    def usable(unit, period):
        return unit in fit and not any(overlaps(period, block) for block in blocked[unit])

    if any(not usable(unit, period) for unit, period in prepared):
        return True
    needed = demand.quantity - len(prepared)
    if needed <= 0:
        return False
    occupied = defaultdict(list, {unit: list(periods) for unit, periods in blocked.items()})
    for unit, period in prepared:
        occupied[unit].append(period)
    waiting = {key: quantity for key, (_, _, quantity) in rivals.items()}
    for rented, _, rival, unit, period in allocations:
        # A rival whose prepared unit broke needs another one, like an unprepared rival.
        if rented or usable(unit, period):
            occupied[unit].append(period)
            if rival in waiting:
                waiting[rival] -= 1
    periods = [(demand.period, needed)]
    for key, (model, period, _) in rivals.items():
        if model == demand.model_id and waiting[key] > 0 and overlaps(period, demand.period):
            periods.append((within(period, demand.period), waiting[key]))
    return not assignments_fit(periods, occupied, fit, budget)


def within(period, window):
    """Only the days shared with this booking matter to it."""
    return DateTimeTZRange(
        max(period.lower, window.lower), min(period.upper, window.upper), "[)"
    )
