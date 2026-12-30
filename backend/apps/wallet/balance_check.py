"""Compare stored balances with the movements behind them. Differences are reported, not fixed."""

import hashlib
import json
import logging
from dataclasses import dataclass
from uuid import uuid4

from django.db import DatabaseError, transaction
from django.db.models import F, Q, Sum
from django.db.models.functions import Abs, Greatest
from django.utils import timezone

from .models import (
    FundAllocation,
    LedgerEntry,
    RefundPart,
    VerifiedTransfer,
    Wallet,
    WalletAlert,
)

logger = logging.getLogger(__name__)
UNCHECKED = "unchecked"
ALERT_ROWS = 10
ALERT_WALLETS = 20


@dataclass(frozen=True)
class Difference:
    subject: str
    recorded: object
    expected: object

    def __str__(self):
        return f"{self.subject}: recorded {self.recorded}, movements give {self.expected}"


def _compare(rows):
    return [Difference(*row) for row in rows if row[1] != row[2]]


def _effect(delta):
    amount = "amount_minor"
    added = Sum(amount, filter=Q(**{f"entry__{delta}__gt": 0}), default=0)
    return added - Sum(amount, filter=Q(**{f"entry__{delta}__lt": 0}), default=0)


def _total_differences(wallet):
    moved = wallet.entries.aggregate(
        available=Sum("delta_available", default=0), held=Sum("delta_held", default=0)
    )
    holds = wallet.holds.aggregate(total=Sum("remaining_minor", default=0))["total"]
    return _compare(
        [
            ("wallet available", wallet.available_minor, moved["available"]),
            ("wallet held", wallet.held_minor, moved["held"]),
            ("open holds total", holds, moved["held"]),
        ]
    )


def _movement_differences(wallet):
    """A movement must equal its parts, and no part may return more than once."""
    entries = (
        wallet.entries.order_by("pk")
        .annotate(
            parts=Sum("allocations__amount_minor", default=0),
            size=Greatest(Abs("delta_available"), Abs("delta_held")),
        )
        .exclude(parts=F("size"))
    )
    returned = (
        FundAllocation.objects.filter(entry__wallet=wallet)
        .annotate(returned=Sum("reversals__amount_minor", default=0))
        .filter(returned__gt=F("amount_minor"))
        .order_by("pk")
    )
    return [Difference(f"entry {row.pk}", row.size, row.parts) for row in entries] + [
        Difference(f"amount returned from allocation {row.pk}", row.returned, row.amount_minor)
        for row in returned
    ]


def _source_differences(wallet):
    moved = {
        key: (available, held)
        for key, available, held in FundAllocation.objects.filter(entry__wallet=wallet)
        .values("source_id")
        .annotate(available=_effect("delta_available"), held=_effect("delta_held"))
        .values_list("source_id", "available", "held")
    }
    recorded = {
        key: (available, held)
        for key, available, held in wallet.sources.values_list(
            "pk", "available_minor", "held_minor"
        )
    }
    return _compare(
        (f"source {key} (available, held)", recorded.get(key, (0, 0)), moved.get(key, (0, 0)))
        for key in sorted(moved.keys() | recorded.keys())
    )


def _hold_differences(wallet):
    moved = dict(
        FundAllocation.objects.filter(entry__wallet=wallet, hold__isnull=False)
        .values("hold_id")
        .annotate(held=_effect("delta_held"))
        .values_list("hold_id", "held")
    )
    recorded = dict(wallet.holds.values_list("pk", "remaining_minor"))
    return _compare(
        (f"hold {key}", recorded.get(key, 0), moved.get(key, 0))
        for key in sorted(moved.keys() | recorded.keys())
    )


def _transfer_differences(wallet):
    """Each verified transfer is credited exactly once and in full."""
    credited = Sum(
        "fundingsource__fundallocation__amount_minor",
        filter=Q(fundingsource__fundallocation__entry__kind=LedgerEntry.Kind.TOPUP),
        default=0,
    )
    return _compare(
        (f"transfer {row.pk}", row.amount_minor, row.credited)
        for row in VerifiedTransfer.objects.filter(topup__wallet=wallet)
        .annotate(credited=credited)
        .order_by("pk")
    )


def _refundable_rent_differences(wallet):
    from apps.rentals.models import Booking

    # Rent can return in full only until the equipment is handed over.
    expected = Booking.objects.filter(
        customer=wallet.owner_id, state__in=[Booking.State.CONFIRMED, Booking.State.PREPARING]
    ).aggregate(total=Sum("current_revision__rent_minor", default=0))["total"]
    return _compare([("refundable rent", wallet.refundable_rent_minor, expected)])


def wallet_differences(wallet):
    """Compare one wallet. The caller holds its lock, so no movement is half written."""
    return [
        *_total_differences(wallet),
        *_movement_differences(wallet),
        *_source_differences(wallet),
        *_hold_differences(wallet),
        *_transfer_differences(wallet),
    ]


