import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
from uuid import uuid4, uuid5

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, ValidationError

from apps.accounts.access import lock_access
from apps.accounts.operating import current_operating_version, lock_operating_state
from apps.catalog.models import EquipmentModel
from apps.notifications.services import record_result
from apps.wallet.booking_adjustments import booking_returns, post_booking_adjustment
from apps.wallet.ledger import LedgerBalanceError, lock_booking_wallet
from apps.wallet.models import Wallet

from .booking import BOOKING_KEY_PATTERN, BookingConflict, booking_result, lock_models
from .calendar import RentalCalendar
from .cancellation import grace_deadline
from .cart import MAX_CART_LINES, MAX_CART_QUANTITY
from .change_plan import build_change, unavailable_models
from .closures import pickup_closures
from .extension import build_extension
from .models import (
    Allocation,
    Booking,
    BookingChange,
    BookingLine,
    CapacityDemand,
    OperationalIssue,
    OperationIntent,
    PriceSegment,
    RentalSlot,
    Revision,
    Unit,
)

OPEN_BOOKINGS = (Booking.State.CONFIRMED, Booking.State.PREPARING)
EXTENDABLE_BOOKINGS = (Booking.State.HANDED_OVER, Booking.State.PARTIAL_RETURN)
CUSTOMER_CHANGES = (BookingChange.Kind.AMEND, BookingChange.Kind.CANCEL, BookingChange.Kind.EXTEND)


def _get_booking(booking_id, *, owner=None):
    bookings = Booking.objects.select_for_update()
    if owner is not None:
        bookings = bookings.filter(customer=owner)
    booking = get_object_or_404(bookings, pk=booking_id)
    # Fetch the new revision after any wait for the booking lock.
    booking.current_revision = get_object_or_404(
        Revision.objects.select_related("operating_version__policy"),
        pk=booking.current_revision_id,
    )
    return booking


def _assert_current(booking, sequence, states=OPEN_BOOKINGS):
    if booking.current_revision.sequence != sequence:
        raise BookingConflict("booking_revision_conflict", "Review the current booking revision.")
    if booking.state not in states:
        raise BookingConflict("booking_state_conflict", "The booking no longer allows this action.")


def _difference(revision, plan, refunds, releases):
    source_parts = defaultdict(lambda: [0, 0])
    for index, parts in enumerate((refunds, releases)):
        for part in parts:
            source = part.original.source
            source_parts[str(source.transfer.topup.public_id)][index] += part.amount
    rent_return = sum(p.amount for p in refunds)
    deposit_return = sum(p.amount for p in releases)
    if rent_return + plan.fee != sum(day.rent for days, _ in plan.cancelled for day in days):
        raise LedgerBalanceError("Refunds and the fee do not account for the cancelled rent.")
    deposit_delta = revision.deposit_minor - int(plan.agreement["deposit_minor"])
    if deposit_return != plan.new_deposit + deposit_delta:
        raise LedgerBalanceError("The released deposits do not match the cancelled slots.")
    revised_rent = int(plan.agreement["rent_minor"])
    if revision.rent_minor + plan.new_rent != revised_rent + rent_return + plan.fee:
        raise LedgerBalanceError("The revised rent, refund and fee do not balance.")
    due = plan.new_rent + plan.new_deposit - rent_return - deposit_return
    return {
        "base_revision": revision.sequence,
        "currency": revision.currency,
        "currency_exponent": revision.currency_exponent,
        "fee_minor": str(plan.fee),
        "rent_refund_minor": str(rent_return),
        "deposit_release_minor": str(deposit_return),
        "new_rent_minor": str(plan.new_rent),
        "new_deposit_minor": str(plan.new_deposit),
        "amount_due_minor": str(max(0, due)),
        "wallet_credit_minor": str(max(0, -due)),
        "sources": [
            {
                "topup_id": key,
                "rent_refund_minor": str(amounts[0]),
                "deposit_release_minor": str(amounts[1]),
            }
            for key, amounts in sorted(source_parts.items())
        ],
        "cancelled_days": plan.old_days,
        "agreement": plan.agreement,
    }


def _compare_difference(difference):
    agreement = difference["agreement"]
    # Closing the commercial gate does not invalidate a reviewed pure reduction.
    return dict(
        difference,
        agreement={key: value for key, value in agreement.items() if key != "commercial_enabled"},
    )


def _calculate(booking, kind, requested, version, wallet, now, reference):
    if kind == BookingChange.Kind.AMEND and booking.no_show_at and now >= booking.no_show_at:
        raise BookingConflict("pickup_day_ended", "The pickup day has ended.")
    revision = booking.current_revision
    if kind == BookingChange.Kind.EXTEND:
        plan = build_extension(booking, requested, version, now)
        difference = _difference(revision, plan, [], [])
        return plan, [], [], dict(difference, operational_state=booking.state)
    plan = build_change(revision, kind, requested, version, now, reference)
    refunds, releases = booking_returns(wallet, plan.cancelled, plan.removed_slots)
    return plan, refunds, releases, _difference(revision, plan, refunds, releases)


