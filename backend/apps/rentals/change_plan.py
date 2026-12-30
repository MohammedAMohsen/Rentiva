from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import partial
from uuid import UUID, uuid5

from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.db.models import Q
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from apps.accounts.models import OperatingVersion
from apps.accounts.operating import CommercialOperationsDisabled, rentals_open
from apps.catalog.queries import model_details
from apps.wallet.ledger import MAX_MINOR

from .availability import check_availability_groups
from .booking import BookingConflict
from .calendar import RentalCalendar
from .cancellation import CancelledDays, cancellation_fee, grace_deadline
from .cart import MAX_CART_LINES
from .closures import validate_open_windows
from .models import BookingChange, CapacityDemand, PriceSegment, RentalSlot

DAY = timedelta(days=1)


@dataclass(frozen=True)
class Span:
    start: date
    end: date
    daily: int
    price_version: int | None
    original: PriceSegment | None = None

    @property
    def rent(self):
        return ((self.end - self.start).days + 1) * self.daily


@dataclass(frozen=True)
class Stay:
    """The requested dates, with the settings version and calendar that govern them."""

    start: date
    end: date
    old_end: date
    moved: bool
    version: OperatingVersion
    calendar: RentalCalendar
    pickup_at: datetime


@dataclass
class SlotPlan:
    slot: RentalSlot | None
    deposit: int
    spans: list[Span]


@dataclass
class LinePlan:
    key: UUID
    model_id: int
    item: dict
    period: DateTimeTZRange
    slots: list[SlotPlan] = field(default_factory=list)


@dataclass
class ChangePlan:
    agreement: dict
    lines: list[LinePlan]
    version: OperatingVersion
    cancelled: list[tuple[list[CancelledDays], int]]
    removed_slots: list[int]
    old_days: list[dict]
    extensions: dict[int, DateTimeTZRange] | None = None

    @property
    def fee(self):
        return sum(fee for _, fee in self.cancelled)

    @property
    def new_rent(self):
        return sum(
            span.rent
            for line in self.lines
            for slot in line.slots
            for span in slot.spans
            if span.original is None
        )

    @property
    def new_deposit(self):
        return sum(slot.deposit for line in self.lines for slot in line.slots if slot.slot is None)


def booking_lines(revision):
    lines = revision.lines.select_related("model").order_by("pk")
    return list(zip(lines, revision.agreement["items"], strict=True))


def requires_new_commitment(revision, requested, rows):
    old = revision.agreement
    return bool(
        requested.get("additions")
        or ("start_date" in requested and requested["start_date"] != old["start_date"])
        or ("end_date" in requested and requested["end_date"] > old["end_date"])
        or any(
            requested.get("quantities", {}).get(str(line.line_key), 0) > line.quantity
            for line, _ in rows
        )
    )


def requested_stay(revision, requested, active, now):
    old = revision.agreement
    old_start, old_end = (date.fromisoformat(old[key]) for key in ("start_date", "end_date"))
    start = date.fromisoformat(requested.get("start_date", old["start_date"]))
    end = date.fromisoformat(requested.get("end_date", old["end_date"]))
    moved = old_start != start
    version = active if moved else revision.operating_version
    calendar = RentalCalendar.from_configuration(version.configuration)
    if moved:
        calendar.validate_dates(start, end, now)
        validate_open_windows(calendar, start, end)
    elif old_end != end:
        _validate_new_end(calendar, RentalCalendar.current(active, version), start, end, now)
    pickup_at = calendar.instant(start, calendar.pickup_start) if moved else revision.pickup_at
    return Stay(start, end, old_end, moved, version, calendar, pickup_at)


def _validate_new_end(calendar, opening_days, start, end, now):
    if not (start <= end and calendar.is_open(end) and opening_days.is_open(end)):
        raise ValidationError({"end_date": "Choose an open return date on or after pickup."})
    days = (end - start).days + 1
    today = now.astimezone(calendar.zone).date()
    if not calendar.minimum_days <= days <= calendar.maximum_days:
        raise ValidationError({"end_date": "Choose a period within the rental duration limits."})
    if end > today + timedelta(days=calendar.horizon_days):
        raise ValidationError({"end_date": "Choose a date within the local booking horizon."})
    if calendar.instant(end, calendar.return_due) <= now:
        raise ValidationError({"end_date": "The requested return time has passed."})
    validate_open_windows(calendar, None, end)


def _model_terms(model):
    return {
        "model": model.slug,
        "model_id": model.pk,
        "sku": model.sku,
        "names": model.names,
        "specifications": model.public_specifications,
        "accessories": model.public_accessories,
        "model_policy_id": model.policy_id,
        "model_terms": model.policy.terms if model.policy else None,
    }


