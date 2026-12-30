from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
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
    new_rent: int
    new_deposit: int
    extensions: dict[int, DateTimeTZRange] | None = None

    @property
    def fee(self):
        return sum(fee for _, fee in self.cancelled)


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


def _dates(revision, requested, active, now):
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
        opening_days = RentalCalendar.current(active, version)
        if not (start <= end and calendar.is_open(end) and opening_days.is_open(end)):
            raise ValidationError({"end_date": "Choose an open return date on or after pickup."})
        days = (end - start).days + 1
        today = now.astimezone(calendar.zone).date()
        if not calendar.minimum_days <= days <= calendar.maximum_days:
            raise ValidationError(
                {"end_date": "Choose a period within the rental duration limits."}
            )
        if end > today + timedelta(days=calendar.horizon_days):
            raise ValidationError({"end_date": "Choose a date within the local booking horizon."})
        if calendar.instant(end, calendar.return_due) <= now:
            raise ValidationError({"end_date": "The requested return time has passed."})
        validate_open_windows(calendar, None, end)
    return start, end, old_end, moved, version, calendar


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


def _period(row, model, start_at, end, old_end, calendar, *, moved, adds):
    if row and not moved and end == old_end and not adds:
        return row.period
    occupancy = calendar.occupancy_end(end, model.handling_minutes)
    if occupancy is None:
        raise BookingConflict("verification_unavailable", "Occupancy could not be verified.")
    if row and not moved:
        if end >= old_end:
            occupancy = max(occupancy, row.period.upper)
        elif not adds:
            occupancy = min(occupancy, row.period.upper)
    return DateTimeTZRange(start_at, occupancy, "[)")


def _saved_spans(segments, end, remove):
    keep = []
    cancel = []
    for segment in segments:
        if not remove and segment.start_date <= end:
            keep.append(
                Span(
                    segment.start_date,
                    min(end, segment.end_date),
                    segment.daily_minor,
                    segment.price_version,
                    segment.original or segment,
                )
            )
        if remove or segment.end_date > end:
            start = segment.start_date if remove else max(segment.start_date, end + DAY)
            cancel.append(CancelledDays(segment, start, segment.end_date))
    return keep, cancel


def _item_snapshot(line):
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