def _validate_requested(kind, requested):
    fields = {
        BookingChange.Kind.AMEND: {"quantities", "additions", "start_date", "end_date"},
        BookingChange.Kind.EXTEND: {"end_date"},
        BookingChange.Kind.COMPANY_INABILITY: {"quantities", "reason", "purpose_lost"},
        BookingChange.Kind.CANCEL: set(),
    }
    if not isinstance(requested, dict) or requested.keys() - fields[kind]:
        raise ValidationError({"action": "The requested fields are not allowed for this action."})
    if kind == BookingChange.Kind.EXTEND:
        try:
            date.fromisoformat(requested["end_date"])
        except (KeyError, ValueError, TypeError):
            raise ValidationError({"end_date": "Provide a valid return date."}) from None
    for name, minimum in (("quantities", 0), ("additions", 1)):
        values = requested.get(name, {})
        if (
            not isinstance(values, dict)
            or len(values) > MAX_CART_LINES
            or any(
                type(value) is not int or not minimum <= value <= MAX_CART_QUANTITY
                for value in values.values()
            )
        ):
            raise ValidationError({name: "Provide valid quantities."})
    if kind == BookingChange.Kind.COMPANY_INABILITY:
        reason = requested.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
            raise ValidationError({"reason": "Record why the company cannot fulfil this booking."})


@transaction.atomic
def preview_change(actor, booking_id, sequence, kind, requested):
    if not actor.is_authenticated:
        raise NotAuthenticated()
    if kind not in CUSTOMER_CHANGES:
        raise ValidationError({"action": "Choose a customer action."})
    _validate_requested(kind, requested)
    lock_access(actor)
    booking = _get_booking(booking_id, owner=actor)
    states = EXTENDABLE_BOOKINGS if kind == BookingChange.Kind.EXTEND else OPEN_BOOKINGS
    _assert_current(booking, sequence, states)
    now = timezone.now()
    reference = uuid4()
    wallet = Wallet.objects.filter(owner=actor).first()
    _, _, _, difference = _calculate(
        booking, kind, requested, current_operating_version(), wallet, now, reference
    )
    expires_at = now + timedelta(seconds=settings.QUOTE_SECONDS)
    if kind == BookingChange.Kind.CANCEL:
        deadline = grace_deadline(booking.current_revision)
        if deadline and now < deadline:
            expires_at = min(expires_at, deadline)
    return BookingChange.objects.create(
        id=reference,
        base=booking.current_revision,
        actor=actor,
        kind=kind,
        requested=requested,
        difference=difference,
        expires_at=expires_at,
    )


def _lock_inventory(booking, requested):
    ids = set(booking.current_revision.lines.values_list("model_id", flat=True))
    slugs = requested.get("additions", {})
    additions = dict(EquipmentModel.objects.filter(slug__in=slugs).values_list("slug", "pk"))
    if set(additions) != set(slugs):
        raise unavailable_models({slug: slugs[slug] for slug in slugs if slug not in additions})
    ids.update(additions.values())
    lock_models(ids)
    if dict(EquipmentModel.objects.filter(slug__in=slugs).values_list("slug", "pk")) != additions:
        raise BookingConflict("change_preview_changed", "Review the currently available models.")
    unit_ids = Allocation.objects.filter(
        demand__booking=booking,
        active=True,
    ).values("unit_id")
    list(Unit.objects.select_for_update().filter(pk__in=unit_ids).order_by("pk"))


