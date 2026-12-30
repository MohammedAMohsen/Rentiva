import uuid

from django.db import transaction

from .balance_check import refund_differences, wallet_differences
from .ledger import LedgerBalanceError, _write_entry, raise_differences
from .models import FundAllocation, Hold, LedgerEntry, Wallet


def reserve_part(wallet, owner, refund, source, destination, consent, amount):
    from .models import RefundPart

    hold = Hold.objects.create(
        wallet=wallet,
        kind=Hold.Kind.EXTERNAL_REFUND,
        subject_ref=uuid.uuid4(),
        remaining_minor=amount,
    )
    source.available_minor -= amount
    source.held_minor += amount
    source.save(update_fields=["available_minor", "held_minor"])
    _write_entry(
        wallet,
        owner,
        LedgerEntry.Kind.HOLD,
        hold.public_id,
        -amount,
        amount,
        [FundAllocation(source=source, hold=hold, amount_minor=amount)],
    )
    return RefundPart.objects.create(
        refund=refund,
        source=source,
        destination=destination,
        consent=consent,
        hold=hold,
        amount_minor=amount,
    )


def finish_part(wallet, actor, part, source, *, sent):
    original = FundAllocation.objects.select_related("entry").get(
        hold=part.hold, entry__kind=LedgerEntry.Kind.HOLD
    )
    hold = Hold.objects.select_for_update().get(pk=part.hold_id)
    amount = part.amount_minor
    if hold.remaining_minor != amount or source.held_minor < amount:
        raise LedgerBalanceError("Refund hold does not match its source.")
    hold.remaining_minor = 0
    hold.save(update_fields=["remaining_minor"])
    source.held_minor -= amount
    if not sent:
        source.available_minor += amount
    source.save(update_fields=["available_minor", "held_minor"])
    _write_entry(
        wallet,
        actor,
        LedgerEntry.Kind.EXTERNAL_REFUND if sent else LedgerEntry.Kind.RELEASE,
        part.pk,
        0 if sent else amount,
        -amount,
        [
            FundAllocation(
                source=source, hold=hold, amount_minor=amount, original_allocation=original
            )
        ],
        original=original.entry,
    )


@transaction.atomic
def reconcile_refunds(wallet_id):
    wallet = Wallet.objects.select_for_update().get(pk=wallet_id)
    raise_differences(wallet_differences(wallet) + refund_differences(wallet))
