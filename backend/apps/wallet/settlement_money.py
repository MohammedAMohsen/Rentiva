from django.db.models import Sum

from .booking_adjustments import ReturnPart, _post_return
from .ledger import LedgerBalanceError, _write_entry
from .models import (
    FundAllocation,
    FundingSource,
    Hold,
    LedgerEntry,
    SettlementMovement,
)


def remaining_deposit(case, wallet):
    if wallet is None:
        return []
    return list(
        FundAllocation.objects.filter(
            entry__wallet=wallet,
            entry__kind=LedgerEntry.Kind.HOLD,
            hold__kind=Hold.Kind.DEPOSIT,
            hold__subject_ref=case.booking_id,
            segment__slot_id=case.allocation.slot_id,
        )
        .annotate(used=Sum("reversals__amount_minor", default=0))
        .order_by("pk")
    )


def net_collected(case):
    entries = LedgerEntry.objects.filter(settlementmovement__revision__case=case)
    charged = -entries.filter(kind=LedgerEntry.Kind.SETTLEMENT).aggregate(
        total=Sum("delta_held", default=0)
    )["total"]
    refunded = entries.filter(kind=LedgerEntry.Kind.SETTLEMENT_REFUND).aggregate(
        total=Sum("delta_available", default=0)
    )["total"]
    return charged - refunded


def deposit_total(originals):
    return sum(row.amount_minor - row.used for row in originals)


def _parts(originals, amount):
    parts = []
    for row in originals:
        portion = min(amount, row.amount_minor - row.used)
        if portion > 0:
            parts.append(ReturnPart(row, portion))
            amount -= portion
    if amount:
        raise LedgerBalanceError("The case deposit does not cover the movement.")
    return parts


def move_deposit(
    case, wallet, actor, revision, amount, *, decision=None, charge=False, reference=None
):
    if not amount:
        return
    originals = remaining_deposit(case, wallet)
    parts = _parts(originals, amount)
    sources = {
        row.pk: row
        for row in FundingSource.objects.select_for_update()
        .filter(pk__in={part.original.source_id for part in parts})
        .order_by("pk")
    }
    hold = Hold.objects.get(wallet=wallet, kind=Hold.Kind.DEPOSIT, subject_ref=case.booking_id)
    reference = reference or (decision.pk if decision else revision.pk)
    if charge:
        allocations = []
        for part in parts:
            source = sources[part.original.source_id]
            source.held_minor -= part.amount
            source.save(update_fields=["held_minor"])
            allocations.append(
                FundAllocation(
                    source=source,
                    hold=hold,
                    segment_id=part.original.segment_id,
                    original_allocation=part.original,
                    amount_minor=part.amount,
                )
            )
        hold.remaining_minor -= amount
        hold.save(update_fields=["remaining_minor"])
        entry = _write_entry(
            wallet,
            actor,
            LedgerEntry.Kind.SETTLEMENT,
            reference,
            0,
            -amount,
            allocations,
            original=parts[0].original.entry,
        )
    else:
        _post_return(wallet, actor, reference, LedgerEntry.Kind.RELEASE, parts, sources, hold)
        entry = LedgerEntry.objects.get(
            wallet=wallet, kind=LedgerEntry.Kind.RELEASE, operation_ref=reference
        )
    SettlementMovement.objects.create(revision=revision, decision=decision, entry=entry)


def refund_collected(case, wallet, actor, revision, decision, amount):
    originals = list(
        FundAllocation.objects.filter(
            entry__settlementmovement__revision__case=case,
            entry__kind=LedgerEntry.Kind.SETTLEMENT,
        )
        .annotate(used=Sum("reversals__amount_minor", default=0))
        .order_by("pk")
    )
    parts = _parts(originals, amount)
    sources = {
        row.pk: row
        for row in FundingSource.objects.select_for_update()
        .filter(pk__in={part.original.source_id for part in parts})
        .order_by("pk")
    }
    _post_return(wallet, actor, decision.pk, LedgerEntry.Kind.SETTLEMENT_REFUND, parts, sources)
    entry = LedgerEntry.objects.get(
        wallet=wallet, kind=LedgerEntry.Kind.SETTLEMENT_REFUND, operation_ref=decision.pk
    )
    SettlementMovement.objects.create(revision=revision, decision=decision, entry=entry)
