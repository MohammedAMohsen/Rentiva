from django.db import transaction
from django.db.models import Q, Sum
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.accounts.access import lock_access

from .models import FundAllocation, FundingSource, Hold, LedgerEntry, Wallet

MAX_MINOR = 2**63 - 1


class MoneyConflict(APIException):
    status_code = 409
    default_code = "wallet_conflict"
    default_detail = "The wallet no longer allows this operation."


class CorrectionAmountChanged(MoneyConflict):
    default_code = "topup_correction_changed"
    default_detail = "The deductible amount changed. Review the current correction preview."


class LedgerBalanceError(RuntimeError):
    """The wallet projections no longer agree with the financial records."""


class InsufficientFunds(APIException):
    status_code = 409
    default_code = "insufficient_funds"

    def __init__(self, shortfall):
        super().__init__({"detail": "The wallet cannot cover rent and deposit."})
        self.detail["shortfall_minor"] = str(shortfall)


def validate_positive_minor(amount):
    if type(amount) is not int or not 0 < amount <= MAX_MINOR:
        raise ValidationError({"amount_minor": "Enter a positive minor-unit amount."})


def _write_entry(
    wallet, actor, kind, operation_ref, available, held, allocations, *, original=None
):
    """Post one effect while the caller holds the wallet and relevant source locks."""
    if sum(row.amount_minor for row in allocations) != max(abs(available), abs(held)):
        raise LedgerBalanceError("Allocations do not match the movement.")
    new_available = wallet.available_minor + available
    new_held = wallet.held_minor + held
    if min(new_available, new_held) < 0 or new_available + new_held > MAX_MINOR:
        raise MoneyConflict()
    entry = LedgerEntry.objects.create(
        wallet=wallet,
        actor=actor,
        kind=kind,
        operation_ref=operation_ref,
        delta_available=available,
        delta_held=held,
        original_entry=original,
    )
    for row in allocations:
        row.entry = entry
    FundAllocation.objects.bulk_create(allocations)
    wallet.available_minor = new_available
    wallet.held_minor = new_held
    wallet.save(update_fields=["available_minor", "held_minor"])
    return entry


def settlement_refund_headroom(wallet):
    effects = wallet.entries.filter(
        kind__in=[
            LedgerEntry.Kind.SETTLEMENT,
            LedgerEntry.Kind.SETTLEMENT_REFUND,
        ]
    ).aggregate(held=Sum("delta_held", default=0), available=Sum("delta_available", default=0))
    return -effects["held"] - effects["available"]


def credit_transfer(wallet, actor, transfer):
    # Leave room for paid rent that can return before handover.
    # A later human correction can refund a settlement charge to its original source.
    balance = (
        wallet.available_minor
        + wallet.held_minor
        + wallet.refundable_rent_minor
        + settlement_refund_headroom(wallet)
    )
    if balance + transfer.amount_minor > MAX_MINOR:
        raise MoneyConflict()
    source = FundingSource.objects.create(
        wallet=wallet,
        transfer=transfer,
        available_minor=transfer.amount_minor,
    )
    _write_entry(
        wallet,
        actor,
        LedgerEntry.Kind.TOPUP,
        transfer.topup.public_id,
        transfer.amount_minor,
        0,
        [FundAllocation(source=source, amount_minor=transfer.amount_minor)],
    )


def reversible_transfer_amount(transfer, source):
    return min(source.available_minor, transfer.amount_minor)


def reverse_transfer(wallet, actor, transfer, operation_ref, *, expected_minor=None):
    source = FundingSource.objects.select_for_update().get(wallet=wallet, transfer=transfer)
    amount = reversible_transfer_amount(transfer, source)
    if expected_minor is not None and amount != expected_minor:
        raise CorrectionAmountChanged()
    if amount == 0:
        return None, 0
    original = FundAllocation.objects.select_related("entry").get(
        source=source,
        entry__kind=LedgerEntry.Kind.TOPUP,
    )
    source.available_minor -= amount
    source.save(update_fields=["available_minor"])
    entry = _write_entry(
        wallet,
        actor,
        LedgerEntry.Kind.TOPUP_CORRECTION,
        operation_ref,
        -amount,
        0,
        [FundAllocation(source=source, amount_minor=amount, original_allocation=original)],
        original=original.entry,
    )
    return entry, amount