def _record_lines(revision, plan):
    booking_id = revision.booking_id
    lines = BookingLine.objects.bulk_create(
        [
            BookingLine(
                revision=revision,
                line_key=line.key,
                model_id=line.model_id,
                quantity=len(line.slots),
                package=item["package"] or "",
                package_version=item["package_version"],
                essential=item["essential"],
                rent_minor=int(item["rent_minor"]),
                deposit_minor=int(item["deposit_minor"]),
            )
            for line, item in zip(plan.lines, plan.agreement["items"], strict=True)
        ]
    )
    last = dict(
        RentalSlot.objects.filter(booking_id=booking_id)
        .values("line_key")
        .annotate(last=Max("ordinal"))
        .values_list("line_key", "last")
    )
    new_slots = []
    for line in plan.lines:
        for proposal in line.slots:
            if proposal.slot is None:
                last[line.key] = last.get(line.key, 0) + 1
                new_slots.append(
                    RentalSlot(
                        booking_id=booking_id,
                        line_key=line.key,
                        ordinal=last[line.key],
                        deposit_minor=proposal.deposit,
                    )
                )
    RentalSlot.objects.bulk_create(new_slots)
    pending_slots = iter(new_slots)
    segments, rent_parts, deposit_parts = [], [], []
    for line, booked in zip(plan.lines, lines, strict=True):
        for proposal in line.slots:
            slot = proposal.slot or next(pending_slots)
            for index, span in enumerate(proposal.spans):
                segment = PriceSegment(
                    line=booked,
                    slot=slot,
                    start_date=span.start,
                    end_date=span.end,
                    daily_minor=span.daily,
                    price_version=span.price_version,
                    original=span.original,
                )
                segments.append(segment)
                if span.original is None and span.rent:
                    rent_parts.append((segment, span.rent))
                if proposal.slot is None and index == 0 and proposal.deposit:
                    deposit_parts.append((segment, proposal.deposit))
    PriceSegment.objects.bulk_create(segments)

    if plan.extensions is not None:
        extended = list(Allocation.objects.filter(pk__in=plan.extensions).order_by("pk"))
        periods_by_demand = {}
        for allocation in extended:
            allocation.period = plan.extensions[allocation.pk]
            allocation.due_at = revision.due_at
            periods_by_demand[allocation.demand_id] = allocation.period
        Allocation.objects.bulk_update(extended, ["period", "due_at"])
        CapacityDemand.objects.bulk_update(
            [CapacityDemand(pk=pk, period=period) for pk, period in periods_by_demand.items()],
            ["period"],
        )
        OperationalIssue.objects.filter(
            allocation_id__in=plan.extensions,
            kind=OperationalIssue.Kind.LATE,
            closed_at__isnull=True,
        ).update(closed_at=timezone.now())
        return rent_parts, deposit_parts

    Allocation.objects.filter(demand__booking_id=booking_id, active=True).update(active=False)
    CapacityDemand.objects.filter(booking_id=booking_id, active=True).update(active=False)
    CapacityDemand.objects.bulk_create(
        [
            CapacityDemand(
                booking_id=booking_id,
                line_key=line.key,
                model_id=line.model_id,
                quantity=len(line.slots),
                period=line.period,
            )
            for line in plan.lines
        ]
    )
    return rent_parts, deposit_parts


def _apply(booking, change, plan, refunds, releases, wallet, actor):
    prior = booking.current_revision
    agreement = plan.agreement
    revision = Revision.objects.create(
        booking=booking,
        change=change,
        sequence=prior.sequence + 1,
        pickup_at=datetime.fromisoformat(agreement["pickup_starts_at"]),
        due_at=datetime.fromisoformat(agreement["return_due_at"]),
        operating_version=plan.version,
        policy_id=agreement["policy_id"],
        currency=prior.currency,
        currency_exponent=prior.currency_exponent,
        rent_minor=int(agreement["rent_minor"]),
        deposit_minor=int(agreement["deposit_minor"]),
        agreement=agreement,
    )
    rent_parts, deposit_parts = _record_lines(revision, plan)
    # Validate the actual wallet movement against the accepted preview inside the transaction.
    reviewed = change.difference
    credit = int(reviewed["wallet_credit_minor"]) - int(reviewed["amount_due_minor"])
    available = wallet.available_minor if wallet else 0
    held = wallet.held_minor if wallet else 0
    refundable = wallet.refundable_rent_minor if wallet else 0
    expected = (
        available + credit,
        held + revision.deposit_minor - prior.deposit_minor,
        refundable + (revision.rent_minor - prior.rent_minor if plan.extensions is None else 0),
    )
    post_booking_adjustment(
        wallet, actor, revision, prior.rent_minor, refunds, releases, rent_parts, deposit_parts,
        refundable=plan.extensions is None,
    )
    posted = (
        wallet.available_minor, wallet.held_minor, wallet.refundable_rent_minor
    ) if wallet else (0, 0, 0)
    if posted != expected:
        raise LedgerBalanceError("The wallet movement differs from the reviewed booking change.")
    if change.kind == BookingChange.Kind.EXTEND:
        booking.current_revision = revision
        booking.save(update_fields=["current_revision"])
        record_result("booking.extended", booking.pk, booking.customer_id, occurrence_ref=change.pk)
        return revision
    if change.kind == BookingChange.Kind.NO_SHOW:
        state, event = Booking.State.NO_SHOW, "booking.no_show"
    elif change.kind == BookingChange.Kind.COMPANY_INABILITY:
        state = Booking.State.CONFIRMED if plan.lines else Booking.State.CANCELLED
        event = "booking.company_inability"
    elif not plan.lines:
        state, event = Booking.State.CANCELLED, "booking.cancelled"
    else:
        state, event = Booking.State.CONFIRMED, "booking.changed"
    booking.current_revision = revision
    booking.state = state
    calendar = RentalCalendar.from_configuration(plan.version.configuration)
    booking.no_show_at = (
        calendar.instant(date.fromisoformat(agreement["start_date"]), calendar.closes)
        if plan.lines
        else None
    )
    booking.prepared_at = None
    terminal = state in (Booking.State.CANCELLED, Booking.State.NO_SHOW)
    booking.closed_at = timezone.now() if terminal else None
    booking.save(
        update_fields=["current_revision", "state", "no_show_at", "prepared_at", "closed_at"],
    )
    record_result(event, booking.pk, booking.customer_id, occurrence_ref=change.pk)
    return revision


