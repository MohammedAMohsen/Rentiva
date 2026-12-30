from collections import Counter, defaultdict
from dataclasses import dataclass
from time import monotonic

from django.db import OperationalError, connection, transaction

from .models import Unit


@dataclass(frozen=True)
class Availability:
    status: str
    verified_quantity: int | None = None
    assignment: tuple[int, ...] = ()


class SearchExhausted(Exception):
    pass


@dataclass
class SearchBudget:
    attempts: int
    deadline: float

    def remaining_ms(self):
        milliseconds = int((self.deadline - monotonic()) * 1000)
        if milliseconds < 1:
            raise SearchExhausted
        return milliseconds

    def try_assignment(self):
        self.remaining_ms()
        if self.attempts == 0:
            raise SearchExhausted
        self.attempts -= 1


def overlaps(first, second):
    return first.lower < second.upper and second.lower < first.upper


def peak_fits(periods, occupied, units, budget):
    events = Counter()
    for period, quantity in periods:
        budget.remaining_ms()
        events[period.lower] += quantity
        events[period.upper] -= quantity

    for unit in units:
        end = None
        for period in sorted(occupied[unit], key=lambda item: item.lower):
            budget.remaining_ms()
            if end is None or period.lower > end:
                events[period.lower] += 1
            else:
                events[end] += 1
            end = max(end, period.upper) if end else period.upper
            events[end] -= 1

    count = 0
    for instant in sorted(events):
        budget.remaining_ms()
        count += events[instant]
        if count > len(units):
            return False
    return True


def assignments_fit(periods, occupied, units, budget, *, pinned=(), selection=None):
    if not peak_fits(periods, occupied, units, budget):
        return False
    choices = []
    for period, quantity in periods:
        candidates = []
        for unit in units:
            budget.remaining_ms()
            if not any(overlaps(period, block) for block in occupied[unit]):
                candidates.append(unit)
        if len(candidates) < quantity:
            return False
        if len(choices) + quantity > budget.attempts:
            raise SearchExhausted
        for _ in range(quantity):
            position = len(choices)
            allowed = candidates
            if position < len(pinned):
                if pinned[position] not in candidates:
                    return False
                allowed = [pinned[position]]
            choices.append((position, period, allowed))

    # Forced choices first, then by start: any other order can exhaust the budget on a
    # crowded schedule that does fit.
    choices.sort(key=lambda item: (len(item[2]) > 1, item[1].lower))
    assigned = defaultdict(list)
    # Explicit stack keeps long chains within the same work budget.
    positions = [0] * len(choices)
    placed = []
    while len(placed) < len(choices):
        position = len(placed)
        _, period, candidates = choices[position]
        index = positions[position]
        if index == len(candidates):
            if not placed:
                return False
            positions[position] = 0
            assigned[placed.pop()].pop()
            continue
        positions[position] += 1
        budget.try_assignment()
        unit = candidates[index]
        if not any(overlaps(period, other) for other in assigned[unit]):
            assigned[unit].append(period)
            placed.append(unit)
    if selection is not None:
        ordered = sorted(zip(choices, placed, strict=True), key=lambda pair: pair[0][0])
        selection.extend(unit for _, unit in ordered)
    return True


def inventory_rows(requested, budget, cursor, exclude_booking):
    roots = [(model, period) for model, periods in requested.items() for period, _ in periods]
    cursor.execute("SELECT set_config('statement_timeout', %s, true)", [str(budget.remaining_ms())])
    # A single statement sees the demands, fixed assignments and blocks at
    # the same PostgreSQL snapshot. UNION visits each connected demand once.
    cursor.execute(
        """
        WITH RECURSIVE connected(id, model_id, period, quantity) AS (
            SELECT 0::bigint, model_id, period, 0
            FROM unnest(%s::bigint[], %s::tstzrange[]) AS root(model_id, period)
            UNION
            SELECT demand.id, demand.model_id, demand.period, demand.quantity
            FROM rentals_capacitydemand demand
            JOIN connected ON demand.model_id = connected.model_id
                           AND demand.period && connected.period
            WHERE demand.active AND demand.booking_id IS DISTINCT FROM %s
        ), bounded AS (
            SELECT * FROM connected LIMIT %s
        ), envelope AS (
            SELECT model_id, tstzrange(min(lower(period)), max(upper(period)), '[)') AS period
            FROM bounded GROUP BY model_id
        ), candidates AS (
            SELECT unit.id, unit.model_id, envelope.period, unit.available_after
            FROM rentals_unit unit JOIN envelope ON envelope.model_id = unit.model_id
            WHERE (unit.physical_state = %s OR
                   (unit.physical_state = %s AND unit.available_after > statement_timestamp()))
              AND NOT EXISTS (
                  SELECT 1 FROM rentals_allocation rental
                  JOIN rentals_capacitydemand demand ON demand.id = rental.demand_id
                  WHERE rental.unit_id = unit.id AND rental.active
                    AND rental.handed_over_at IS NOT NULL AND rental.due_at <= statement_timestamp()
                    AND demand.booking_id IS DISTINCT FROM %s
              )
        )
        SELECT 'demand', model_id, id, NULL::bigint, period, quantity
        FROM bounded WHERE id <> 0
        UNION ALL
        SELECT 'unit', model_id, NULL, id, NULL, 0
        FROM candidates
        UNION ALL
        SELECT 'block', unit.model_id, NULL, unit.id, block.period, 0
        FROM candidates unit
        JOIN rentals_unitblock block ON block.unit_id = unit.id AND block.period && unit.period
        WHERE block.cancelled_at IS NULL
        UNION ALL
        SELECT 'block', model_id, NULL, id,
               tstzrange(lower(period), least(available_after, upper(period)), '[)'), 0
        FROM candidates WHERE available_after > lower(period)
        UNION ALL
        SELECT CASE WHEN allocation.handed_over_at IS NULL THEN 'allocation' ELSE 'rented' END,
               unit.model_id, allocation.demand_id, unit.id, allocation.period, 0
        FROM envelope JOIN rentals_unit unit ON unit.model_id = envelope.model_id
        JOIN rentals_allocation allocation ON allocation.unit_id = unit.id
                                            AND allocation.period && envelope.period
        JOIN rentals_capacitydemand demand ON demand.id = allocation.demand_id
        WHERE allocation.active
          AND demand.booking_id IS DISTINCT FROM %s
        """,
        [
            [model for model, _ in roots],
            [period for _, period in roots],
            exclude_booking,
            budget.attempts + len(roots) + 1,
            Unit.State.READY,
            Unit.State.INSPECTION,
            exclude_booking,
            exclude_booking,
        ],
    )
    return cursor.fetchall()


