"""Which bookings may really not get their equipment.

The operations calendar marks every booking of a model that lost a unit. That is
right for a list, and too wide for an alert: here a booking counts only when its
own prepared unit is unfit, or when the units left cannot serve its dates.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from time import monotonic

from django.db import OperationalError, connection, transaction

from .availability import (
    SearchBudget,
    SearchExhausted,
    assignments_fit,
    load_inventory,
    overlaps,
)
from .models import Allocation, CapacityDemand
from .operation_views import closed_at_pickup, threatened_pickups


@dataclass
class Shortage:
    """What the check of one booking found."""

    lacks: bool = False
    # The search ran out of time, so nothing is proved either way.
    unproved: bool = False
    # Demands that compete for the same units, when they cannot all be served.
    crowd: set = field(default_factory=set)


def threatened_now(now):
    """Threatened bookings. `unproved` marks one whose search ran out of time."""
    rows = threatened_pickups(now).annotate(closed=closed_at_pickup())
    found = [
        (booking, Shortage(lacks=True) if booking.closed else find_shortage(booking))
        for booking in rows.select_related("current_revision__operating_version")
    ]
    named = set(
        CapacityDemand.objects.filter(
            booking__in=[booking.pk for booking, shortage in found if shortage.lacks], active=True
        ).values_list("pk", flat=True)
    )
    threatened = []
    for booking, shortage in found:
        # A long chain can be impossible while each pair in it fits. Then all of it is named.
        chained = bool(shortage.crowd) and not shortage.crowd & named
        booking.unproved = shortage.unproved
        if shortage.lacks or shortage.unproved or chained:
            threatened.append(booking)
    return threatened


def find_shortage(booking):
    schedule = booking.current_revision.operating_version.configuration["calendar"]
    budget = SearchBudget(
        schedule["allocation_attempts"], monotonic() + schedule["allocation_ms"] / 1000
    )
    models = defaultdict(list)
    for demand in CapacityDemand.objects.filter(booking=booking, active=True).order_by("pk"):
        models[demand.model_id].append(demand)
    prepared = defaultdict(list)
    for demand, unit, period in Allocation.objects.filter(
        demand__booking=booking, demand__active=True, active=True
    ).values_list("demand_id", "unit_id", "period"):
        prepared[demand].append((unit, period))
    result = Shortage()
    try:
        inventory = read_inventory(booking, models, budget)
        for model_id, demands in models.items():
            shortage = model_shortage(model_id, demands, prepared, inventory, budget)
            result.lacks |= shortage.lacks
            result.crowd |= shortage.crowd
    except SearchExhausted:
        result.unproved = not result.lacks
    return result


def read_inventory(booking, models, budget):
    requested = {
        model_id: [(demand.period, demand.quantity) for demand in demands]
        for model_id, demands in models.items()
    }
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


def model_shortage(model_id, demands, prepared, inventory, budget):
    """Judge every line of the booking for this model together: they share its units."""
    rivals, units, blocked, allocations = inventory
    fit = units[model_id]

    def usable(unit, period):
        return unit in fit and not any(overlaps(period, block) for block in blocked[unit])

    occupied = defaultdict(list, {unit: list(periods) for unit, periods in blocked.items()})
    own = []
    for demand in demands:
        for unit, period in prepared[demand.pk]:
            if not usable(unit, period):
                return Shortage(lacks=True)
            occupied[unit].append(period)
        missing = demand.quantity - len(prepared[demand.pk])
        if missing > 0:
            own.append((demand.period, missing))
    if not own:
        return Shortage()
    waiting = {key: quantity for key, (_, _, quantity) in rivals.items()}
    for rented, _, rival, unit, period in allocations:
        # A rival whose prepared unit broke needs another one, like an unprepared rival.
        if rented or usable(unit, period):
            occupied[unit].append(period)
            if rival in waiting:
                waiting[rival] -= 1
    crowd = {
        key: (period, waiting[key])
        for key, (model, period, _) in rivals.items()
        if model == model_id and waiting[key] > 0
    }
    # A rival needs one unit for all its days, so its period is never shortened.
    near = [
        row for row in crowd.values() if any(overlaps(row[0], period) for period, _ in own)
    ]
    if not assignments_fit([*own, *near], occupied, fit, budget):
        return Shortage(lacks=True)
    if not assignments_fit([*own, *crowd.values()], occupied, fit, budget):
        return Shortage(crowd=set(crowd))
    return Shortage()