def _period(stay, model, *, saved=None, adds=True):
    """Occupancy of one line. `saved` is its current demand, if the booking has one."""
    if saved and not stay.moved and stay.end == stay.old_end and not adds:
        return saved.period
    occupancy = stay.calendar.occupancy_end(stay.end, model.handling_minutes)
    if occupancy is None:
        raise BookingConflict("verification_unavailable", "Occupancy could not be verified.")
    if saved and not stay.moved:
        if stay.end >= stay.old_end:
            occupancy = max(occupancy, saved.period.upper)
        elif not adds:
            occupancy = min(occupancy, saved.period.upper)
    return DateTimeTZRange(stay.pickup_at, occupancy, "[)")


def slot_segments(revision):
    """Group saved prices by line, then by slot in the order the slots were booked."""
    lines = defaultdict(lambda: defaultdict(list))
    for segment in (
        PriceSegment.objects.filter(line__revision=revision)
        .select_related("original", "slot")
        .order_by("slot__ordinal", "start_date", "pk")
    ):
        lines[segment.line_id][segment.slot_id].append(segment)
    return {line_id: list(slots.values()) for line_id, slots in lines.items()}


def kept_spans(segments, end):
    return [
        Span(
            segment.start_date,
            min(end, segment.end_date),
            segment.daily_minor,
            segment.price_version,
            segment.original or segment,
        )
        for segment in segments
        if segment.start_date <= end
    ]


def _cut_days(segments, end, remove):
    return [
        CancelledDays(
            segment,
            segment.start_date if remove else max(segment.start_date, end + DAY),
            segment.end_date,
        )
        for segment in segments
        if remove or segment.end_date > end
    ]


def item_snapshot(line):
    item = dict(line.item)
    counts = Counter(
        (span.start.isoformat(), span.end.isoformat(), span.daily, span.price_version or 0)
        for slot in line.slots
        for span in slot.spans
    )
    deposit_prices = {slot.deposit for slot in line.slots}
    item.update(
        line_key=str(line.key),
        quantity=len(line.slots),
        availability="available",
        rent_minor=str(sum(span.rent for slot in line.slots for span in slot.spans)),
        deposit_minor=str(sum(slot.deposit for slot in line.slots)),
        occupancy_ends_at=line.period.upper.isoformat(),
        segments=[
            {
                "start_date": start,
                "end_date": end,
                "daily_minor": str(price),
                "price_version": version or None,
                "quantity": quantity,
            }
            for (start, end, price, version), quantity in sorted(counts.items())
        ],
    )
    if len({span.daily for slot in line.slots for span in slot.spans}) == 1:
        item["daily_minor"] = str(line.slots[0].spans[0].daily)
    else:
        item.pop("daily_minor", None)
    versions = {span.price_version for slot in line.slots for span in slot.spans}
    if len(versions) == 1 and None not in versions:
        item["price_version"] = versions.pop()
    else:
        item.pop("price_version", None)
    if len(deposit_prices) == 1:
        item["unit_deposit_minor"] = str(deposit_prices.pop())
    else:
        item.pop("unit_deposit_minor", None)
    return item


def unavailable_models(quantities):
    return BookingConflict(
        "capacity_unavailable",
        "A requested model is unavailable.",
        availability_issues=[
            {"model": slug, "requested_quantity": count, "verified_quantity": None,
             "status": "unavailable"}
            for slug, count in quantities.items()
        ],
    )


def _wanted_quantities(rows, requested):
    quantities = requested.get("quantities", {})
    wanted = {
        line.line_key: quantities.get(str(line.line_key), line.quantity) for line, _ in rows
    }
    if quantities.keys() - {str(key) for key in wanted}:
        raise ValidationError({"quantities": "Select lines from the current revision."})
    return wanted


def _check_new_commitment(revision, rows, wanted, additions, stay, now):
    if not stay.moved and now >= datetime.fromisoformat(revision.agreement["pickup_ends_at"]):
        raise BookingConflict("pickup_window_ended", "The saved pickup window has ended.")
    kept_choices = {item["cart_line"] for line, item in rows if wanted[line.line_key] > 0}
    if len(kept_choices) + len(additions) > MAX_CART_LINES:
        raise ValidationError(
            {"additions": _("Keep at most {count} choices.").format(count=MAX_CART_LINES)}
        )
    slots = sum(wanted.values()) + sum(additions.values())
    if slots > stay.version.configuration["calendar"]["allocation_attempts"]:
        raise BookingConflict("verification_unavailable", "Quantity exceeds verification limits.")


