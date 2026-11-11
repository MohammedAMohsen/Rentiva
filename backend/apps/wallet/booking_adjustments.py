from collections import defaultdict
from dataclasses import dataclass

from django.db.models import Q, Sum

from .ledger import (
    InsufficientFunds,
    LedgerBalanceError,
    MoneyConflict,
    _allocate_available,
    _write_entry,
    adjust_refundable_rent,
)
from .models import FundAllocation, Hold, LedgerEntry


@dataclass(frozen=True)
class ReturnPart:
    original: FundAllocation
    amount: int


def _overlap_parts(days, originals):
    segment = days.segment.original or days.segment
    lower = (days.start - segment.start_date).days * segment.daily_minor
    upper = lower + days.rent
    offset = 0
    parts = []
    for original in originals:
        end = offset + original.amount_minor
        amount = min(upper, end) - max(lower, offset)
        if amount > 0:
            parts.append(ReturnPart(original, amount))
        offset = end
    if sum(part.amount for part in parts) != days.rent:
        raise LedgerBalanceError("Original allocations do not cover the cancelled days.")
    return parts


def booking_returns(wallet, cancelled, removed_slots):
    """Find original funding portions for each set of cancelled days and dropped slots."""
    parts = [(days, fee) for days, fee in cancelled if days]
    segment_ids = {day.segment.original_id or day.segment.pk for days, _ in parts for day in days}
    if not segment_ids and not removed_slots:
        return [], []
    if wallet is None:
        if any(day.rent for days, _ in parts for day in days):
            raise LedgerBalanceError("The booking wallet is missing.")
        return [], []

    originals = defaultdict(list)
    for row in (
        FundAllocation.objects.filter(
            entry__wallet=wallet, entry__kind=LedgerEntry.Kind.RENT, segment_id__in=segment_ids
        )
        .select_related("source__transfer__topup")
        .order_by("id")
    ):
        originals[row.segment_id].append(row)

    refunds = []
    for days, fee in parts:
        portions = [
            part
            for day in days
            for part in _overlap_parts(day, originals[day.segment.original_id or day.segment.pk])
        ]
        portions.sort(
            key=lambda part: (
                part.original.source.available_since,
                part.original.source_id,
                part.original.pk,
            )
        )
        for part in portions:
            kept = min(fee, part.amount)
            fee -= kept
            if part.amount > kept:
                refunds.append(ReturnPart(part.original, part.amount - kept))
        if fee:
            raise LedgerBalanceError("Cancelled rent does not cover the fee.")

    releases = [
        ReturnPart(row, row.amount_minor - row.returned)
        for row in FundAllocation.objects.filter(
            entry__wallet=wallet,
            entry__kind=LedgerEntry.Kind.HOLD,
            segment__slot_id__in=removed_slots,
            hold__kind=Hold.Kind.DEPOSIT,
        )
        .select_related("source__transfer__topup")
        .annotate(returned=Sum("reversals__amount_minor", default=0))
        .order_by("id")
        if row.amount_minor > row.returned
    ]
    return refunds, releases


def _post_return(wallet, actor, reference, kind, parts, sources, hold=None):
    if not parts:
        return
    totals = defaultdict(int)
    for part in parts:
        totals[part.original.pk] += part.amount
    returned = dict(
        FundAllocation.objects.filter(original_allocation_id__in=totals)
        .values("original_allocation_id")
        .annotate(amount=Sum("amount_minor"))
        .values_list("original_allocation_id", "amount")
    )
    for part in parts:
        row = part.original
        if row.amount_minor - returned.get(row.pk, 0) < totals[row.pk]:
            raise LedgerBalanceError("A booking return exceeded its original allocation.")
    total = sum(totals.values())
    if hold is not None:
        if total > hold.remaining_minor or any(p.original.hold_id != hold.pk for p in parts):
            raise LedgerBalanceError("A booking release exceeded its deposit hold.")
        hold.remaining_minor -= total
        hold.save(update_fields=["remaining_minor"])
    allocations = []
    touched = {}
    for part in parts:
        row = part.original
        source = sources[row.source_id]
        source.available_minor += part.amount
        if hold is not None:
            source.held_minor -= part.amount
        touched[source.pk] = source
        allocations.append(
            FundAllocation(
                source=source,
                segment_id=row.segment_id,
                hold=hold,
                original_allocation=row,
                amount_minor=part.amount,
            )
        )
    wallet.sources.bulk_update(touched.values(), ["available_minor", "held_minor"])
    entry_ids = {part.original.entry_id for part in parts}
    original = LedgerEntry.objects.get(pk=entry_ids.pop()) if len(entry_ids) == 1 else None
    _write_entry(
        wallet,
        actor,
        kind,
        reference,
        total,
        -total if hold else 0,
        allocations,
        original=original,
    )


def release_inspected_deposit(wallet, actor, booking_id, slot_id, reference):
    _, releases = booking_returns(wallet, [], [slot_id])
    if not releases:
        return
    sources = {
        row.pk: row
        for row in wallet.sources.select_for_update()
        .filter(pk__in={part.original.source_id for part in releases})
        .order_by("id")
    }
    hold = wallet.holds.get(kind=Hold.Kind.DEPOSIT, subject_ref=booking_id)
    _post_return(wallet, actor, reference, LedgerEntry.Kind.RELEASE, releases, sources, hold)


def post_booking_adjustment(
    wallet, actor, revision, previous_rent, refunds, releases, rent_parts, deposit_parts,
    *, refundable=True,
):
    rent = sum(amount for _, amount in rent_parts)
    deposit = sum(amount for _, amount in deposit_parts)
    rent_delta = revision.rent_minor - previous_rent
    if not (refunds or releases or rent or deposit or rent_delta):
        return
    if wallet is None:
        if rent_delta < 0:
            raise LedgerBalanceError("The booking wallet is missing.")
        raise InsufficientFunds(rent + deposit)
    if (wallet.currency, wallet.exponent) != (revision.currency, revision.currency_exponent):
        raise MoneyConflict()
    needed = rent + deposit - sum(part.amount for part in refunds + releases)
    if needed > wallet.available_minor:
        raise InsufficientFunds(needed - wallet.available_minor)

    reference = revision.change_id
    touched = Q(pk__in={part.original.source_id for part in refunds + releases})
    if rent or deposit:
        touched |= Q(available_minor__gt=0)
    sources = {
        row.pk: row
        for row in wallet.sources.select_for_update()
        .filter(touched)
        .order_by("id")
    }
    hold = None
    if deposit or releases:
        hold, _ = wallet.holds.get_or_create(
            kind=Hold.Kind.DEPOSIT,
            subject_ref=revision.booking_id,
            defaults={"remaining_minor": 0},
        )
    _post_return(wallet, actor, reference, LedgerEntry.Kind.RENT_REFUND, refunds, sources)
    _post_return(wallet, actor, reference, LedgerEntry.Kind.RELEASE, releases, sources, hold)
    if rent or deposit:
        available = sorted(
            (source for source in sources.values() if source.available_minor),
            key=lambda source: (source.available_since, source.pk),
        )
        if rent:
            allocations = _allocate_available(available, rent_parts)
            _write_entry(wallet, actor, LedgerEntry.Kind.RENT, reference, -rent, 0, allocations)
        if deposit:
            hold.remaining_minor += deposit
            hold.save(update_fields=["remaining_minor"])
            allocations = _allocate_available(available, deposit_parts, hold=hold)
            _write_entry(
                wallet, actor, LedgerEntry.Kind.HOLD, reference, -deposit, deposit, allocations
            )
    if refundable:
        adjust_refundable_rent(wallet, rent_delta)