def refund_differences(wallet):
    """An open refund part keeps its money held. A closed one holds nothing and has its proof."""
    differences = []
    for part in (
        RefundPart.objects.filter(refund__wallet=wallet)
        .select_related("hold", "destination__payee", "attempt__match")
        .order_by("pk")
    ):
        name = f"refund part {part.pk}"
        expected = 0 if part.state in ("complete", "rejected") else part.amount_minor
        match = getattr(getattr(part, "attempt", None), "match", None)
        rows = [
            (f"{name} hold", part.hold.remaining_minor, expected),
            (f"{name} source", part.source_id, part.destination.payee.source_id),
        ]
        if part.state == "complete":
            rows.append((f"{name} outcome", part.state, match.outcome if match else None))
        differences += _compare(rows)
    return differences


@transaction.atomic
def check_wallet(wallet_id):
    wallet = Wallet.objects.select_for_update().get(pk=wallet_id)
    return [
        *wallet_differences(wallet),
        *_refundable_rent_differences(wallet),
        *refund_differences(wallet),
    ]


def _gap(recorded, expected):
    """How far apart two values are. Later movements change both sides and keep the gap."""
    if isinstance(recorded, tuple) and isinstance(expected, tuple):
        return [_gap(*pair) for pair in zip(recorded, expected, strict=True)]
    if type(recorded) is int and type(expected) is int:
        return recorded - expected
    return [str(recorded), str(expected)]


def _signature(differences):
    gaps = [[row.subject, _gap(row.recorded, row.expected)] for row in differences]
    return hashlib.sha256(json.dumps(gaps).encode()).hexdigest()


def _is_money(row):
    # A refund part also compares its state and its source number.
    return not row.subject.startswith("refund part") or row.subject.endswith("hold")


def _alert_rows(differences):
    return [
        {
            "subject": row.subject,
            "recorded": row.recorded,
            "expected": row.expected,
            "money": _is_money(row),
        }
        for row in differences[:ALERT_ROWS]
    ]


def track_alert(wallet_id, signature, rows):
    """Open an alert for a new difference, keep a known one, and close a solved one."""
    with transaction.atomic():
        Wallet.objects.select_for_update().get(pk=wallet_id)
        current = WalletAlert.objects.filter(wallet=wallet_id, closed_at__isnull=True).first()
        if current and current.signature == signature:
            return
        now = timezone.now()
        if current:
            current.closed_at = now
            current.save(update_fields=["closed_at"])
        if signature:
            WalletAlert.objects.create(
                wallet_id=wallet_id, signature=signature, rows=rows, opened_at=now
            )


@transaction.atomic
def notify_finance():
    """One message for every new alert. A run that stopped early is reported by the next.

    An employee never gets a difference in their own wallet: a colleague handles it.
    """
    from apps.notifications.staff import grant_holders

    alerts = list(
        WalletAlert.objects.select_for_update(of=("self",))
        .select_related("wallet")
        .filter(closed_at__isnull=True, notified_at__isnull=True)
    )
    if not alerts:
        return
    holders = set(grant_holders("finance"))
    owners = {alert.wallet.owner_id for alert in alerts} & holders
    told = tell_finance(alerts, sorted(holders - owners))
    for owner_id in sorted(owners):
        others = [alert for alert in alerts if alert.wallet.owner_id != owner_id]
        told |= tell_finance(others, [owner_id])
    # A difference that nobody else could be told about stays for the next run.
    WalletAlert.objects.filter(pk__in=told).update(notified_at=timezone.now())


def tell_finance(alerts, recipients):
    from apps.notifications.staff import notify_staff

    if not alerts or not recipients:
        return set()
    notify_staff(
        "staff.wallet_difference",
        uuid4(),
        "finance",
        facts={
            "count": len(alerts),
            "wallets": [
                {
                    "wallet": alert.wallet_id,
                    "currency": alert.wallet.currency,
                    "exponent": alert.wallet.exponent,
                    "unchecked": alert.signature == UNCHECKED,
                    "rows": alert.rows,
                }
                for alert in alerts[:ALERT_WALLETS]
            ],
        },
        recipients=recipients,
    )
    return {alert.pk for alert in alerts}


def check_wallets():
    """Check every wallet in its own short transaction. Log wallet numbers, never identities."""
    checked = different = failed = 0
    for wallet_id in Wallet.objects.order_by("pk").values_list("pk", flat=True).iterator():
        try:
            differences = check_wallet(wallet_id)
        except Exception as error:
            # A database error can quote row values, so log its type only.
            failed += 1
            logger.error("Wallet %s was not checked: %s.", wallet_id, type(error).__name__)
            save_alert(wallet_id, UNCHECKED, [])
            continue
        checked += 1
        different += bool(differences)
        for difference in differences:
            logger.error("Wallet %s: %s", wallet_id, difference)
        signature = _signature(differences) if differences else ""
        save_alert(wallet_id, signature, _alert_rows(differences))
    notify_finance()
    return {"checked": checked, "different": different, "failed": failed}


def save_alert(wallet_id, signature, rows):
    try:
        track_alert(wallet_id, signature, rows)
    except DatabaseError as error:
        # The log already has the difference. The next run tries the alert again.
        logger.error("Wallet %s alert was not saved: %s.", wallet_id, type(error).__name__)