def _company_quantities(rows, wanted, purpose_lost):
    """Reduce what the company cannot deliver, or everything once the purpose is lost."""
    if any(wanted[line.line_key] > line.quantity for line, _ in rows):
        raise ValidationError({"quantities": "Company inability can only reduce a booking."})
    reduced = [line for line, _ in rows if wanted[line.line_key] < line.quantity]
    if purpose_lost and not any(line.essential for line in reduced):
        raise ValidationError({"purpose_lost": "Select an affected essential component."})
    if not reduced:
        raise ValidationError({"quantities": "Select the affected quantity."})
    if purpose_lost or any(line.essential and wanted[line.line_key] == 0 for line in reduced):
        return dict.fromkeys(wanted, 0)
    return wanted


def _needs_stock(line, quantity, stay):
    return bool(quantity) and (
        stay.moved or stay.end > stay.old_end or quantity > line.quantity
    )


def _current_models(rows, wanted, additions, stay):
    """Current terms by model ID, for everything the change newly commits."""
    models = {
        model.pk: model
        for model in model_details().filter(
            Q(pk__in={line.model_id for line, _ in rows}) | Q(slug__in=additions),
            price_version__isnull=False,
        )
    }
    published = {model.slug for model in models.values()}
    missing = Counter({slug: count for slug, count in additions.items() if slug not in published})
    for line, saved in rows:
        quantity = wanted[line.line_key]
        if _needs_stock(line, quantity, stay) and line.model_id not in models:
            missing[saved["model"]] += quantity
    if missing:
        raise unavailable_models(missing)
    return models


def _cancellations(rows, wanted, slots, stay, fee_for):
    cancelled, removed_slots, old_days = [], [], []
    for line, _saved in rows:
        for index, segments in enumerate(slots.get(line.pk, ())):
            slot = segments[0].slot
            remove = stay.moved or index >= wanted[line.line_key]
            if remove:
                removed_slots.append(slot.pk)
            cut = _cut_days(segments, stay.end, remove)
            if not cut:
                continue
            cancelled.append((cut, fee_for(cut)))
            old_days.extend(
                {
                    "line_key": str(line.line_key),
                    "slot": slot.ordinal,
                    "start_date": part.start.isoformat(),
                    "end_date": part.end.isoformat(),
                    "daily_minor": str(part.segment.daily_minor),
                }
                for part in cut
            )
    return cancelled, removed_slots, old_days


def _new_slots(model, quantity, stay):
    span = Span(stay.start, stay.end, model.daily_minor, model.price_version)
    return [SlotPlan(None, model.deposit_minor, [span]) for _slot in range(quantity)]


def _changed_line(line, saved, quantity, demand, model, slots, stay):
    period = _period(
        stay, model or line.model, saved=demand, adds=_needs_stock(line, quantity, stay)
    )
    plan = LinePlan(line.line_key, line.model_id, dict(saved), period)
    if stay.moved:
        plan.item.update(_model_terms(model))
    kept = [] if stay.moved else slots[:quantity]
    for segments in kept:
        slot = segments[0].slot
        spans = kept_spans(segments, stay.end)
        if stay.end > stay.old_end:
            spans.append(added_days(model, stay))
        plan.slots.append(SlotPlan(slot, slot.deposit_minor, spans))
    if quantity > len(kept):
        plan.slots.extend(_new_slots(model, quantity - len(kept), stay))
    return plan


def added_days(model, stay):
    return Span(stay.old_end + DAY, stay.end, model.daily_minor, model.price_version)


def _added_line(model, quantity, namespace, stay):
    item = dict(
        _model_terms(model),
        cart_line=str(uuid5(namespace, "cart:" + model.slug)),
        package=None,
        package_version=None,
        essential=None,
    )
    return LinePlan(
        uuid5(namespace, model.slug), model.pk, item, _period(stay, model),
        _new_slots(model, quantity, stay),
    )


def _verify_capacity(lines, totals, stay, booking_id):
    proposed = defaultdict(list)
    for line in lines:
        proposed[line.model_id].append((line.period, len(line.slots)))
    schedule = stay.version.configuration["calendar"]
    statuses = check_availability_groups(
        proposed,
        attempts=schedule["allocation_attempts"],
        milliseconds=schedule["allocation_ms"],
        exclude_booking=booking_id,
    )
    slugs = {line.model_id: line.item["model"] for line in lines}
    issues = [
        {
            "model": slugs[model_id],
            "requested_quantity": totals[model_id],
            "verified_quantity": status.verified_quantity,
            "status": status.status,
        }
        for model_id, status in statuses.items()
        if status.status != "available"
    ]
    if issues:
        first = issues[0]["status"]
        raise BookingConflict(
            "capacity_unavailable" if first == "unavailable" else first,
            "The new period cannot fit.",
            availability_issues=issues,
        )