def build_change(revision, kind, requested, active, now, namespace):
    rows = booking_lines(revision)
    quantities = requested.get("quantities", {})
    if set(quantities) - {str(line.line_key) for line, _ in rows}:
        raise ValidationError({"quantities": "Select lines from the current revision."})
    adds = kind == BookingChange.Kind.AMEND and requires_new_commitment(revision, requested, rows)
    if adds and not rentals_open(active):
        raise CommercialOperationsDisabled()
    start, end, old_end, moved, version, calendar = _dates(revision, requested, active, now)
    schedule = version.configuration["calendar"]
    new_slugs = requested.get("additions", {})
    if adds:
        if not moved and now >= datetime.fromisoformat(revision.agreement["pickup_ends_at"]):
            raise BookingConflict("pickup_window_ended", "The saved pickup window has ended.")
        kept_choices = {
            item["cart_line"]
            for line, item in rows
            if quantities.get(str(line.line_key), line.quantity) > 0
        }
        if len(kept_choices) + len(new_slugs) > MAX_CART_LINES:
            raise ValidationError(
                {"additions": _("Keep at most {count} choices.").format(count=MAX_CART_LINES)}
            )
        requested_slots = sum(quantities.get(str(line.line_key), line.quantity) for line, _ in rows)
        if requested_slots + sum(new_slugs.values()) > schedule["allocation_attempts"]:
            raise BookingConflict(
                "verification_unavailable", "Quantity exceeds verification limits."
            )
    start_at = calendar.instant(start, calendar.pickup_start) if moved else revision.pickup_at
    adjustments = kind in (BookingChange.Kind.AMEND, BookingChange.Kind.COMPANY_INABILITY)
    reduced = {
        line.line_key
        for line, _ in rows
        if quantities.get(str(line.line_key), line.quantity) < line.quantity
    }
    company = kind == BookingChange.Kind.COMPANY_INABILITY
    if company:
        if any(quantities.get(str(line.line_key), 0) > line.quantity for line, _ in rows):
            raise ValidationError({"quantities": "Company inability can only reduce a booking."})
        essential_lost = any(line.line_key in reduced and line.essential for line, _ in rows)
        if requested.get("purpose_lost") and not essential_lost:
            raise ValidationError({"purpose_lost": "Select an affected essential component."})
        if not reduced:
            raise ValidationError({"quantities": "Select the affected quantity."})
        if requested.get("purpose_lost") or any(
            line.essential and quantities.get(str(line.line_key), line.quantity) == 0
            for line, _ in rows
        ):
            adjustments = False

    demand = {
        item.line_key: item
        for item in CapacityDemand.objects.filter(booking_id=revision.booking_id, active=True)
    }
    segments = defaultdict(lambda: defaultdict(list))
    for segment in (
        PriceSegment.objects.filter(line__revision=revision)
        .select_related("original", "slot")
        .order_by("slot__ordinal", "start_date", "pk")
    ):
        segments[segment.line_id][segment.slot_id].append(segment)

    model_ids = {line.model_id for line, _ in rows}
    current = {}
    models_by_slug = {}
    if adds:
        current = {
            model.pk: model
            for model in model_details().filter(
                Q(pk__in=model_ids) | Q(slug__in=new_slugs), price_version__isnull=False
            )
        }
        models_by_slug = {model.slug: model for model in current.values()}
        missing = Counter({
            slug: count for slug, count in new_slugs.items() if slug not in models_by_slug
        })
        for line, saved in rows:
            quantity = quantities.get(str(line.line_key), line.quantity)
            needs_stock = quantity and (moved or end > old_end or quantity > line.quantity)
            if needs_stock and line.model_id not in current:
                missing[saved["model"]] += quantity
        if missing:
            raise unavailable_models(missing)

    result = []
    removed_slots = []
    cancelled = []
    old_days = []
    new_rent = new_deposit = 0
    model_totals = Counter()
    # Partial removals and date changes keep their usual fees. An amendment cannot
    # restart the clock or move a previously promised cutoff later.
    deadline = grace_deadline(revision)
    free_cancel = kind == BookingChange.Kind.CANCEL and deadline is not None and now < deadline
    rules = revision.agreement["cancellation"]
    if deadline:
        rules = dict(rules, grace_ends_at=min(deadline, start_at).isoformat())

    for line, saved in rows:
        quantity = quantities.get(str(line.line_key), line.quantity) if adjustments else 0
        model = current.get(line.model_id)
        line_adds = bool(quantity and (moved or end > old_end or quantity > line.quantity))
        if quantity:
            model_totals[line.model_id] += quantity
            new_line = LinePlan(
                line.line_key,
                line.model_id,
                dict(saved),
                _period(
                    demand[line.line_key],
                    model or line.model,
                    start_at,
                    end,
                    old_end,
                    calendar,
                    moved=moved,
                    adds=line_adds,
                ),
            )
            if moved:
                new_line.item.update(_model_terms(model))
        previous = segments[line.pk]
        for index, (slot_id, slot_segments) in enumerate(previous.items()):
            remove = moved or index >= quantity
            kept, cut = _saved_spans(slot_segments, end, remove)
            slot = slot_segments[0].slot
            if remove:
                removed_slots.append(slot_id)
            if cut:
                fee = cancellation_fee(
                    cut,
                    revision.pickup_at,
                    now,
                    company_inability=company,
                    free_cancel=free_cancel,
                    no_show=kind == BookingChange.Kind.NO_SHOW,
                )
                cancelled.append((cut, fee))
                for part in cut:
                    old_days.append(
                        {
                            "line_key": str(line.line_key),
                            "slot": slot.ordinal,
                            "start_date": part.start.isoformat(),
                            "end_date": part.end.isoformat(),
                            "daily_minor": str(part.segment.daily_minor),
                        }
                    )
            if not remove:
                if end > old_end:
                    added = Span(old_end + DAY, end, model.daily_minor, model.price_version)
                    new_rent += added.rent
                    kept.append(added)
                new_line.slots.append(SlotPlan(slot, slot.deposit_minor, kept))
        if quantity:
            added_quantity = quantity if moved else max(0, quantity - line.quantity)
            if added_quantity:
                span = Span(start, end, model.daily_minor, model.price_version)
                new_line.slots.extend(
                    SlotPlan(None, model.deposit_minor, [span]) for _ in range(added_quantity)
                )
                new_rent += span.rent * added_quantity
                new_deposit += model.deposit_minor * added_quantity
            result.append(new_line)

    for slug, quantity in sorted(new_slugs.items()):
        model = models_by_slug[slug]
        model_totals[model.pk] += quantity
        line = LinePlan(
            uuid5(namespace, slug),
            model.pk,
            dict(
                _model_terms(model),
                cart_line=str(uuid5(namespace, "cart:" + slug)),
                package=None,
                package_version=None,
                essential=None,
            ),
            _period(None, model, start_at, end, old_end, calendar, moved=moved, adds=True),
        )
        span = Span(start, end, model.daily_minor, model.price_version)
        line.slots = [SlotPlan(None, model.deposit_minor, [span]) for _ in range(quantity)]
        new_rent += span.rent * quantity
        new_deposit += model.deposit_minor * quantity
        result.append(line)

    if kind == BookingChange.Kind.AMEND and not result:
        raise ValidationError({"quantities": "Use cancellation to remove the entire booking."})
    if kind == BookingChange.Kind.AMEND and not (adds or old_days):
        raise ValidationError({"quantities": "Provide a change to the current booking."})

    if adds:
        proposed = defaultdict(list)
        for line in result:
            proposed[line.model_id].append((line.period, len(line.slots)))
        slugs = {line.model_id: line.item["model"] for line in result}
        statuses = check_availability_groups(
            proposed,
            attempts=schedule["allocation_attempts"],
            milliseconds=schedule["allocation_ms"],
            exclude_booking=revision.booking_id,
        )
        issues = [
            {
                "model": slugs[model_id],
                "requested_quantity": model_totals[model_id],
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

    items = [_item_snapshot(line) for line in result]
    for line, item in zip(result, items, strict=True):
        item["requested_model_quantity"] = item["verified_model_quantity"] = model_totals[
            line.model_id
        ]
    rent = sum(int(item["rent_minor"]) for item in items)
    deposit = sum(int(item["deposit_minor"]) for item in items)
    if max(rent + deposit, new_rent + new_deposit) > MAX_MINOR:
        raise ValidationError({"quantities": "The rental total is too large."})
    agreement = dict(revision.agreement)
    agreement.update(
        start_date=start.isoformat(),
        end_date=end.isoformat(),
        days=(end - start).days + 1,
        timezone=calendar.zone.key,
        pickup_starts_at=start_at.isoformat(),
        pickup_ends_at=calendar.instant(start, calendar.pickup_end).isoformat(),
        return_due_at=calendar.instant(end, calendar.return_due).isoformat(),
        rent_minor=str(rent),
        deposit_minor=str(deposit),
        items=items,
        commercial_enabled=rentals_open(active),
        policy_id=version.policy_id,
        terms=version.policy.terms if version.policy else None,
        cancellation=rules,
    )
    return ChangePlan(
        agreement, result, version, cancelled, removed_slots, old_days, new_rent, new_deposit
    )