def _intent(actor, key, action, payload):
    if not actor.is_authenticated:
        raise NotAuthenticated()
    if not isinstance(key, str) or not re.fullmatch(BOOKING_KEY_PATTERN, key):
        raise ValidationError({"Idempotency-Key": "Enter a key using letters, digits, - or _."})
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    intent, created = OperationIntent.objects.get_or_create(
        actor=actor,
        key=key,
        action=action,
        defaults={"payload_digest": digest},
    )
    lock_access(actor, "operations" if action == OperationIntent.Action.COMPANY_INABILITY else None)
    if intent.payload_digest != digest:
        raise BookingConflict("idempotency_conflict", "This key belongs to another request.")
    return intent, created


def _save_result(intent, revision):
    intent.result = revision
    intent.save(update_fields=["result"])
    return revision, True


@transaction.atomic
def commit_change(actor, booking_id, preview_id, key):
    action = OperationIntent.Action.BOOKING_CHANGE
    intent, created = _intent(actor, key, action, [str(booking_id), str(preview_id)])
    if not created:
        return booking_result(actor, key, action), False
    active = lock_operating_state(require_open=False)
    booking = _get_booking(booking_id, owner=actor)
    change = get_object_or_404(
        BookingChange.objects.select_for_update(of=("self",)).select_related("base"),
        pk=preview_id,
        actor=actor,
        base__booking=booking,
        kind__in=CUSTOMER_CHANGES,
    )
    _assert_current(
        booking, change.base.sequence,
        EXTENDABLE_BOOKINGS if change.kind == BookingChange.Kind.EXTEND else OPEN_BOOKINGS,
    )
    _lock_inventory(booking, change.requested)
    wallet = lock_booking_wallet(booking.customer)
    now = timezone.now()
    plan, refunds, releases, difference = _calculate(
        booking, change.kind, change.requested, active, wallet, now, change.pk
    )
    # The checked time follows all blocking locks. A new fee needs new consent.
    if change.expires_at <= now or _compare_difference(difference) != _compare_difference(
        change.difference
    ):
        raise BookingConflict(
            "change_preview_changed",
            "Review a fresh preview before confirming.",
            difference=difference,
        )
    return _save_result(intent, _apply(booking, change, plan, refunds, releases, wallet, actor))


@transaction.atomic
def company_inability(actor, booking_id, sequence, requested, key):
    _validate_requested(BookingChange.Kind.COMPANY_INABILITY, requested)
    action = OperationIntent.Action.COMPANY_INABILITY
    intent, created = _intent(actor, key, action, [str(booking_id), sequence, requested])
    if not created:
        return booking_result(actor, key, action), False
    booking = _get_booking(booking_id)
    _assert_current(booking, sequence)
    _lock_inventory(booking, requested)
    wallet = lock_booking_wallet(booking.customer)
    kind = BookingChange.Kind.COMPANY_INABILITY
    reference = uuid4()
    plan, refunds, releases, difference = _calculate(
        booking, kind, requested, current_operating_version(), wallet, timezone.now(), reference
    )
    change = BookingChange.objects.create(
        id=reference,
        base=booking.current_revision,
        actor=actor,
        kind=kind,
        requested=requested,
        difference=difference,
    )
    return _save_result(intent, _apply(booking, change, plan, refunds, releases, wallet, actor))


@transaction.atomic
def mark_no_show(booking_id, sequence):
    active = lock_operating_state(require_open=False)
    booking = _get_booking(booking_id)
    if (
        booking.state not in OPEN_BOOKINGS
        or booking.current_revision.sequence != sequence
        or booking.no_show_at is None
        or booking.no_show_at > timezone.now()
        or pickup_closures(booking.current_revision).exists()
    ):
        return False
    _lock_inventory(booking, {})
    wallet = lock_booking_wallet(booking.customer)
    kind = BookingChange.Kind.NO_SHOW
    reference = uuid5(booking.pk, f"no-show:{sequence}")
    plan, refunds, releases, difference = _calculate(
        booking, kind, {}, active, wallet, timezone.now(), reference
    )
    change = BookingChange.objects.create(
        id=reference,
        base=booking.current_revision,
        kind=kind,
        difference=difference,
    )
    _apply(booking, change, plan, refunds, releases, wallet, None)
    return True