def _changed_agreement(revision, stay, lines, totals, active, deadline):
    items = [
        dict(
            item_snapshot(line),
            requested_model_quantity=totals[line.model_id],
            verified_model_quantity=totals[line.model_id],
        )
        for line in lines
    ]
    rules = revision.agreement["cancellation"]
    if deadline:
        # An amendment cannot restart the clock or move a promised cutoff later.
        rules = dict(rules, grace_ends_at=min(deadline, stay.pickup_at).isoformat())
    calendar, version = stay.calendar, stay.version
    return dict(
        revision.agreement,
        start_date=stay.start.isoformat(),
        end_date=stay.end.isoformat(),
        days=(stay.end - stay.start).days + 1,
        timezone=calendar.zone.key,
        pickup_starts_at=stay.pickup_at.isoformat(),
        pickup_ends_at=calendar.instant(stay.start, calendar.pickup_end).isoformat(),
        return_due_at=calendar.instant(stay.end, calendar.return_due).isoformat(),
        rent_minor=str(sum(int(item["rent_minor"]) for item in items)),
        deposit_minor=str(sum(int(item["deposit_minor"]) for item in items)),
        items=items,
        commercial_enabled=rentals_open(active),
        policy_id=version.policy_id,
        terms=version.policy.terms if version.policy else None,
        cancellation=rules,
    )


def _fee_rule(revision, kind, deadline, now):
    return partial(
        cancellation_fee,
        pickup_at=revision.pickup_at,
        now=now,
        no_show=kind == BookingChange.Kind.NO_SHOW,
        company_inability=kind == BookingChange.Kind.COMPANY_INABILITY,
        # Partial removals and date changes keep their usual fees.
        free_cancel=kind == BookingChange.Kind.CANCEL and deadline is not None and now < deadline,
    )


def _planned_lines(revision, rows, wanted, additions, models, slots, stay, namespace):
    demands = {
        item.line_key: item
        for item in CapacityDemand.objects.filter(booking_id=revision.booking_id, active=True)
    }
    lines = [
        _changed_line(
            line, saved, wanted[line.line_key], demands[line.line_key],
            models.get(line.model_id), slots[line.pk], stay,
        )
        for line, saved in rows
        if wanted[line.line_key]
    ]
    by_slug = {model.slug: model for model in models.values()}
    return lines + [
        _added_line(by_slug[slug], quantity, namespace, stay)
        for slug, quantity in sorted(additions.items())
    ]


def build_change(revision, kind, requested, active, now, namespace):
    rows = booking_lines(revision)
    wanted = _wanted_quantities(rows, requested)
    additions = requested.get("additions", {})
    amends = kind == BookingChange.Kind.AMEND
    adds = amends and requires_new_commitment(revision, requested, rows)
    if adds and not rentals_open(active):
        raise CommercialOperationsDisabled()
    stay = requested_stay(revision, requested, active, now)
    models = {}
    if adds:
        _check_new_commitment(revision, rows, wanted, additions, stay, now)
        models = _current_models(rows, wanted, additions, stay)
    elif kind == BookingChange.Kind.COMPANY_INABILITY:
        wanted = _company_quantities(rows, wanted, requested.get("purpose_lost"))
    elif not amends:
        wanted = dict.fromkeys(wanted, 0)

    slots = slot_segments(revision)
    deadline = grace_deadline(revision)
    fee_for = _fee_rule(revision, kind, deadline, now)
    cancelled, removed_slots, old_days = _cancellations(rows, wanted, slots, stay, fee_for)
    lines = _planned_lines(
        revision, rows, wanted, additions, models, slots, stay, namespace
    )
    if amends and not lines:
        raise ValidationError({"quantities": "Use cancellation to remove the entire booking."})
    if amends and not (adds or old_days):
        raise ValidationError({"quantities": "Provide a change to the current booking."})

    totals = Counter()
    for line in lines:
        totals[line.model_id] += len(line.slots)
    if adds:
        _verify_capacity(lines, totals, stay, revision.booking_id)
    agreement = _changed_agreement(revision, stay, lines, totals, active, deadline)
    plan = ChangePlan(agreement, lines, stay.version, cancelled, removed_slots, old_days)
    revised = int(agreement["rent_minor"]) + int(agreement["deposit_minor"])
    if max(revised, plan.new_rent + plan.new_deposit) > MAX_MINOR:
        raise ValidationError({"quantities": "The rental total is too large."})
    return plan