def _lock_owner_wallet(wallet_id, actor):
    lock_access(actor)
    wallet = Wallet.objects.select_for_update().filter(pk=wallet_id, owner=actor).first()
    if wallet is None:
        raise NotFound()
    return wallet


def _lock_available_sources(wallet):
    # Take locks by ID, then spend in funding order.
    sources = list(wallet.sources.select_for_update().filter(available_minor__gt=0).order_by("id"))
    return sorted(sources, key=lambda source: (source.available_since, source.pk))


def _allocate_available(sources, portions, *, hold=None):
    allocations = []
    changed = {}
    index = 0
    for segment, amount in portions:
        while amount and index < len(sources):
            source = sources[index]
            portion = min(amount, source.available_minor)
            source.available_minor -= portion
            if not source.available_minor:
                index += 1
            if not portion:
                continue
            if hold is not None:
                source.held_minor += portion
            allocations.append(
                FundAllocation(source=source, hold=hold, segment=segment, amount_minor=portion)
            )
            changed[source.pk] = source
            amount -= portion
        if amount:
            raise LedgerBalanceError("Funding sources do not cover the wallet balance.")
    FundingSource.objects.bulk_update(changed.values(), ["available_minor", "held_minor"])
    return allocations


def lock_booking_wallet(actor):
    return Wallet.objects.select_for_update().filter(owner=actor).first()


def adjust_refundable_rent(wallet, delta):
    """Update refund headroom under the wallet lock, in the posting transaction."""
    if not delta:
        return
    refundable = wallet.refundable_rent_minor + delta
    if (
        refundable < 0
        or wallet.available_minor
        + wallet.held_minor
        + refundable
        + settlement_refund_headroom(wallet)
        > MAX_MINOR
    ):
        raise LedgerBalanceError("Refundable rent does not agree with the wallet balance.")
    wallet.refundable_rent_minor = refundable
    wallet.save(update_fields=["refundable_rent_minor"])