def check_availability(requested, *, attempts, milliseconds, exclude_booking=None):
    """Return status by model ID. Requested values contain a half-open period and quantity."""
    return check_availability_groups(
        {model: [proposal] for model, proposal in requested.items()},
        attempts=attempts,
        milliseconds=milliseconds,
        exclude_booking=exclude_booking,
    )


def check_availability_groups(
    requested, *, attempts, milliseconds, exclude_booking=None, pinned=None, suggest=False
):
    """Test all proposed periods for each model, alongside its existing commitments."""
    if not requested:
        return {}
    budget = SearchBudget(attempts, monotonic() + milliseconds / 1000)
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            original_timeout = cursor.fetchone()[0]
            results = load_and_check(
                requested, budget, cursor, exclude_booking, pinned or {}, suggest
            )
            cursor.execute("SELECT set_config('statement_timeout', %s, true)", [original_timeout])
    except SearchExhausted:
        return dict.fromkeys(requested, Availability("verification_unavailable"))
    except OperationalError as error:
        if getattr(error.__cause__, "sqlstate", None) != "57014":
            raise
        return dict.fromkeys(requested, Availability("verification_unavailable"))
    return results


def load_inventory(requested, budget, cursor, exclude_booking):
    demands = {}
    units = defaultdict(list)
    occupied = defaultdict(list)
    allocations = []
    for kind, model, demand, unit, period, quantity in inventory_rows(
        requested, budget, cursor, exclude_booking
    ):
        budget.remaining_ms()
        if kind == "demand":
            demands[demand] = (model, period, quantity)
        elif kind == "unit":
            units[model].append(unit)
        elif kind == "block":
            occupied[unit].append(period)
        else:
            allocations.append((kind == "rented", model, demand, unit, period))
    if len(demands) > budget.attempts:
        raise SearchExhausted
    for model_units in units.values():
        model_units.sort()
    return demands, units, occupied, allocations


def apply_allocations(demands, units, occupied, allocations, budget):
    """Occupy assigned units. Return how many each demand has, and models needing a new unit."""
    ready = {unit for model_units in units.values() for unit in model_units}
    fixed = Counter()
    at_risk = set()
    for rented, model, demand, unit, period in allocations:
        budget.remaining_ms()
        if demand in demands:
            demand_model, required, _ = demands[demand]
            # A rented unit is already with its customer. Being late takes that unit out of
            # stock, but the rental needs no replacement and leaves the other units usable.
            if not rented and (
                demand_model != model
                or unit not in ready
                or period.lower > required.lower
                or period.upper < required.upper
                or any(overlaps(period, block) for block in occupied[unit])
            ):
                at_risk.add(demand_model)
            fixed[demand] += 1
        occupied[unit].append(period)
    return fixed, at_risk


def load_and_check(requested, budget, cursor, exclude_booking, pinned, suggest):
    demands, units, occupied, allocations = load_inventory(
        requested, budget, cursor, exclude_booking
    )
    fixed, at_risk = apply_allocations(demands, units, occupied, allocations, budget)
    periods = {model: list(proposed) for model, proposed in requested.items()}
    for demand, (model, period, quantity) in sorted(demands.items()):
        budget.remaining_ms()
        if quantity > fixed[demand]:
            periods[model].append((period, quantity - fixed[demand]))

    results = {}
    for model, proposed in requested.items():
        quantity = sum(count for _, count in proposed)
        if model in at_risk:
            results[model] = Availability("unavailable", 0)
            continue
        try:
            fits = assignments_fit(
                periods[model], occupied, units[model], budget, pinned=pinned.get(model, ())
            )
            budget.remaining_ms()
            if fits:
                results[model] = Availability("available", quantity)
            elif model in pinned:
                alternative = []
                if suggest:
                    assignments_fit(
                        periods[model], occupied, units[model], budget, selection=alternative
                    )
                results[model] = Availability(
                    "unavailable", assignment=tuple(alternative[:quantity]),
                )
            elif len(proposed) == 1:
                results[model] = Availability(
                    "unavailable",
                    verify_smaller_quantity(
                        proposed[0][0], quantity, periods[model][1:], occupied, units[model], budget
                    ),
                )
            else:
                results[model] = Availability("unavailable")
        except SearchExhausted:
            results[model] = Availability("verification_unavailable")
    return results


def verify_smaller_quantity(period, quantity, confirmed, occupied, units, budget):
    low, high = 0, min(quantity - 1, len(units))
    try:
        while low < high:
            middle = (low + high + 1) // 2
            fits = assignments_fit([(period, middle), *confirmed], occupied, units, budget)
            budget.remaining_ms()
            if fits:
                low = middle
            else:
                high = middle - 1
    except SearchExhausted:
        # Keep only the quantity we could prove before the shared deadline.
        return low or None
    return low
