import uuid

from django.db import transaction

from .ledger import LedgerBalanceError, _write_entry
from .models import FundAllocation, Hold, LedgerEntry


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
    from .ledger import reconcile_wallet
    from .models import RefundPart

    reconcile_wallet(wallet_id)
    for part in RefundPart.objects.filter(refund__wallet_id=wallet_id).select_related(
        "hold", "destination__payee", "attempt__match"
    ):
        expected = 0 if part.state in ("complete", "rejected") else part.amount_minor
        if (
            part.hold.remaining_minor != expected
            or part.destination.payee.source_id != part.source_id
        ):
            raise LedgerBalanceError("Refund parts and their held source amounts disagree.")
        if part.state == "complete" and (
            not hasattr(part, "attempt")
            or not hasattr(part.attempt, "match")
            or part.attempt.match.outcome != "complete"
        ):
            raise LedgerBalanceError("A completed refund lacks a matched channel outcome.")