def post_booking_charge(wallet, actor, revision, segments):
    """Post both effects inside the confirmation transaction with the wallet locked."""
    rent, deposit = revision.rent_minor, revision.deposit_minor
    required = rent + deposit
    if not required:
        return
    if wallet is None:
        raise InsufficientFunds(required)
    if (wallet.currency, wallet.exponent) != (revision.currency, revision.currency_exponent):
        raise MoneyConflict()
    if wallet.available_minor < required:
        raise InsufficientFunds(required - wallet.available_minor)

    sources = _lock_available_sources(wallet)
    if rent:
        rent_parts = (
            (segment, segment.daily_minor * ((segment.end_date - segment.start_date).days + 1))
            for segment in segments
        )
        allocations = _allocate_available(sources, rent_parts)
        _write_entry(
            wallet, actor, LedgerEntry.Kind.RENT, revision.booking_id, -rent, 0, allocations
        )
    if deposit:
        hold = Hold.objects.create(
            wallet=wallet,
            kind=Hold.Kind.DEPOSIT,
            subject_ref=revision.booking_id,
            remaining_minor=deposit,
        )
        deposit_parts = (
            (segment, segment.line.deposit_minor // segment.line.quantity) for segment in segments
        )
        allocations = _allocate_available(sources, deposit_parts, hold=hold)
        _write_entry(
            wallet, actor, LedgerEntry.Kind.HOLD, hold.public_id, -deposit, deposit, allocations
        )
    adjust_refundable_rent(wallet, rent)


@transaction.atomic
def create_hold(wallet_id, actor, kind, subject_ref, amount):
    """Reserve available funds for a subject authorized by the calling workflow."""
    validate_positive_minor(amount)
    if kind not in Hold.Kind.values:
        raise ValidationError({"kind": "Choose a valid hold kind."})
    wallet = _lock_owner_wallet(wallet_id, actor)
    existing = Hold.objects.filter(wallet=wallet, kind=kind, subject_ref=subject_ref).first()
    if existing:
        initial = existing.allocations.filter(entry__kind=LedgerEntry.Kind.HOLD).aggregate(
            total=Sum("amount_minor")
        )["total"]
        if initial != amount:
            raise MoneyConflict()
        return existing
    if wallet.available_minor < amount:
        raise MoneyConflict()
    hold = Hold.objects.create(
        wallet=wallet,
        kind=kind,
        subject_ref=subject_ref,
        remaining_minor=amount,
    )
    allocations = _allocate_available(_lock_available_sources(wallet), [(None, amount)], hold=hold)
    _write_entry(wallet, actor, LedgerEntry.Kind.HOLD, hold.public_id, -amount, amount, allocations)
    return hold


@transaction.atomic
def release_hold(wallet_id, actor, hold_id, operation_ref, amount):
    """Return an authorized release to the original sources exactly once."""
    validate_positive_minor(amount)
    wallet = _lock_owner_wallet(wallet_id, actor)
    hold = wallet.holds.select_for_update().filter(pk=hold_id).first()
    if hold is None:
        raise NotFound()
    existing = wallet.entries.filter(
        kind=LedgerEntry.Kind.RELEASE, operation_ref=operation_ref
    ).first()
    if existing:
        if existing.delta_available != amount or existing.allocations.exclude(hold=hold).exists():
            raise MoneyConflict()
        return existing
    if amount > hold.remaining_minor:
        raise MoneyConflict()
    originals = list(
        hold.allocations.filter(entry__kind=LedgerEntry.Kind.HOLD)
        .annotate(released=Sum("reversals__amount_minor", default=0))
        .order_by("id")
    )
    sources = {
        source.pk: source
        for source in wallet.sources.select_for_update()
        .filter(pk__in=[row.source_id for row in originals])
        .order_by("id")
    }
    allocations = []
    remaining = amount
    for row in originals:
        if row.released > row.amount_minor:
            raise LedgerBalanceError("A release exceeded its original allocation.")
        portion = min(remaining, row.amount_minor - row.released)
        if not portion:
            continue
        source = sources[row.source_id]
        source.available_minor += portion
        source.held_minor -= portion
        source.save(update_fields=["available_minor", "held_minor"])
        allocations.append(
            FundAllocation(
                source=source,
                hold=hold,
                segment_id=row.segment_id,
                amount_minor=portion,
                original_allocation=row,
            )
        )
        remaining -= portion
        if not remaining:
            break
    if remaining:
        raise LedgerBalanceError("Open allocations do not cover the hold.")
    hold.remaining_minor -= amount
    hold.save(update_fields=["remaining_minor"])
    return _write_entry(
        wallet,
        actor,
        LedgerEntry.Kind.RELEASE,
        operation_ref,
        amount,
        -amount,
        allocations,
        original=originals[0].entry,
    )


@transaction.atomic
def reconcile_wallet(wallet_id):
    wallet = Wallet.objects.select_for_update().get(pk=wallet_id)
    entries = wallet.entries.aggregate(
        available=Sum("delta_available", default=0),
        held=Sum("delta_held", default=0),
    )
    if entries != {"available": wallet.available_minor, "held": wallet.held_minor}:
        raise LedgerBalanceError("Ledger and wallet disagree.")
    allocations = FundAllocation.objects.filter(entry__wallet=wallet)
    source_effects = {
        source_id: (available, held)
        for source_id, available, held in allocations.values("source_id")
        .annotate(
            available=_allocation_effect("delta_available"), held=_allocation_effect("delta_held")
        )
        .values_list("source_id", "available", "held")
    }
    sources = {
        source_id: (available, held)
        for source_id, available, held in wallet.sources.values_list(
            "id", "available_minor", "held_minor"
        )
    }
    if source_effects != sources:
        raise LedgerBalanceError("Funding sources and ledger allocations disagree.")
    if sum(amount[0] for amount in sources.values()) != wallet.available_minor:
        raise LedgerBalanceError("The wallet available total does not match funding sources.")
    if sum(amount[1] for amount in sources.values()) != wallet.held_minor:
        raise LedgerBalanceError("The wallet held total does not match funding sources.")
    hold_effects = dict(
        allocations.filter(hold__isnull=False)
        .values("hold_id")
        .annotate(held=_allocation_effect("delta_held"))
        .values_list("hold_id", "held")
    )
    holds = dict(wallet.holds.values_list("id", "remaining_minor"))
    if hold_effects != holds or sum(holds.values()) != wallet.held_minor:
        raise LedgerBalanceError("The wallet held total does not match open holds.")


def _allocation_effect(delta):
    return Sum("amount_minor", filter=Q(**{f"entry__{delta}__gt": 0}), default=0) - Sum(
        "amount_minor",
        filter=Q(**{f"entry__{delta}__lt": 0}),
        default=0,
    )
